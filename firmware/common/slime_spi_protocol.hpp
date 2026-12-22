// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace slime_spi {

constexpr uint32_t FRAME_MAGIC = 0x314C5343U; // "CSL1" LE (nRF52840 -> ESP32-S3)
constexpr uint32_t CMD_MAGIC   = 0x31435343U; // "CSC1" LE (ESP32-S3 -> nRF52840)
constexpr uint8_t  PROTOCOL_VERSION = 1;

constexpr size_t FRAME_BYTES = 128; // 4-byte aligned for ESP32-S3 GDMA
constexpr size_t HEADER_BYTES = 12;
constexpr size_t SAMPLE_BYTES = 28;
constexpr size_t MAX_SAMPLES_PER_FRAME = 4;
constexpr size_t TRAILER_BYTES = 2;
constexpr size_t CMD_BYTES = 8;

// Frame flags (nRF -> S3)
constexpr uint8_t FRAME_FLAG_PAIRING    = 1U << 0;
constexpr uint8_t FRAME_FLAG_ESB_READY  = 1U << 1;
constexpr uint8_t FRAME_FLAG_SYNTH_TEST = 1U << 2;

// Sample flags
constexpr uint8_t SAMPLE_FLAG_HAS_ROT   = 1U << 0;
constexpr uint8_t SAMPLE_FLAG_HAS_ACCEL = 1U << 1;
constexpr uint8_t SAMPLE_FLAG_HAS_BATT  = 1U << 2;
constexpr uint8_t SAMPLE_FLAG_HAS_RSSI  = 1U << 3;
constexpr uint8_t SAMPLE_FLAG_CHARGING  = 1U << 4;
constexpr uint8_t SAMPLE_FLAG_ONLINE    = 1U << 5;

// Command IDs (S3 -> nRF via MISO)
enum CmdId : uint8_t {
 CMD_NOP             = 0,
 CMD_ENTER_PAIRING   = 1,
 CMD_EXIT_PAIRING    = 2,
 CMD_CLEAR_BONDS     = 3,
 CMD_PING            = 4,
 CMD_SET_CHANNEL_MIN = 5,
};

struct __attribute__((packed)) TrackerSample {
 uint8_t  trackerId;  // 0..15
 uint8_t  sensorId;   // 0=primary, 1=aux
 uint8_t  flags;      // SAMPLE_FLAG_*
 uint8_t  imuType;    // SlimeVR IMU enum (0=unknown, 10=ICM42688P, 12=LSM6DSV, etc.)
 int16_t  qx;         // Q15 quaternion (-32767..32767 => -1.0..+1.0)
 int16_t  qy;
 int16_t  qz;
 int16_t  qw;
 int16_t  ax;         // linear accel * 100 (m/s^2)
 int16_t  ay;
 int16_t  az;
 uint16_t battMv;     // millivolts (0 if unknown)
 uint8_t  battPct;    // 0..100
 int8_t   rssi;       // dBm
 uint8_t  pktSeq;     // tracker ESB packet seq
 uint8_t  accuracy;   // 0..3
 uint32_t tsUs;       // nRF52840 RX timestamp (micros)
};
static_assert(sizeof(TrackerSample) == SAMPLE_BYTES, "TrackerSample must be 28 bytes");

struct __attribute__((packed)) SpiFrame {
 uint32_t magic;
 uint8_t  version;
 uint8_t  count;      // 0..4
 uint8_t  flags;      // FRAME_FLAG_*
 uint8_t  pairedCount;
 uint32_t seq;
 TrackerSample samples[MAX_SAMPLES_PER_FRAME];
 uint8_t  ackCmdSeq;  // echoed last executed CSC1 cmdSeq from nRF52840
 uint8_t  reserved;
 uint16_t fletcher16; // LE fletcher16 over bytes [0..125]
};
static_assert(sizeof(SpiFrame) == FRAME_BYTES, "SpiFrame must be 128 bytes");

struct __attribute__((packed)) SpiCmd {
 uint32_t magic;
 uint8_t  cmdSeq;
 uint8_t  cmdId;
 uint8_t  arg;
 uint8_t  chk; // cmdSeq ^ cmdId ^ arg ^ 0xA5
};
static_assert(sizeof(SpiCmd) == CMD_BYTES, "SpiCmd must be 8 bytes");

inline uint16_t fletcher16(const uint8_t* data, size_t len) {
 uint32_t s1 = 0x55U;
 uint32_t s2 = 0xAAU;
 for (size_t i = 0; i < len; ++i) {
  s1 = (s1 + data[i]) % 255U;
  s2 = (s2 + s1) % 255U;
 }
 return uint16_t((s2 << 8) | s1);
}

constexpr uint8_t cmdCheck(uint8_t seq, uint8_t id, uint8_t arg) {
 return uint8_t(seq ^ id ^ arg ^ 0xA5U);
}

inline void finalizeFrame(SpiFrame& f) {
 f.magic = FRAME_MAGIC;
 f.version = PROTOCOL_VERSION;
 if (f.count > MAX_SAMPLES_PER_FRAME) f.count = MAX_SAMPLES_PER_FRAME;
 f.reserved = 0;
 f.fletcher16 = fletcher16(reinterpret_cast<const uint8_t*>(&f), FRAME_BYTES - TRAILER_BYTES);
}

inline bool validateFrame(const uint8_t* raw, size_t len) {
 if (!raw || len != FRAME_BYTES) return false;
 uint32_t m = uint32_t(raw[0]) | (uint32_t(raw[1]) << 8) |
              (uint32_t(raw[2]) << 16) | (uint32_t(raw[3]) << 24);
 if (m != FRAME_MAGIC) return false;
 if (raw[4] != PROTOCOL_VERSION) return false;
 if (raw[5] > MAX_SAMPLES_PER_FRAME) return false;
 uint16_t got = uint16_t(raw[FRAME_BYTES - 2]) | (uint16_t(raw[FRAME_BYTES - 1]) << 8);
 return got == fletcher16(raw, FRAME_BYTES - TRAILER_BYTES);
}

inline void encodeCmd(uint8_t* out8, uint8_t seq, uint8_t cmdId, uint8_t arg) {
 out8[0] = uint8_t(CMD_MAGIC & 0xFFU);
 out8[1] = uint8_t((CMD_MAGIC >> 8) & 0xFFU);
 out8[2] = uint8_t((CMD_MAGIC >> 16) & 0xFFU);
 out8[3] = uint8_t((CMD_MAGIC >> 24) & 0xFFU);
 out8[4] = seq;
 out8[5] = cmdId;
 out8[6] = arg;
 out8[7] = cmdCheck(seq, cmdId, arg);
}

inline bool decodeCmd(const uint8_t* in8, SpiCmd& out) {
 if (!in8) return false;
 uint32_t m = uint32_t(in8[0]) | (uint32_t(in8[1]) << 8) |
              (uint32_t(in8[2]) << 16) | (uint32_t(in8[3]) << 24);
 if (m != CMD_MAGIC) return false;
 if (in8[7] != cmdCheck(in8[4], in8[5], in8[6])) return false;
 out.magic = m;
 out.cmdSeq = in8[4];
 out.cmdId = in8[5];
 out.arg = in8[6];
 out.chk = in8[7];
 return true;
}

} // namespace slime_spi
