// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <Arduino.h>
#include <esp_camera.h>
#include <esp_now.h>
#include <esp_timer.h>
#include <string.h>
#include <sys/time.h>
#include "debug_log.hpp"
#include "sync_policy.hpp"

#ifndef BRIDGE_EYE
#define BRIDGE_EYE 0
#endif

namespace bridge {

constexpr int SYNC_GPIO = 2;
constexpr int32_t PULSE_ADVANCE_US = 2000;

struct SyncBeacon {
 uint32_t magic = 0x4353594EU; // "NYSC" LE wire bytes (0x4353594EU)
 uint8_t version = 1;
 uint8_t eye = 0;
 uint16_t reserved = 0;
 uint32_t framePeriodUs = 0;
 uint32_t ageUs = 0;
};
static_assert(sizeof(SyncBeacon) == 16, "SyncBeacon must be 16 bytes");

struct SyncTelemetry {
 uint16_t sensorPid = 0;
 SyncMode mode = SyncMode::NONE;
 bool locked = false;
 bool vtsSupported = false;
 int32_t errUs = 0;
 uint32_t framePeriodUs = 0;
 uint16_t vtsBase = 0;
 uint16_t vtsNow = 0;
 uint32_t wireCount = 0;
 uint32_t espNowCount = 0;
};

static portMUX_TYPE wireIsrMux = portMUX_INITIALIZER_UNLOCKED;
static volatile int64_t isrLastWireUs = 0;
static volatile int64_t isrPrevWireUs = 0;
static volatile uint32_t isrWireCount = 0;

static void IRAM_ATTR wirePulseIsrHandler() {
 int64_t now = esp_timer_get_time();
 portENTER_CRITICAL_ISR(&wireIsrMux);
 int64_t prev = isrLastWireUs;
 if (prev == 0 || (now - prev) >= 5000) {
  isrPrevWireUs = prev;
  isrLastWireUs = now;
  ++isrWireCount;
 }
 portEXIT_CRITICAL_ISR(&wireIsrMux);
}

class FrameSync {
 portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
 esp_timer_handle_t pulseTimer = nullptr;
 bool initialized = false;
 bool espNowActive = false;

 uint16_t sensorPid = 0;
 bool vtsSupported = false;
 uint16_t vtsBase = 0;
 uint16_t vtsNominal = 0;
 uint16_t vtsMin = 0;
 uint16_t vtsNow = 0;

 SyncMode mode = SyncMode::NONE;
 bool locked = false;
 uint8_t lockStreak = 0;
 uint8_t unlockStreak = 0;
 uint8_t settleSkip = 0;
 bool errFiltInit = false;
 int32_t errFiltUs = 0;
 int32_t iTermQ8 = 0;
 int32_t errUs = 0;

 int64_t lastSelfMonoUs = 0;
 uint32_t selfPeriodUs = 22000;

 // Slave measurements updated from ISR / ESP-NOW callback
 uint32_t wirePeriodUs = 0;
 int64_t lastObservedWireUs = 0;
 uint32_t wireCount = 0;

 int64_t lastEspNowMasterUs = 0;
 int64_t lastEspNowRxUs = 0;
 uint32_t espNowPeriodUs = 0;
 uint32_t espNowCount = 0;

 void writeVts(sensor_t* s, uint16_t vts) {
  if (!s || !vtsSupported) return;
  if (sensorPid == OV3660_PID) {
   s->set_reg(s, 0x380e, 0xff, (vts >> 8) & 0xff);
   s->set_reg(s, 0x380f, 0xff, vts & 0xff);
  } else if (sensorPid == OV2640_PID) {
   s->set_reg(s, 0x146, 0xff, vts & 0xff);
   s->set_reg(s, 0x147, 0xff, (vts >> 8) & 0xff);
  }
 }

 static void onPulseTimer(void* arg) {
  auto* self = static_cast<FrameSync*>(arg);
  digitalWrite(SYNC_GPIO, HIGH);
  delayMicroseconds(20);
  digitalWrite(SYNC_GPIO, LOW);
  portENTER_CRITICAL(&self->mux);
  ++self->wireCount;
  portEXIT_CRITICAL(&self->mux);
 }

public:
 static int64_t fbToMonoUs(const camera_fb_t* fb) {
  int64_t nowMonoUs = esp_timer_get_time();
  if (!fb) return nowMonoUs;
  // cam_hal populates fb->timestamp directly from esp_timer_get_time().
  int64_t fbUs = int64_t(fb->timestamp.tv_sec) * 1000000LL + int64_t(fb->timestamp.tv_usec);
  if (fbUs > 0 && fbUs <= nowMonoUs && (nowMonoUs - fbUs) < 1000000LL) {
   return fbUs;
  }
  return nowMonoUs;
 }

 void handleEspNowPacket(const uint8_t* data, int len) {
  if (!data || len != int(sizeof(SyncBeacon))) return;
  SyncBeacon b;
  memcpy(&b, data, sizeof(b));
  if (b.magic != 0x4353594EU || b.version != 1 || b.eye != 0) return;
  int64_t now = esp_timer_get_time();
  uint32_t age = b.ageUs <= 500000U ? b.ageUs : 0U;
  int64_t masterMonoUs = now - int64_t(age);
  portENTER_CRITICAL(&mux);
  lastEspNowMasterUs = masterMonoUs;
  lastEspNowRxUs = now;
  if (b.framePeriodUs >= 15000 && b.framePeriodUs <= 120000) {
   espNowPeriodUs = b.framePeriodUs;
  }
  ++espNowCount;
  portEXIT_CRITICAL(&mux);
 }

 void begin(sensor_t* s) {
  if (!s) return;
  uint16_t pid = s->id.PID;
  bool supported = false;
  uint16_t base = 0;
  uint16_t nominal = 0;
  uint16_t minVts = 0;

  if (pid == OV3660_PID) {
   s->set_reg(s, 0x3a00, 0x04, 0x00); // Disable Night Mode auto VTS extension
   int hi = s->get_reg(s, 0x380e, 0xff);
   int lo = s->get_reg(s, 0x380f, 0xff);
   if (hi >= 0 && lo >= 0) {
    uint16_t def = uint16_t((hi << 8) | lo);
    if (def >= 200 && def <= 8000) {
     base = def;
     nominal = uint16_t(def + 16);
     minVts = uint16_t(def + 2);
     supported = true;
    }
   }
  } else if (pid == OV2640_PID) {
   // Symmetric headroom around nominal=28 (~1.35 ms each way) so either crystal can match.
   base = 0;
   nominal = 28;
   minVts = 0;
   supported = true;
  }

  portENTER_CRITICAL(&mux);
  sensorPid = pid;
  vtsSupported = supported;
  vtsBase = base;
  vtsNominal = nominal;
  vtsMin = minVts;
  vtsNow = nominal;
  mode = (BRIDGE_EYE == 0) ? SyncMode::MASTER : SyncMode::NONE;
  initialized = true;
  portEXIT_CRITICAL(&mux);

  if (supported) {
   writeVts(s, nominal);
  }

  if (BRIDGE_EYE == 0) {
   pinMode(SYNC_GPIO, OUTPUT);
   digitalWrite(SYNC_GPIO, LOW);
   if (!pulseTimer) {
    esp_timer_create_args_t args = {};
    args.callback = &FrameSync::onPulseTimer;
    args.arg = this;
    args.dispatch_method = ESP_TIMER_TASK;
    args.name = "sync-pulse";
    if (esp_timer_create(&args, &pulseTimer) != ESP_OK) {
     pulseTimer = nullptr;
    }
   }
  } else {
   pinMode(SYNC_GPIO, INPUT_PULLDOWN);
   attachInterrupt(digitalPinToInterrupt(SYNC_GPIO), wirePulseIsrHandler, RISING);
  }

  debugLog().printf("SYNC_INIT eye=%d pid=0x%04x role=%s gpio=%d vts_base=%u vts_nom=%u",
                    BRIDGE_EYE, unsigned(pid), syncModeName(mode), SYNC_GPIO,
                    unsigned(base), unsigned(nominal));
 }

 void setEspNowEnabled(bool enabled) {
  portENTER_CRITICAL(&mux);
  bool changed = (enabled != espNowActive);
  espNowActive = enabled;
  portEXIT_CRITICAL(&mux);
  if (changed) {
   debugLog().printf("SYNC_ESPNOW %s role=%s", enabled ? "enabled" : "disabled",
                     BRIDGE_EYE == 0 ? "TX" : "RX");
  }
 }

 void onFrame(sensor_t* s, int64_t fbMonoUs) {
  if (!initialized) return;
  uint32_t period = selfPeriodUs;
  if (lastSelfMonoUs > 0) {
   int64_t dt = fbMonoUs - lastSelfMonoUs;
   if (dt >= 15000 && dt <= 120000) {
    period = uint32_t((uint64_t(period) * 7ULL + uint64_t(dt)) / 8ULL);
   }
  }
  lastSelfMonoUs = fbMonoUs;

  if (BRIDGE_EYE == 0) {
   portENTER_CRITICAL(&mux);
   selfPeriodUs = period;
   mode = SyncMode::MASTER;
   portEXIT_CRITICAL(&mux);

   if (pulseTimer && period >= 15000) {
    int64_t elapsed = esp_timer_get_time() - fbMonoUs;
    if (elapsed < 0) elapsed = 0;
    int64_t waitUs = int64_t(period) - elapsed - PULSE_ADVANCE_US;
    if (waitUs < 200) waitUs = 200;
    if (waitUs > int64_t(period)) waitUs = int64_t(period);
    esp_timer_stop(pulseTimer);
    esp_timer_start_once(pulseTimer, uint64_t(waitUs));
   }

   // Broadcast 16-byte SyncBeacon every frame (~0.7 KB/s) for 4x lower wireless PLL latency.
   if (espNowActive) {
    static constexpr uint8_t BCAST_MAC[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
    int64_t age = esp_timer_get_time() - fbMonoUs;
    if (age < 0) age = 0;
    if (age > 500000) age = 500000;
    SyncBeacon b;
    b.eye = BRIDGE_EYE;
    b.framePeriodUs = period;
    b.ageUs = uint32_t(age);
    if (esp_now_send(BCAST_MAC, reinterpret_cast<const uint8_t*>(&b), sizeof(b)) == ESP_OK) {
     portENTER_CRITICAL(&mux);
     ++espNowCount;
     portEXIT_CRITICAL(&mux);
    }
   }
   return;
  }

  // Slave (right eye): prefer GPIO2 hardware pulse (B), fallback to ESP-NOW (A)
  int64_t now = esp_timer_get_time();
  int64_t wireUs = 0, wirePrev = 0, espUs = 0, espRxUs = 0;
  uint32_t ePeriod = 0, wCnt = 0, eCnt = 0;
  portENTER_CRITICAL(&wireIsrMux);
  wireUs = isrLastWireUs;
  wirePrev = isrPrevWireUs;
  wCnt = isrWireCount;
  portEXIT_CRITICAL(&wireIsrMux);

  if (wireUs > lastObservedWireUs && wirePrev > 0) {
   int64_t dt = wireUs - wirePrev;
   if (dt >= 15000 && dt <= 120000) {
    wirePeriodUs = wirePeriodUs ? uint32_t((uint64_t(wirePeriodUs) * 7ULL + uint64_t(dt)) / 8ULL) : uint32_t(dt);
   }
   lastObservedWireUs = wireUs;
  }
  uint32_t wPeriod = wirePeriodUs;

  portENTER_CRITICAL(&mux);
  selfPeriodUs = period;
  wireCount = wCnt;
  espUs = lastEspNowMasterUs;
  espRxUs = lastEspNowRxUs;
  ePeriod = espNowPeriodUs;
  eCnt = espNowCount;
  portEXIT_CRITICAL(&mux);

  bool wireFresh = (wCnt > 0) && (now - wireUs <= 500000LL);
  bool espFresh = (eCnt > 0) && (now - espRxUs <= 1000000LL);
  SyncMode nextMode = selectSyncMode(wireFresh, espFresh);

  int32_t err = 0;
  bool nowLocked = locked;
  uint16_t targetVts = vtsNow;
  bool updateCtrl = true;

  if (nextMode != mode) {
   lockStreak = 0;
   unlockStreak = 0;
   settleSkip = 0;
   errFiltInit = false;
   iTermQ8 = 0;
   nowLocked = false;
   targetVts = vtsNominal;
  }

  if (nextMode != SyncMode::NONE) {
   int64_t refUs = (nextMode == SyncMode::WIRE) ? (wireUs + PULSE_ADVANCE_US) : espUs;
   int32_t refPeriod = 0;
   if (nextMode == SyncMode::WIRE) {
    refPeriod = (wPeriod >= 15000 && wPeriod <= 120000) ? int32_t(wPeriod) : int32_t(period);
   } else {
    refPeriod = (ePeriod >= 15000 && ePeriod <= 120000) ? int32_t(ePeriod) : int32_t(period);
   }
   if (refPeriod > 0) {
    int32_t rawErr = wrapPhaseErrorUs(int32_t(fbMonoUs - refUs), refPeriod);
    // Wrap-safe EMA smoothing suppresses wireless beacon arrival jitter.
    if (!errFiltInit) {
     errFiltUs = rawErr;
     errFiltInit = true;
    } else {
     int32_t deltaErr = wrapPhaseErrorUs(rawErr - errFiltUs, refPeriod);
     if (deltaErr > refPeriod / 4 || deltaErr < -refPeriod / 4) {
      errFiltUs = rawErr;
     } else {
      errFiltUs = wrapPhaseErrorUs(errFiltUs + (deltaErr / 2), refPeriod);
     }
    }
    err = errFiltUs;

    int32_t absErr = err < 0 ? -err : err;
    int32_t lockThresh = (nextMode == SyncMode::WIRE) ? 350 : 1500;
    int32_t unlockThresh = (nextMode == SyncMode::WIRE) ? 700 : 2400;
    if (absErr <= lockThresh) {
     unlockStreak = 0;
     if (lockStreak < 255) ++lockStreak;
     if (lockStreak >= 6) nowLocked = true;
    } else if (nowLocked && absErr <= unlockThresh) {
     unlockStreak = 0;
    } else {
     lockStreak = 0;
     if (nowLocked) {
      if (++unlockStreak >= 3) nowLocked = false;
     }
    }

    // Settling guard: skip 1 frame after changing ADDVSL/VTS so OV2640 latches cleanly.
    if (settleSkip > 0) {
     --settleSkip;
     updateCtrl = false;
    }
    if (vtsSupported && updateCtrl) {
     targetVts = computeTargetVtsPi(vtsNominal, vtsMin, err, refPeriod, nextMode, iTermQ8);
    }
   }
  } else {
   lockStreak = 0;
   unlockStreak = 0;
   settleSkip = 0;
   errFiltInit = false;
   iTermQ8 = 0;
   nowLocked = false;
   targetVts = vtsNominal;
  }

  if (vtsSupported && targetVts != vtsNow) {
   writeVts(s, targetVts);
   settleSkip = 1;
  }

  portENTER_CRITICAL(&mux);
  if (vtsSupported) vtsNow = targetVts;
  mode = nextMode;
  errUs = err;
  locked = nowLocked;
  portEXIT_CRITICAL(&mux);
 }

 void onFrame(sensor_t* s, const camera_fb_t* fb) {
  if (!fb) return;
  onFrame(s, fbToMonoUs(fb));
 }

 bool isSynced() {
  portENTER_CRITICAL(&mux);
  bool synced = (mode == SyncMode::WIRE || mode == SyncMode::ESPNOW);
  portEXIT_CRITICAL(&mux);
  return synced;
 }

 SyncTelemetry telemetry() {
  SyncTelemetry t;
  portENTER_CRITICAL(&mux);
  t.sensorPid = sensorPid;
  t.mode = mode;
  t.locked = locked;
  t.vtsSupported = vtsSupported;
  t.errUs = errUs;
  t.framePeriodUs = selfPeriodUs;
  t.vtsBase = vtsBase;
  t.vtsNow = vtsNow;
  t.wireCount = wireCount;
  t.espNowCount = espNowCount;
  portEXIT_CRITICAL(&mux);
  return t;
 }
};

inline FrameSync& frameSync() {
 static FrameSync instance;
 return instance;
}

} // namespace bridge
