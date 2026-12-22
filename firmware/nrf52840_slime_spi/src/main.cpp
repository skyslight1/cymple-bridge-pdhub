// SPDX-License-Identifier: GPL-3.0-or-later
// ProMicro nRF52840 SPI Master bridge for CympleFaceTracking + SmolSlime PD Hub v0.4
// Uses bare-metal NRF_SPIM2 (4 MHz, Mode 0, EasyDMA) on exact PD Hub v0.4 pins:
//   SCK=P0.02, MOSI=P1.15, MISO=P1.13, CS=P1.11, J_PAIR=P0.06
// NOTE: NRF_SPIM2 avoids nRF52840 SPIM3 silicon errata #193/#195/#198.
//
// USB CDC Commands (115200, DTR=True):
//   s  -> print status
//   t  -> toggle 10-tracker 100 Hz synthetic bench test stream
//   p  -> enter pairing mode
//   x  -> exit pairing mode
//   ?  -> help
//
// For production SmolSlime ESB reception with full pairing/channel hopping,
// use the companion Zephyr overlay in ./zephyr_smolslime_overlay/ with
// SlimeVR-Tracker-nRF-Receiver (uses the exact same 128-byte CSL1/CSC1 SPI wire protocol).

#include <Arduino.h>
#include <Adafruit_TinyUSB.h>
#include <math.h>
#include <string.h>
#include <nrf.h>
#include "slime_spi_protocol.hpp"

namespace {

// --- PD Hub v0.4 exact nRF52840 GPIO mapping (DESIGN_v04.md §4.2) ---
constexpr uint32_t HUB_SPI_SCK  = NRF_GPIO_PIN_MAP(0, 2);  // silkscreen "002"
constexpr uint32_t HUB_SPI_MOSI = NRF_GPIO_PIN_MAP(1, 15); // silkscreen "115"
constexpr uint32_t HUB_SPI_MISO = NRF_GPIO_PIN_MAP(1, 13); // silkscreen "113"
constexpr uint32_t HUB_SPI_CS   = NRF_GPIO_PIN_MAP(1, 11); // silkscreen "111"
constexpr uint32_t HUB_BTN_PAIR = NRF_GPIO_PIN_MAP(0, 6);  // silkscreen "006" (J_PAIR, active-low)

// Batching limits: lowest latency while keeping SPI overhead tiny.
constexpr uint32_t BATCH_FLUSH_US = 3000U;      // flush partial batch after 3 ms
constexpr uint32_t HEARTBEAT_MS   = 250U;       // idle CSL1 heartbeat for cmd polling

// DMA buffers MUST be in RAM and 4-byte aligned.
alignas(4) static uint8_t s_txBuf[slime_spi::FRAME_BYTES];
alignas(4) static uint8_t s_rxBuf[slime_spi::FRAME_BYTES];

static slime_spi::TrackerSample s_batch[slime_spi::MAX_SAMPLES_PER_FRAME];
static uint8_t  s_batchCount = 0;
static uint32_t s_firstSampleUs = 0;
static uint32_t s_frameSeq = 0;
static uint32_t s_txFrames = 0;
static uint32_t s_rxCmds = 0;
static uint32_t s_lastHeartbeatMs = 0;
static uint32_t s_lastSynthTickUs = 0;
static uint8_t  s_lastCmdSeq = 0;
static bool     s_pairingActive = false;
static bool     s_esbReady = false;
static bool     s_synthMode = (SLIME_BENCH_SYNTH != 0);
static uint8_t  s_pairedCount = 0;
static uint8_t  s_synthSeq[10] = {};
static bool     s_btnPrev = true;
static uint32_t s_btnDebounceMs = 0;

static inline void pinConfigOutput(uint32_t pin, bool high) {
 NRF_GPIO_Type* port = (pin < 32) ? NRF_P0 : NRF_P1;
 uint32_t idx = pin & 31U;
 if (high) port->OUTSET = (1UL << idx);
 else port->OUTCLR = (1UL << idx);
 port->PIN_CNF[idx] =
  (GPIO_PIN_CNF_DIR_Output << GPIO_PIN_CNF_DIR_Pos) |
  (GPIO_PIN_CNF_INPUT_Disconnect << GPIO_PIN_CNF_INPUT_Pos) |
  (GPIO_PIN_CNF_PULL_Disabled << GPIO_PIN_CNF_PULL_Pos) |
  (GPIO_PIN_CNF_DRIVE_S0S1 << GPIO_PIN_CNF_DRIVE_Pos) | // Standard drive reduces 2.4GHz RF desense on LF pins
  (GPIO_PIN_CNF_SENSE_Disabled << GPIO_PIN_CNF_SENSE_Pos);
}

static inline void pinConfigInputPullup(uint32_t pin) {
 NRF_GPIO_Type* port = (pin < 32) ? NRF_P0 : NRF_P1;
 uint32_t idx = pin & 31U;
 port->PIN_CNF[idx] =
  (GPIO_PIN_CNF_DIR_Input << GPIO_PIN_CNF_DIR_Pos) |
  (GPIO_PIN_CNF_INPUT_Connect << GPIO_PIN_CNF_INPUT_Pos) |
  (GPIO_PIN_CNF_PULL_Pullup << GPIO_PIN_CNF_PULL_Pos) |
  (GPIO_PIN_CNF_DRIVE_S0S1 << GPIO_PIN_CNF_DRIVE_Pos) |
  (GPIO_PIN_CNF_SENSE_Disabled << GPIO_PIN_CNF_SENSE_Pos);
}

static inline bool pinRead(uint32_t pin) {
 NRF_GPIO_Type* port = (pin < 32) ? NRF_P0 : NRF_P1;
 uint32_t idx = pin & 31U;
 return ((port->IN >> idx) & 1UL) != 0;
}

static inline void csAssert(bool active) {
 NRF_GPIO_Type* port = (HUB_SPI_CS < 32) ? NRF_P0 : NRF_P1;
 uint32_t idx = HUB_SPI_CS & 31U;
 if (active) port->OUTCLR = (1UL << idx);
 else port->OUTSET = (1UL << idx);
}

static void spim2Init() {
 pinConfigOutput(HUB_SPI_CS, true);
 pinConfigOutput(HUB_SPI_SCK, false);
 pinConfigOutput(HUB_SPI_MOSI, false);
 pinConfigInputPullup(HUB_SPI_MISO);

 NRF_SPIM2->ENABLE = 0;
 NRF_SPIM2->PSEL.SCK  = HUB_SPI_SCK;
 NRF_SPIM2->PSEL.MOSI = HUB_SPI_MOSI;
 NRF_SPIM2->PSEL.MISO = HUB_SPI_MISO;
 NRF_SPIM2->FREQUENCY = SPIM_FREQUENCY_FREQUENCY_M4; // 4 MHz (128B in 256 us)
 NRF_SPIM2->CONFIG =
  (SPIM_CONFIG_ORDER_MsbFirst << SPIM_CONFIG_ORDER_Pos) |
  (SPIM_CONFIG_CPHA_Leading << SPIM_CONFIG_CPHA_Pos) |
  (SPIM_CONFIG_CPOL_ActiveHigh << SPIM_CONFIG_CPOL_Pos); // Mode 0
 NRF_SPIM2->TXD.LIST = 0;
 NRF_SPIM2->RXD.LIST = 0;
 NRF_SPIM2->ORC = 0x00;
 NRF_SPIM2->ENABLE = (SPIM_ENABLE_ENABLE_Enabled << SPIM_ENABLE_ENABLE_Pos);
}

static void handleS3Cmd(const slime_spi::SpiCmd& cmd) {
 if (cmd.cmdSeq == 0 || cmd.cmdSeq == s_lastCmdSeq) return;
 s_lastCmdSeq = cmd.cmdSeq;
 ++s_rxCmds;
 switch (cmd.cmdId) {
  case slime_spi::CMD_ENTER_PAIRING:
   s_pairingActive = true;
   break;
  case slime_spi::CMD_EXIT_PAIRING:
   s_pairingActive = false;
   break;
  case slime_spi::CMD_CLEAR_BONDS:
   s_pairedCount = 0;
   break;
  default:
   break;
 }
}

static void spim2TransferFrame(uint8_t count) {
 slime_spi::SpiFrame* frame = reinterpret_cast<slime_spi::SpiFrame*>(s_txBuf);
 memset(frame, 0, sizeof(slime_spi::SpiFrame));
 frame->count = count;
 frame->flags = uint8_t(
  (s_pairingActive ? slime_spi::FRAME_FLAG_PAIRING : 0U) |
  (s_esbReady ? slime_spi::FRAME_FLAG_ESB_READY : 0U) |
  (s_synthMode ? slime_spi::FRAME_FLAG_SYNTH_TEST : 0U));
 frame->pairedCount = s_synthMode ? 10 : s_pairedCount;
 frame->seq = s_frameSeq++;
 frame->ackCmdSeq = s_lastCmdSeq;
 for (uint8_t i = 0; i < count; ++i) {
  frame->samples[i] = s_batch[i];
 }
 slime_spi::finalizeFrame(*frame);

 memset(s_rxBuf, 0, slime_spi::CMD_BYTES);
 NRF_SPIM2->TXD.PTR    = reinterpret_cast<uint32_t>(s_txBuf);
 NRF_SPIM2->TXD.MAXCNT = slime_spi::FRAME_BYTES;
 NRF_SPIM2->RXD.PTR    = reinterpret_cast<uint32_t>(s_rxBuf);
 NRF_SPIM2->RXD.MAXCNT = slime_spi::FRAME_BYTES;
 NRF_SPIM2->EVENTS_END = 0;
 NRF_SPIM2->EVENTS_STOPPED = 0;

 csAssert(true);
 // Safe setup margin for ESP32-S3 SPI slave CS edge detect (~12 us)
 delayMicroseconds(12);
 NRF_SPIM2->TASKS_START = 1;
 uint32_t startUs = micros();
 bool timedOut = false;
 while (!NRF_SPIM2->EVENTS_END) {
  if (uint32_t(micros() - startUs) > 5000U) {
   timedOut = true;
   NRF_SPIM2->TASKS_STOP = 1;
   uint32_t stopUs = micros();
   while (!NRF_SPIM2->EVENTS_STOPPED && uint32_t(micros() - stopUs) < 1000U) {}
   break;
  }
 }
 delayMicroseconds(2);
 csAssert(false);
 if (timedOut) {
  return;
 }
 ++s_txFrames;

 slime_spi::SpiCmd cmd = {};
 if (slime_spi::decodeCmd(s_rxBuf, cmd)) {
  handleS3Cmd(cmd);
 }
}

static void flushBatch() {
 if (s_batchCount == 0) return;
 uint8_t n = s_batchCount;
 s_batchCount = 0;
 spim2TransferFrame(n);
}

static void enqueueSample(const slime_spi::TrackerSample& s) {
 if (s_batchCount == 0) {
  s_firstSampleUs = micros();
 }
 s_batch[s_batchCount++] = s;
 if (s_batchCount >= slime_spi::MAX_SAMPLES_PER_FRAME) {
  flushBatch();
 }
}

// 10-tracker 100 Hz smooth synthetic bench stream (1 sample every 1 ms round-robin).
static void pumpSyntheticBench(uint32_t nowUs) {
 if (!s_synthMode) return;
 if (uint32_t(nowUs - s_lastSynthTickUs) < 1000U) return;
 s_lastSynthTickUs = nowUs;

 static uint8_t idx = 0;
 float t = float(nowUs) * 1.0e-6f;
 float phase = t * 1.5f + float(idx) * 0.55f;
 float halfAngle = 0.35f * sinf(phase);
 float qw = cosf(halfAngle);
 float qx = sinf(halfAngle) * ((idx & 1) ? 0.577f : 1.0f);
 float qy = sinf(halfAngle) * ((idx & 1) ? 0.577f : 0.0f);
 float qz = sinf(halfAngle) * ((idx & 1) ? 0.577f : 0.0f);

 slime_spi::TrackerSample s = {};
 s.trackerId = idx;
 s.sensorId = 0;
 s.flags = uint8_t(slime_spi::SAMPLE_FLAG_HAS_ROT |
                   slime_spi::SAMPLE_FLAG_HAS_ACCEL |
                   slime_spi::SAMPLE_FLAG_HAS_BATT |
                   slime_spi::SAMPLE_FLAG_HAS_RSSI |
                   slime_spi::SAMPLE_FLAG_ONLINE);
 s.imuType = 10; // ICM42688P placeholder
 s.qx = int16_t(qx * 32767.0f);
 s.qy = int16_t(qy * 32767.0f);
 s.qz = int16_t(qz * 32767.0f);
 s.qw = int16_t(qw * 32767.0f);
 s.ax = int16_t(0);
 s.ay = int16_t(0);
 s.az = int16_t(0);
 s.battMv = uint16_t(3900 + idx * 10);
 s.battPct = uint8_t(75 + idx * 2);
 s.rssi = int8_t(-52 - idx);
 s.pktSeq = s_synthSeq[idx]++;
 s.accuracy = 3;
 s.tsUs = nowUs;
 enqueueSample(s);

 idx = uint8_t((idx + 1U) % 10U);
}

static void pollPairButton(uint32_t nowMs) {
 bool level = pinRead(HUB_BTN_PAIR); // true=released, false=pressed
 if (level != s_btnPrev && uint32_t(nowMs - s_btnDebounceMs) > 40U) {
  s_btnDebounceMs = nowMs;
  s_btnPrev = level;
  if (!level) {
   s_pairingActive = !s_pairingActive;
   if (Serial) {
    Serial.printf("PAIR=%d\n", s_pairingActive ? 1 : 0);
   }
  }
 }
}

static void pollSerialCommands() {
 while (Serial && Serial.available() > 0) {
  char c = char(Serial.read());
  if (c == 's') {
   Serial.printf("tx=%lu cmds=%lu pair=%d synth=%d esb=%d paired=%u\n",
                 static_cast<unsigned long>(s_txFrames),
                 static_cast<unsigned long>(s_rxCmds),
                 s_pairingActive ? 1 : 0,
                 s_synthMode ? 1 : 0,
                 s_esbReady ? 1 : 0,
                 static_cast<unsigned>(s_pairedCount));
  } else if (c == 't') {
   s_synthMode = !s_synthMode;
   Serial.printf("synth=%d\n", s_synthMode ? 1 : 0);
  } else if (c == 'p') {
   s_pairingActive = true;
   Serial.println("PAIR=1");
  } else if (c == 'x') {
   s_pairingActive = false;
   Serial.println("PAIR=0");
  } else if (c == '?') {
   Serial.println("cmds: s=status t=toggle_synth_10x100Hz p=pair_on x=pair_off");
  }
 }
}

} // namespace

// Hook for future real ESB receiver adapter (called whenever a tracker packet arrives).
extern "C" void pdhub_submit_tracker_sample(const slime_spi::TrackerSample* sample) {
 if (!sample) return;
 enqueueSample(*sample);
}

void setup() {
 Serial.begin(115200);
 pinConfigInputPullup(HUB_BTN_PAIR);
 spim2Init();
 s_lastHeartbeatMs = millis();
 s_lastSynthTickUs = micros();
}

void loop() {
 uint32_t nowMs = millis();
 uint32_t nowUs = micros();

 pollSerialCommands();
 pollPairButton(nowMs);
 pumpSyntheticBench(nowUs);

 if (s_batchCount > 0 && uint32_t(nowUs - s_firstSampleUs) >= BATCH_FLUSH_US) {
  flushBatch();
 } else if (s_batchCount == 0 && uint32_t(nowMs - s_lastHeartbeatMs) >= HEARTBEAT_MS) {
  s_lastHeartbeatMs = nowMs;
  spim2TransferFrame(0);
 }
}
