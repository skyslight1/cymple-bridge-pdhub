// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stdint.h>
#include <stddef.h>
namespace bridge {
constexpr size_t CYMPLE_UDP_MAX_PAYLOAD = 1388;
constexpr uint16_t UDP_PACING_MIN_US = 120;
constexpr uint16_t UDP_PACING_INIT_US = 180;
constexpr uint16_t UDP_PACING_MAX_US = 800;
constexpr uint8_t JPEG_QUALITY_DEFAULT = 7;
constexpr int8_t CAM_BRIGHTNESS_DEFAULT = 2;
constexpr bool CAM_AUTO_EXPOSURE_DEFAULT = true;
constexpr int8_t CAM_AE_LEVEL_DEFAULT = 0;
constexpr uint16_t CAM_AEC_VALUE_DEFAULT = 800;
constexpr uint8_t CAM_GAIN_CEILING_DEFAULT = 0;

constexpr uint8_t clampJpegQuality(int q) {
 if (q < 6) return 6;
 if (q > 20) return 20;
 return uint8_t(q);
}

constexpr int8_t clampBrightness(int v) {
 if (v < -2) return -2;
 if (v > 2) return 2;
 return int8_t(v);
}

constexpr int8_t clampAeLevel(int v) {
 if (v < -2) return -2;
 if (v > 2) return 2;
 return int8_t(v);
}

constexpr uint16_t clampAecValue(int v) {
 if (v < 0) return 0;
 if (v > 1200) return 1200;
 return uint16_t(v);
}

constexpr uint8_t clampGainCeiling(int v) {
 if (v < 0) return 0;
 if (v > 6) return 6;
 return uint8_t(v);
}

constexpr uint16_t ov3660GainCeilingReg(uint8_t gc) {
 switch (gc) {
  case 0: return 0;
  case 1: return 64;
  case 2: return 128;
  case 3: return 248;
  case 4: return 504;
  case 5: return 1016;
  default: return 1023;
 }
}

struct CameraSettings {
 uint8_t quality = JPEG_QUALITY_DEFAULT;
 int8_t brightness = CAM_BRIGHTNESS_DEFAULT;
 bool brightnessCustom = false;
 bool autoExposure = CAM_AUTO_EXPOSURE_DEFAULT;
 int8_t aeLevel = CAM_AE_LEVEL_DEFAULT;
 uint16_t aecValue = CAM_AEC_VALUE_DEFAULT;
 uint8_t gainCeiling = CAM_GAIN_CEILING_DEFAULT;

 constexpr bool operator==(const CameraSettings& o) const {
  return quality == o.quality && brightness == o.brightness &&
         brightnessCustom == o.brightnessCustom && autoExposure == o.autoExposure &&
         aeLevel == o.aeLevel && aecValue == o.aecValue && gainCeiling == o.gainCeiling;
 }
 constexpr bool operator!=(const CameraSettings& o) const { return !(*this == o); }
};

constexpr uint16_t adjustUdpPacingUs(uint16_t cur, bool frameOk, bool hadRetry) {
 if (!frameOk) {
  uint32_t next = uint32_t(cur) + 120U;
  return uint16_t(next > UDP_PACING_MAX_US ? UDP_PACING_MAX_US : next);
 }
 if (hadRetry) {
  uint32_t next = uint32_t(cur) + 40U;
  return uint16_t(next > UDP_PACING_MAX_US ? UDP_PACING_MAX_US : next);
 }
 return (cur > UDP_PACING_MIN_US + 15) ? uint16_t(cur - 15) : UDP_PACING_MIN_US;
}

struct TransportActivity {
 uint64_t started=0,lastValid=0;
 bool seen=false;
 explicit constexpr TransportActivity(uint64_t now=0):started(now){}
 constexpr void observe(uint64_t now,size_t bits){if(bits==2048){lastValid=now;seen=true;}}
 constexpr bool spi(uint64_t now)const{return now-(seen?lastValid:started)<3000000ULL;}
};
inline constexpr void cympleHeader(uint8_t* b,uint16_t offset,uint16_t total,uint16_t payload,uint8_t eye,uint8_t index){
 const uint16_t fields[]={5,uint16_t(8+payload),offset,total,payload};
 for(unsigned i=0;i<5;i++){b[i*2]=uint8_t(fields[i]);b[i*2+1]=uint8_t(fields[i]>>8);}
 b[10]=eye;b[11]=index;
}
}
