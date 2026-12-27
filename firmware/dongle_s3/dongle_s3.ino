// SPDX-License-Identifier: GPL-3.0-or-later
// CympleFaceTracking + SmolSlime PD Hub v0.4 — ESP32-S3 Super Mini firmware
//   - ESP-NOW RX (Ch 6 default): dual-eye Cymple V2 video -> USB "CYU2" + stats "CYS2"
//   - SPI2 DMA Slave (GPIO10..13): ping-pong persistent txns for nRF52840 -> USB "CYT2"
//   - I2C FUSB302BMPX (GPIO4/5/6, EN=GPIO7, ADC=GPIO9): Quest 2 PR_SWAP 5V/3A -> USB "CYP2"
#include <Arduino.h>
#include <WiFi.h>
#include <driver/spi_slave.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <nvs_flash.h>
#include <esp32-hal-tinyusb.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <string.h>
#include "espnow_protocol.hpp"
#include "slime_spi_protocol.hpp"
#include "fusb302_pd.hpp"

#if ARDUINO_USB_MODE != 0
#error "dongle_s3 requires TinyUSB OTG mode (USBMode=default, ARDUINO_USB_MODE=0)"
#endif

namespace {

// --- PD Hub v0.4 Hardware Pin Map (DESIGN_v04.md §4.1) ---
constexpr int PIN_I2C_SDA     = 4;
constexpr int PIN_I2C_SCL     = 5;
constexpr int PIN_PD_INT_N    = 6;
constexpr int PIN_VBUS_Q2_EN  = 7;
constexpr int PIN_NRF_RST     = 8;
constexpr int PIN_VBUS_Q2_ADC = 9;
constexpr int PIN_SPI_CS      = 10;
constexpr int PIN_SPI_MOSI    = 11;
constexpr int PIN_SPI_SCK     = 12;
constexpr int PIN_SPI_MISO    = 13;

// --- ESP32-S3 SuperMini RF & Thermal Tuning (overridable via -D flags) ---
// esp_wifi_set_max_tx_power units are 0.25 dBm: 34 = 8.5 dBm, 40 = 10 dBm, 44 = 11 dBm, 80 = 20 dBm.
// Lowering TX power reduces ME6217C33 LDO heating, voltage droop, and ceramic-antenna mismatch loss.
#ifndef DONGLE_TX_POWER_QDBM
#define DONGLE_TX_POWER_QDBM 34
#endif
// Manual 2.4 GHz country/channel policy (CN channels 1..13) to match local routers.
#ifndef DONGLE_WIFI_COUNTRY_CC
#define DONGLE_WIFI_COUNTRY_CC "CN"
#endif
#ifndef DONGLE_WIFI_SCHAN
#define DONGLE_WIFI_SCHAN 1
#endif
#ifndef DONGLE_WIFI_NCHAN
#define DONGLE_WIFI_NCHAN 13
#endif
// Onboard SuperMini dual LED on GPIO48 (WS2812 RGB + red LED on some revisions); set -1 to disable.
#ifndef DONGLE_ONBOARD_LED_PIN
#define DONGLE_ONBOARD_LED_PIN 48
#endif
// Override precompiled TinyUSB CDC TX FIFO size (default 64 B -> 2048 B) via
// linker flag -Wl,--wrap=tu_edpt_stream_init in build.py (zero global core edits).
// Set 0 to leave stock 64 B FIFO untouched.
#ifndef DONGLE_CDC_TX_BUFSIZE
#define DONGLE_CDC_TX_BUFSIZE 2048
#endif
// Default keeps 11B|11G|11N because eye-tracking cameras transmit ESP-NOW video at 11G 12M/6M.
// Only define DONGLE_WIFI_FORCE_11B for low-rate bench testing (it will drop 11G/11N eye video!).

// --- Video Ring (ESP-NOW -> USB "CYU2") ---
// 88 slots (~124 KB) absorb dual-eye simultaneous bursts while leaving >110 KB RAM free.
constexpr size_t RING_SLOTS = 88;
constexpr size_t SLOT_MAX_BYTES =
 bridge::USB_VIDEO_HEADER_BYTES + 12 + bridge::CYMPLE_UDP_MAX_PAYLOAD + bridge::USB_VIDEO_TRAILER_BYTES;

// Deferred-modulo Fletcher-16: exact match to bridge::fletcher16 for len <= 2048 B
// (max s2 = 170 + 2048*85 + 255*2048*2049/2 ≈ 5.35e8 << UINT32_MAX).
constexpr uint16_t fletcher16Fast(const uint8_t* data, size_t len) {
 uint32_t s1 = 0x55U;
 uint32_t s2 = 0xAAU;
 for (size_t i = 0; i < len; ++i) {
  s1 += data[i];
  s2 += s1;
 }
 s1 %= 255U;
 s2 %= 255U;
 return uint16_t((s2 << 8) | s1);
}
constexpr uint8_t FLETCHER_TEST_VEC[] = {'C','Y','M','P','L','E','_','T','E','S','T', 0xFF, 0x00, 0xFE, 0x7F};
static_assert(fletcher16Fast(FLETCHER_TEST_VEC, sizeof(FLETCHER_TEST_VEC)) ==
              bridge::fletcher16(FLETCHER_TEST_VEC, sizeof(FLETCHER_TEST_VEC)),
              "fletcher16Fast must match bridge::fletcher16");

struct UsbSlot {
 uint16_t totalLen = 0;
 uint8_t buf[SLOT_MAX_BYTES] = {};
};

static UsbSlot ring[RING_SLOTS];
static portMUX_TYPE ringMux = portMUX_INITIALIZER_UNLOCKED;
static volatile size_t ringHead = 0;
static volatile size_t ringTail = 0;

// --- Tracking Ring (SPI2 Slave -> USB "CYT2") ---
constexpr size_t SLIME_RING_SLOTS = 24;
constexpr size_t SLIME_SLOT_MAX_BYTES =
 bridge::USB_TRACKING_HEADER_BYTES +
 slime_spi::MAX_SAMPLES_PER_FRAME * slime_spi::SAMPLE_BYTES +
 bridge::USB_TRACKING_TRAILER_BYTES;

struct SlimeSlot {
 uint16_t totalLen = 0;
 uint8_t buf[SLIME_SLOT_MAX_BYTES] = {};
};

static SlimeSlot slimeRing[SLIME_RING_SLOTS];
static portMUX_TYPE slimeMux = portMUX_INITIALIZER_UNLOCKED;
static volatile size_t slimeHead = 0;
static volatile size_t slimeTail = 0;

// --- Shared Telemetry & Control ---
static volatile uint32_t leftPkts = 0;
static volatile uint32_t rightPkts = 0;
static volatile uint32_t ringDrops = 0;
static volatile uint32_t usbDrops = 0;
static volatile int8_t lastRssi = 0;

static volatile uint32_t slimeRxFrames = 0;
static volatile uint32_t slimeBadFrames = 0;
static volatile uint32_t slimeDrops = 0;
static volatile uint8_t slimePairedCount = 0;
static volatile uint8_t slimeFrameFlags = 0;

// Single-command queue with ACK clearing (prevents stale command replay after nRF reset)
static volatile uint8_t pendingCmdSeq = 0;
static volatile uint8_t pendingCmdId = slime_spi::CMD_NOP;
static volatile uint8_t pendingCmdArg = 0;
static volatile bool    pendingCmdActive = false;

static bool g_espNowOk = false;
static TaskHandle_t usbTxTaskHandle = nullptr;
static constexpr uint8_t BCAST_MAC[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};

static fusb302::Fusb302PdController pdCtrl(
 PIN_I2C_SDA, PIN_I2C_SCL, PIN_PD_INT_N, PIN_VBUS_Q2_EN, PIN_VBUS_Q2_ADC);

static void queueNrfCmd(uint8_t cmdId, uint8_t arg = 0) {
 portENTER_CRITICAL(&slimeMux);
 uint8_t nextSeq = uint8_t(pendingCmdSeq + 1U);
 if (nextSeq == 0) nextSeq = 1; // keep 0 reserved for reset/idle
 pendingCmdSeq = nextSeq;
 pendingCmdId = cmdId;
 pendingCmdArg = arg;
 pendingCmdActive = true;
 portEXIT_CRITICAL(&slimeMux);
}

static void fillCmdTxBuffer(uint8_t* txBuf) {
 uint8_t cSeq = 0, cId = slime_spi::CMD_NOP, cArg = 0;
 portENTER_CRITICAL(&slimeMux);
 if (pendingCmdActive) {
  cSeq = pendingCmdSeq;
  cId = pendingCmdId;
  cArg = pendingCmdArg;
 }
 portEXIT_CRITICAL(&slimeMux);
 memset(txBuf, 0, slime_spi::FRAME_BYTES);
 slime_spi::encodeCmd(txBuf, cSeq, cId, cArg);
}

// TinyUSB CDC TX FIFO on ESP32-S3 is only 64 B (CFG_TUD_CDC_TX_BUFSIZE=64).
// Stream directly via tud_cdc_n_write() (usbTxTask is the sole writer).
// When flushAtEnd=false and another packet is already queued, skip the trailing
// short-packet flush so the next packet packs tightly into the 64 B FIFO.
static inline bool serialWriteChunked(const uint8_t* data, size_t len, uint32_t timeoutMs = 20, bool flushAtEnd = true) {
 size_t off = 0;
 uint32_t lastProgressMs = millis();
 uint32_t spinStartUs = micros();
 while (off < len) {
  if (!tud_cdc_n_connected(0)) {
   return false;
  }
  size_t avail = tud_cdc_n_write_available(0);
  if (avail > 0) {
   size_t chunk = (len - off < avail) ? (len - off) : avail;
   size_t sent = tud_cdc_n_write(0, data + off, chunk);
   if (sent > 0) {
    off += sent;
    lastProgressMs = millis();
    spinStartUs = micros();
    if (sent == avail || (flushAtEnd && off == len)) {
     tud_cdc_n_write_flush(0);
    }
    continue;
   }
  }
  tud_cdc_n_write_flush(0);
  if (uint32_t(millis() - lastProgressMs) >= timeoutMs) {
   return false;
  }
  if (uint32_t(micros() - spinStartUs) >= 1000U) {
   vTaskDelay(1);
   spinStartUs = micros();
  } else {
   taskYIELD();
  }
 }
 return true;
}

// Single producer (Wi-Fi RX task on Core 0); ringMux guards index transitions only.
static void onEspNowRecv(const esp_now_recv_info_t* info, const uint8_t* data, int len) {
 if (!data || len < int(bridge::ESPNOW_VIDEO_HEADER_BYTES + 12) ||
     len > int(bridge::ESPNOW_VIDEO_HEADER_BYTES + 12 + bridge::CYMPLE_UDP_MAX_PAYLOAD)) {
  return;
 }
 if (bridge::readLe32(data) != bridge::ESPNOW_VIDEO_MAGIC) {
  return;
 }
 const uint8_t* cymple = data + bridge::ESPNOW_VIDEO_HEADER_BYTES;
 const uint16_t payloadLen = uint16_t(len - bridge::ESPNOW_VIDEO_HEADER_BYTES);
 const uint8_t eye = cymple[10];
 if (eye > 1) {
  return;
 }
 const int8_t rssi = (info && info->rx_ctrl) ? int8_t(info->rx_ctrl->rssi) : 0;

 portENTER_CRITICAL(&ringMux);
 size_t head = ringHead;
 size_t tail = ringTail;
 size_t next = (head + 1U) % RING_SLOTS;
 if (next == tail) {
  ++ringDrops;
  portEXIT_CRITICAL(&ringMux);
  return;
 }
 portEXIT_CRITICAL(&ringMux);

 UsbSlot& s = ring[head];
 bridge::encodeUsbVideoHeader(s.buf, payloadLen, eye);
 memcpy(s.buf + bridge::USB_VIDEO_HEADER_BYTES, cymple, payloadLen);
 uint16_t sum = fletcher16Fast(cymple, payloadLen);
 s.buf[bridge::USB_VIDEO_HEADER_BYTES + payloadLen] = uint8_t(sum & 0xFFU);
 s.buf[bridge::USB_VIDEO_HEADER_BYTES + payloadLen + 1] = uint8_t((sum >> 8) & 0xFFU);
 s.totalLen = uint16_t(bridge::USB_VIDEO_HEADER_BYTES + payloadLen + bridge::USB_VIDEO_TRAILER_BYTES);

 portENTER_CRITICAL(&ringMux);
 ringHead = next;
 if (eye == 0) ++leftPkts;
 else ++rightPkts;
 lastRssi = rssi;
 portEXIT_CRITICAL(&ringMux);

 if (usbTxTaskHandle) {
  xTaskNotifyGive(usbTxTaskHandle);
 }
}

// SPI2 Slave RX task (Core 1 prio 4): ping-pong persistent DMA transactions (fixes audit B1).
static void slimeSpiTask(void*) {
 spi_bus_config_t buscfg = {};
 buscfg.mosi_io_num = PIN_SPI_MOSI;
 buscfg.miso_io_num = PIN_SPI_MISO;
 buscfg.sclk_io_num = PIN_SPI_SCK;
 buscfg.quadwp_io_num = -1;
 buscfg.quadhd_io_num = -1;
 buscfg.max_transfer_sz = int(slime_spi::FRAME_BYTES);

 constexpr int QUEUE_DEPTH = 2;
 spi_slave_interface_config_t slvcfg = {};
 slvcfg.spics_io_num = PIN_SPI_CS;
 slvcfg.flags = 0;
 slvcfg.queue_size = QUEUE_DEPTH;
 slvcfg.mode = 0; // CPOL=0, CPHA=0

 if (spi_slave_initialize(SPI2_HOST, &buscfg, &slvcfg, SPI_DMA_CH_AUTO) != ESP_OK) {
  vTaskDelete(nullptr);
  return;
 }

 uint8_t* txBuf[QUEUE_DEPTH] = {};
 uint8_t* rxBuf[QUEUE_DEPTH] = {};
 static spi_slave_transaction_t txns[QUEUE_DEPTH];

 for (int i = 0; i < QUEUE_DEPTH; ++i) {
  txBuf[i] = static_cast<uint8_t*>(
   heap_caps_malloc(slime_spi::FRAME_BYTES, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL));
  rxBuf[i] = static_cast<uint8_t*>(
   heap_caps_malloc(slime_spi::FRAME_BYTES, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL));
  if (!txBuf[i] || !rxBuf[i]) {
   for (int j = 0; j < QUEUE_DEPTH; ++j) {
    if (txBuf[j]) heap_caps_free(txBuf[j]);
    if (rxBuf[j]) heap_caps_free(rxBuf[j]);
   }
   vTaskDelete(nullptr);
   return;
  }
  memset(rxBuf[i], 0, slime_spi::FRAME_BYTES);
  fillCmdTxBuffer(txBuf[i]);
  memset(&txns[i], 0, sizeof(spi_slave_transaction_t));
  txns[i].length = slime_spi::FRAME_BYTES * 8U;
  txns[i].tx_buffer = txBuf[i];
  txns[i].rx_buffer = rxBuf[i];
  txns[i].user = reinterpret_cast<void*>(uintptr_t(i));
  spi_slave_queue_trans(SPI2_HOST, &txns[i], portMAX_DELAY);
 }

 for (;;) {
  spi_slave_transaction_t* done = nullptr;
  esp_err_t err = spi_slave_get_trans_result(SPI2_HOST, &done, portMAX_DELAY);
  if (err != ESP_OK || !done) {
   vTaskDelay(1);
   continue;
  }
  const int idx = int(reinterpret_cast<uintptr_t>(done->user));
  const uint8_t* rx = rxBuf[idx];

  if (done->trans_len >= slime_spi::FRAME_BYTES * 8U) {
   if (slime_spi::validateFrame(rx, slime_spi::FRAME_BYTES)) {
    const uint8_t count = rx[5];
    const uint8_t fflags = rx[6];
    const uint8_t paired = rx[7];
    const uint8_t ackSeq = rx[124]; // SpiFrame.ackCmdSeq

    portENTER_CRITICAL(&slimeMux);
    ++slimeRxFrames;
    slimeFrameFlags = fflags;
    slimePairedCount = paired;
    if (pendingCmdActive && ackSeq == pendingCmdSeq) {
     pendingCmdActive = false;
     pendingCmdId = slime_spi::CMD_NOP;
    }
    portEXIT_CRITICAL(&slimeMux);

    if (count > 0) {
     const uint16_t payloadLen = uint16_t(size_t(count) * slime_spi::SAMPLE_BYTES);
     const uint8_t* samplesPtr = rx + slime_spi::HEADER_BYTES;

     portENTER_CRITICAL(&slimeMux);
     size_t head = slimeHead;
     size_t tail = slimeTail;
     size_t next = (head + 1U) % SLIME_RING_SLOTS;
     bool full = (next == tail);
     if (full) ++slimeDrops;
     portEXIT_CRITICAL(&slimeMux);

     if (!full) {
      SlimeSlot& slot = slimeRing[head];
      uint8_t outFlags = uint8_t((count & 0x0FU) | ((fflags & 0x07U) << 4));
      bridge::encodeUsbTrackingHeader(slot.buf, payloadLen, outFlags);
      memcpy(slot.buf + bridge::USB_TRACKING_HEADER_BYTES, samplesPtr, payloadLen);
      bridge::encodeUsbVideoTrailer(
       slot.buf + bridge::USB_TRACKING_HEADER_BYTES + payloadLen, samplesPtr, payloadLen);
      slot.totalLen = uint16_t(
       bridge::USB_TRACKING_HEADER_BYTES + payloadLen + bridge::USB_TRACKING_TRAILER_BYTES);

      portENTER_CRITICAL(&slimeMux);
      slimeHead = next;
      portEXIT_CRITICAL(&slimeMux);

      if (usbTxTaskHandle) {
       xTaskNotifyGive(usbTxTaskHandle);
      }
     }
    }
   } else {
    portENTER_CRITICAL(&slimeMux);
    ++slimeBadFrames;
    portEXIT_CRITICAL(&slimeMux);
   }
  }

  // Re-queue this persistent buffer slot immediately with latest command state
  fillCmdTxBuffer(txBuf[idx]);
  done->trans_len = 0;
  if (spi_slave_queue_trans(SPI2_HOST, done, portMAX_DELAY) != ESP_OK) {
   vTaskDelay(1);
  }
 }
}

// Single consumer (Core 1 prio 3): owns Serial RX/TX, PD state machine, DongleBeacon TX, telemetry.
static void usbTxTask(void*) {
 uint32_t rxWin = 0;
 uint32_t lastHostPingMs = 0;
 uint32_t lastBeaconMs = millis() - 200U;
 uint32_t lastStatsMs = millis();
 uint32_t beaconSeq = 0;
 uint8_t rateOverride = 0;
 bool releasing = false;
 uint32_t releaseStartMs = 0;

 for (;;) {
  while (Serial.available() > 0) {
   int c = Serial.read();
   if (c < 0) break;
   rxWin = (rxWin >> 8) | (uint32_t(uint8_t(c)) << 24);
   if (rxWin == bridge::USB_HOST_PING_MAGIC) {
    lastHostPingMs = millis();
    releasing = false;
   } else if (rxWin == bridge::USB_HOST_RELEASE_MAGIC) {
    releasing = true;
    releaseStartMs = millis();
   } else if (rxWin == bridge::USB_CMD_PAIR_START_MAGIC) {
    queueNrfCmd(slime_spi::CMD_ENTER_PAIRING, 0);
   } else if (rxWin == bridge::USB_CMD_PAIR_STOP_MAGIC) {
    queueNrfCmd(slime_spi::CMD_EXIT_PAIRING, 0);
   } else if (rxWin == bridge::USB_CMD_PD_DISABLE_MAGIC) {
    pdCtrl.setAutoSwapEnabled(false);
   } else if (rxWin == bridge::USB_CMD_PD_ENABLE_MAGIC) {
    pdCtrl.setAutoSwapEnabled(true);
   } else if ((rxWin & 0x00FFFFFFU) == 0x00525943U) { // "CYR" + hex digit 0..B
    uint8_t ch = uint8_t(rxWin >> 24);
    int v = -1;
    if (ch >= '0' && ch <= '9') v = ch - '0';
    else if (ch >= 'A' && ch <= 'B') v = 10 + (ch - 'A');
    else if (ch >= 'a' && ch <= 'b') v = 10 + (ch - 'a');
    if (v >= 0 && v <= bridge::ESPNOW_RATE_OVERRIDE_MAX) {
     rateOverride = uint8_t(v);
     lastHostPingMs = millis();
     releasing = false;
    }
   }
  }

  // Service FUSB302BMPX PD & VBUS_Q2 ADC safety monitor (fully non-blocking).
  pdCtrl.tick();

  uint32_t now = millis();
  bool pingFresh = (lastHostPingMs != 0) &&
                   (uint32_t(now - lastHostPingMs) < bridge::ESPNOW_HOST_TIMEOUT_MS);
  bool dtrConn = tud_cdc_n_connected(0);
  bool hostActive = dtrConn && pingFresh && !releasing;

  if (g_espNowOk) {
   if (releasing) {
    uint32_t relElapsed = uint32_t(now - releaseStartMs);
    if (relElapsed < 1000U) {
     if (uint32_t(now - lastBeaconMs) >= 100U) {
      lastBeaconMs = now;
      bridge::DongleBeacon b;
      b.channel = bridge::ESPNOW_DIRECT_CHANNEL;
      b.flags = bridge::makeDongleFlags(false, true, 0);
      b.seq = beaconSeq++;
      portENTER_CRITICAL(&ringMux);
      b.rxTotal = leftPkts + rightPkts;
      portEXIT_CRITICAL(&ringMux);
      esp_now_send(BCAST_MAC, reinterpret_cast<const uint8_t*>(&b), sizeof(b));
     }
    } else if (relElapsed >= 7000U) {
     releasing = false;
    }
   } else if (uint32_t(now - lastBeaconMs) >= 200U) {
    lastBeaconMs = now;
    bridge::DongleBeacon b;
    b.channel = bridge::ESPNOW_DIRECT_CHANNEL;
    b.flags = bridge::makeDongleFlags(hostActive, false, rateOverride);
    b.seq = beaconSeq++;
    portENTER_CRITICAL(&ringMux);
    b.rxTotal = leftPkts + rightPkts;
    portEXIT_CRITICAL(&ringMux);
    esp_now_send(BCAST_MAC, reinterpret_cast<const uint8_t*>(&b), sizeof(b));
   }
  }

  if (dtrConn && uint32_t(now - lastStatsMs) >= 1000U) {
   lastStatsMs = now;
   uint32_t lp, rp, rd, ud;
   int8_t rssi;
   portENTER_CRITICAL(&ringMux);
   lp = leftPkts;
   rp = rightPkts;
   rd = ringDrops;
   ud = usbDrops;
   rssi = lastRssi;
   portEXIT_CRITICAL(&ringMux);

   uint8_t stats[bridge::USB_STATS_PACKET_BYTES];
   uint8_t statsFlags = uint8_t((hostActive ? bridge::DONGLE_FLAG_HOST_ACTIVE : 0U) |
                                ((rateOverride & 0x0FU) << 4));
   bridge::encodeUsbStatsPacket(stats, lp, rp, rd, ud,
                                bridge::ESPNOW_DIRECT_CHANNEL, rssi,
                                statsFlags);
   if (!serialWriteChunked(stats, sizeof(stats), 5)) {
    portENTER_CRITICAL(&ringMux);
    ++usbDrops;
    portEXIT_CRITICAL(&ringMux);
   }

   fusb302::PdTelemetry pt = pdCtrl.telemetry();
   uint8_t pdPkt[bridge::USB_PD_STATUS_PACKET_BYTES];
   bridge::encodeUsbPdStatusPacket(
    pdPkt, pt.state, pt.ccPin, pt.flags, pt.chipId,
    pt.vbusMv, pt.contractMv, pt.contractMa,
    pt.swapCount, pt.lastRxMsgType, pt.rxPktCount);
   if (!serialWriteChunked(pdPkt, sizeof(pdPkt), 5)) {
    portENTER_CRITICAL(&ringMux);
    ++usbDrops;
    portEXIT_CRITICAL(&ringMux);
   }

   int8_t actualTxQdbm = 0;
   esp_wifi_get_max_tx_power(&actualTxQdbm);
   float dieTempF = temperatureRead();
   int8_t dieTempC = (dieTempF >= -40.0f && dieTempF <= 125.0f) ? int8_t(dieTempF + (dieTempF >= 0.0f ? 0.5f : -0.5f)) : int8_t(-128);
   uint8_t diagPkt[bridge::USB_DIAG_PACKET_BYTES];
   bridge::encodeUsbDiagPacket(diagPkt, actualTxQdbm, dieTempC, uint16_t(getCpuFrequencyMhz()),
                               uint8_t(g_espNowOk ? 1U : 0U));
   if (!serialWriteChunked(diagPkt, sizeof(diagPkt), 5)) {
    portENTER_CRITICAL(&ringMux);
    ++usbDrops;
    portEXIT_CRITICAL(&ringMux);
   }
  }

  bool pushedAny = false;
  bool backpressure = false;

  // Priority drain: tiny low-latency SmolSlime tracking packets ("CYT2") first
  constexpr unsigned MAX_SLIME_DRAIN = 4;
  for (unsigned n = 0; n < MAX_SLIME_DRAIN; ++n) {
   portENTER_CRITICAL(&slimeMux);
   size_t tail = slimeTail;
   size_t head = slimeHead;
   portEXIT_CRITICAL(&slimeMux);
   if (tail == head) break;

   size_t nextTail = (tail + 1U) % SLIME_RING_SLOTS;
   const SlimeSlot& sslot = slimeRing[tail];
   if (hostActive && !serialWriteChunked(sslot.buf, sslot.totalLen, 15, nextTail == head)) {
    portENTER_CRITICAL(&ringMux);
    ++usbDrops;
    portEXIT_CRITICAL(&ringMux);
    backpressure = true;
   }

   portENTER_CRITICAL(&slimeMux);
   slimeTail = nextTail;
   portEXIT_CRITICAL(&slimeMux);
   if (backpressure) break;
   pushedAny = true;
  }

  // Drain eye-tracking video packets ("CYU2") zero-copy directly from ring[tail]
  constexpr unsigned MAX_DRAIN_PER_ITER = 32;
  if (!backpressure) {
   for (unsigned n = 0; n < MAX_DRAIN_PER_ITER; ++n) {
    portENTER_CRITICAL(&ringMux);
    size_t tail = ringTail;
    size_t head = ringHead;
    portEXIT_CRITICAL(&ringMux);
    if (tail == head) break;

    size_t nextTail = (tail + 1U) % RING_SLOTS;
    const UsbSlot& vslot = ring[tail];
    if (hostActive && !serialWriteChunked(vslot.buf, vslot.totalLen, 20, nextTail == head)) {
     portENTER_CRITICAL(&ringMux);
     ++usbDrops;
     portEXIT_CRITICAL(&ringMux);
     backpressure = true;
    }

    portENTER_CRITICAL(&ringMux);
    ringTail = nextTail;
    portEXIT_CRITICAL(&ringMux);
    if (backpressure) break;
    pushedAny = true;
   }
  }

  if (backpressure) {
   vTaskDelay(1);
  } else if (pushedAny) {
   taskYIELD();
  } else {
   ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(5));
  }
 }
}

} // namespace

#if DONGLE_CDC_TX_BUFSIZE > 64
// Expands TinyUSB CDC device TX software FIFO from stock 64 B to DONGLE_CDC_TX_BUFSIZE
// (power of 2, <= 16384 B). Linked with -Wl,--wrap=tu_edpt_stream_init.
// Note: TinyUSB USB FS bulk endpoint hardware packet size stays standard 64 B;
// only the internal RAM FIFO expands so writes pipeline across USB transactions.
alignas(4) static uint8_t g_cdcTxBigBuf[2][DONGLE_CDC_TX_BUFSIZE];
static uint8_t g_cdcTxBigIdx = 0;

extern "C" bool __real_tu_edpt_stream_init(void* s, bool is_host, bool is_tx,
                                           bool overwritable, uint8_t* buf,
                                           uint16_t bufsize, uint8_t* ep_buf);
extern "C" bool __wrap_tu_edpt_stream_init(void* s, bool is_host, bool is_tx,
                                           bool overwritable, uint8_t* buf,
                                           uint16_t bufsize, uint8_t* ep_buf) {
 if (!is_host && is_tx && bufsize == 64U && ep_buf == nullptr && g_cdcTxBigIdx < 2U) {
  buf = g_cdcTxBigBuf[g_cdcTxBigIdx++];
  bufsize = uint16_t(DONGLE_CDC_TX_BUFSIZE);
 }
 return __real_tu_edpt_stream_init(s, is_host, is_tx, overwritable, buf, bufsize, ep_buf);
}
#endif

void setup() {
 // Safety first: keep VBUS_Q2 OFF and nRF52840 RESET released before USB/Wi-Fi init.
 pinMode(PIN_NRF_RST, INPUT_PULLUP);
 pdCtrl.begin();

 esp_log_level_set("*", ESP_LOG_NONE);
#if DONGLE_ONBOARD_LED_PIN >= 0
 // Reset WS2812 RGB LED to off, release RMT clock, and hold pin LOW (reduces 3.3V LDO load).
 rgbLedWrite(DONGLE_ONBOARD_LED_PIN, 0, 0, 0);
 delayMicroseconds(100);
 rmtDeinit(DONGLE_ONBOARD_LED_PIN);
 pinMode(DONGLE_ONBOARD_LED_PIN, OUTPUT);
 digitalWrite(DONGLE_ONBOARD_LED_PIN, LOW);
#endif
 Serial.enableReboot(false);
 Serial.setDebugOutput(false);
 Serial.setRxBufferSize(256);
 Serial.setTxTimeoutMs(0); // Non-blocking atomic writes via availableForWrite()
 Serial.begin(115200);

 // Ensure NVS is healthy before Wi-Fi starts so PHY RF calibration data loads/saves cleanly.
 esp_err_t nvsErr = nvs_flash_init();
 if (nvsErr == ESP_ERR_NVS_NO_FREE_PAGES || nvsErr == ESP_ERR_NVS_NEW_VERSION_FOUND) {
  nvs_flash_erase();
  nvs_flash_init();
 }

 WiFi.persistent(false);
 WiFi.mode(WIFI_STA);
 WiFi.disconnect(false, false);
 WiFi.setSleep(false);
 esp_wifi_set_ps(WIFI_PS_NONE);
 wifi_country_t country = {};
 country.cc[0] = DONGLE_WIFI_COUNTRY_CC[0];
 country.cc[1] = DONGLE_WIFI_COUNTRY_CC[1];
 country.cc[2] = '\0';
 country.schan = DONGLE_WIFI_SCHAN;
 country.nchan = DONGLE_WIFI_NCHAN;
 country.max_tx_power = 20;
 country.policy = WIFI_COUNTRY_POLICY_MANUAL;
 esp_wifi_set_country(&country);
#ifdef DONGLE_WIFI_FORCE_11B
 esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B);
#else
 // Keep 11B|11G|11N enabled so 11G 12M/6M (and optional MCS0..4) eye-camera frames are received.
 esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N);
#endif
 esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20);
 esp_wifi_set_channel(bridge::ESPNOW_DIRECT_CHANNEL, WIFI_SECOND_CHAN_NONE);
 esp_wifi_set_max_tx_power(DONGLE_TX_POWER_QDBM);

 g_espNowOk = (esp_now_init() == ESP_OK);
 if (g_espNowOk) {
  esp_wifi_set_max_tx_power(DONGLE_TX_POWER_QDBM);
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, BCAST_MAC, 6);
  peer.channel = 0;
  peer.ifidx = WIFI_IF_STA;
  peer.encrypt = false;
  esp_now_add_peer(&peer);
 }

 xTaskCreatePinnedToCore(usbTxTask, "s3-usb-tx", 8192, nullptr, 3, &usbTxTaskHandle, 1);
 xTaskCreatePinnedToCore(slimeSpiTask, "slime-spi-rx", 4096, nullptr, 4, nullptr, 1);

 if (g_espNowOk) {
  esp_now_register_recv_cb(onEspNowRecv);
 }
}

void loop() {
 vTaskDelay(pdMS_TO_TICKS(1000));
}
