// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stddef.h>
#include <stdint.h>
#include "transport_policy.hpp"

namespace bridge {

constexpr uint8_t ESPNOW_DIRECT_CHANNEL = 1;
constexpr uint32_t DONGLE_BEACON_MAGIC = 0x32444543U; // "CED2" LE
constexpr uint32_t ESPNOW_VIDEO_MAGIC = 0x324E4543U;  // "CEN2" LE
constexpr uint32_t USB_VIDEO_MAGIC = 0x32555943U;     // "CYU2" LE
constexpr uint32_t USB_STATS_MAGIC = 0x32535943U;     // "CYS2" LE
constexpr uint32_t USB_HOST_PING_MAGIC = 0x32485943U; // "CYH2" LE
constexpr uint32_t USB_HOST_RELEASE_MAGIC = 0x32575943U; // "CYW2" LE

constexpr uint16_t DONGLE_FLAG_HOST_ACTIVE = 1U << 0;
constexpr uint16_t DONGLE_FLAG_RELEASE_WIFI = 1U << 1;
constexpr uint8_t ESPNOW_RATE_OVERRIDE_MAX = 11;

constexpr uint8_t dongleFlagsRateOverride(uint16_t flags) {
 return uint8_t((flags >> 4) & 0x0FU);
}

constexpr uint16_t makeDongleFlags(bool hostActive, bool releaseWifi, uint8_t rateOverride) {
 return uint16_t((hostActive ? DONGLE_FLAG_HOST_ACTIVE : 0U) |
                 (releaseWifi ? DONGLE_FLAG_RELEASE_WIFI : 0U) |
                 ((uint16_t(rateOverride) & 0x0FU) << 4));
}

constexpr size_t ESPNOW_VIDEO_HEADER_BYTES = 4;
constexpr size_t USB_VIDEO_HEADER_BYTES = 8;
constexpr size_t USB_VIDEO_TRAILER_BYTES = 2;
constexpr size_t USB_STATS_PACKET_BYTES = 24;

constexpr uint32_t ESPNOW_PROBE_MS = 2500;
constexpr uint32_t ESPNOW_DONGLE_TIMEOUT_MS = 4000;
constexpr uint32_t ESPNOW_HOST_TIMEOUT_MS = 3000;

struct DongleBeacon {
 uint32_t magic = DONGLE_BEACON_MAGIC;
 uint8_t version = 2;
 uint8_t channel = ESPNOW_DIRECT_CHANNEL;
 uint16_t flags = 0; // bit0: usbHostActive
 uint32_t seq = 0;
 uint32_t rxTotal = 0;
};
static_assert(sizeof(DongleBeacon) == 16, "DongleBeacon must be 16 bytes");

constexpr uint8_t usbVideoHeaderCheck(uint16_t payloadLen, uint8_t eye) {
 return uint8_t((payloadLen & 0xFFU) ^ ((payloadLen >> 8) & 0xFFU) ^ eye ^ 0xA5U);
}

constexpr uint16_t fletcher16(const uint8_t* data, size_t len) {
 uint32_t s1 = 0x55U;
 uint32_t s2 = 0xAAU;
 for (size_t i = 0; i < len; ++i) {
  s1 = (s1 + data[i]) % 255U;
  s2 = (s2 + s1) % 255U;
 }
 return uint16_t((s2 << 8) | s1);
}

constexpr void encodeUsbVideoTrailer(uint8_t* dst2, const uint8_t* payload, size_t len) {
 uint16_t sum = fletcher16(payload, len);
 dst2[0] = uint8_t(sum & 0xFFU);
 dst2[1] = uint8_t((sum >> 8) & 0xFFU);
}

constexpr void writeLe32(uint8_t* dst, uint32_t v) {
 dst[0] = uint8_t(v & 0xFFU);
 dst[1] = uint8_t((v >> 8) & 0xFFU);
 dst[2] = uint8_t((v >> 16) & 0xFFU);
 dst[3] = uint8_t((v >> 24) & 0xFFU);
}

constexpr uint32_t readLe32(const uint8_t* src) {
 return uint32_t(src[0]) | (uint32_t(src[1]) << 8) |
        (uint32_t(src[2]) << 16) | (uint32_t(src[3]) << 24);
}

constexpr void encodeUsbVideoHeader(uint8_t* hdr8, uint16_t payloadLen, uint8_t eye) {
 writeLe32(hdr8, USB_VIDEO_MAGIC);
 hdr8[4] = uint8_t(payloadLen & 0xFFU);
 hdr8[5] = uint8_t((payloadLen >> 8) & 0xFFU);
 hdr8[6] = eye;
 hdr8[7] = usbVideoHeaderCheck(payloadLen, eye);
}

constexpr uint8_t usbStatsXorCheck(const uint8_t* pkt24) {
 uint8_t x = 0x5AU;
 for (size_t i = 4; i < 23; ++i) {
  x ^= pkt24[i];
 }
 return x;
}

constexpr void encodeUsbStatsPacket(uint8_t* out24,
                                    uint32_t leftPkts,
                                    uint32_t rightPkts,
                                    uint32_t ringDrops,
                                    uint32_t usbDrops,
                                    uint8_t channel,
                                    int8_t lastRssi,
                                    uint8_t flags) {
 writeLe32(out24, USB_STATS_MAGIC);
 writeLe32(out24 + 4, leftPkts);
 writeLe32(out24 + 8, rightPkts);
 writeLe32(out24 + 12, ringDrops);
 writeLe32(out24 + 16, usbDrops);
 out24[20] = channel;
 out24[21] = uint8_t(lastRssi);
 out24[22] = flags;
 out24[23] = usbStatsXorCheck(out24);
}

} // namespace bridge
