// SPDX-License-Identifier: GPL-3.0-or-later
#include <Arduino.h>
#include <WiFi.h>
#include <esp_log.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp32-hal-tinyusb.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <string.h>
#include "espnow_protocol.hpp"

namespace {

constexpr size_t RING_SLOTS = 48;
constexpr size_t SLOT_MAX_BYTES =
 bridge::USB_VIDEO_HEADER_BYTES + 12 + bridge::CYMPLE_UDP_MAX_PAYLOAD + bridge::USB_VIDEO_TRAILER_BYTES;

struct UsbSlot {
 uint16_t totalLen = 0;
 uint8_t buf[SLOT_MAX_BYTES] = {};
};

static UsbSlot ring[RING_SLOTS];
static portMUX_TYPE ringMux = portMUX_INITIALIZER_UNLOCKED;
static volatile size_t ringHead = 0;
static volatile size_t ringTail = 0;

static volatile uint32_t leftPkts = 0;
static volatile uint32_t rightPkts = 0;
static volatile uint32_t ringDrops = 0;
static volatile uint32_t usbDrops = 0;
static volatile int8_t lastRssi = 0;

static TaskHandle_t usbTxTaskHandle = nullptr;
static constexpr uint8_t BCAST_MAC[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};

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
 bridge::encodeUsbVideoTrailer(s.buf + bridge::USB_VIDEO_HEADER_BYTES + payloadLen, cymple, payloadLen);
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

// Single consumer (Core 1 prio 3): owns Serial RX/TX, DongleBeacon TX, and CYS2 stats.
static void usbTxTask(void*) {
 uint32_t rxWin = 0;
 uint32_t lastHostPingMs = 0;
 uint32_t lastBeaconMs = millis() - 200U;
 uint32_t lastStatsMs = millis();
 uint32_t beaconSeq = 0;
 uint8_t rateOverride = 0;
 bool releasing = false;
 uint32_t releaseStartMs = 0;
 uint8_t localBuf[SLOT_MAX_BYTES];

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

  uint32_t now = millis();
  bool pingFresh = (lastHostPingMs != 0) &&
                   (uint32_t(now - lastHostPingMs) < bridge::ESPNOW_HOST_TIMEOUT_MS);
  bool dtrConn = tud_cdc_n_connected(0);
  bool hostActive = dtrConn && pingFresh && !releasing;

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
   if (Serial.write(stats, sizeof(stats)) != sizeof(stats)) {
    portENTER_CRITICAL(&ringMux);
    ++usbDrops;
    portEXIT_CRITICAL(&ringMux);
   }
  }

  bool pushedAny = false;
  bool backpressure = false;
  constexpr unsigned MAX_DRAIN_PER_ITER = 4;
  for (unsigned n = 0; n < MAX_DRAIN_PER_ITER; ++n) {
   portENTER_CRITICAL(&ringMux);
   size_t tail = ringTail;
   size_t head = ringHead;
   portEXIT_CRITICAL(&ringMux);
   if (tail == head) break;

   uint16_t len = ring[tail].totalLen;
   memcpy(localBuf, ring[tail].buf, len);

   portENTER_CRITICAL(&ringMux);
   ringTail = (tail + 1U) % RING_SLOTS;
   portEXIT_CRITICAL(&ringMux);

   pushedAny = true;
   if (hostActive) {
    size_t wr = Serial.write(localBuf, len);
    if (wr != len) {
     portENTER_CRITICAL(&ringMux);
     ++usbDrops;
     portEXIT_CRITICAL(&ringMux);
     backpressure = true;
     break;
    }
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

void setup() {
 esp_log_level_set("*", ESP_LOG_NONE);
 Serial.enableReboot(false);
 Serial.setDebugOutput(false);
 Serial.setRxBufferSize(256);
 Serial.setTxTimeoutMs(15);
 Serial.begin(115200);

 WiFi.persistent(false);
 WiFi.mode(WIFI_STA);
 WiFi.disconnect(false, false);
 WiFi.setSleep(false);
 esp_wifi_set_ps(WIFI_PS_NONE);
 esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N);
 esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20);
 esp_wifi_set_channel(bridge::ESPNOW_DIRECT_CHANNEL, WIFI_SECOND_CHAN_NONE);
 esp_wifi_set_max_tx_power(80);

 bool espNowOk = (esp_now_init() == ESP_OK);
 if (espNowOk) {
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, BCAST_MAC, 6);
  peer.channel = 0;
  peer.ifidx = WIFI_IF_STA;
  peer.encrypt = false;
  esp_now_add_peer(&peer);
 }

 xTaskCreatePinnedToCore(usbTxTask, "s3-usb-tx", 6144, nullptr, 3, &usbTxTaskHandle, 1);

 if (espNowOk) {
  esp_now_register_recv_cb(onEspNowRecv);
 }
}

void loop() {
 vTaskDelay(pdMS_TO_TICKS(1000));
}
