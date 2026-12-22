// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stdint.h>

namespace bridge {

enum class SyncMode : uint8_t {
 NONE = 0,
 MASTER = 1,
 WIRE = 2,
 ESPNOW = 3,
};

constexpr const char* syncModeName(SyncMode m) {
 switch (m) {
  case SyncMode::MASTER: return "MASTER";
  case SyncMode::WIRE: return "WIRE";
  case SyncMode::ESPNOW: return "ESPNOW";
  default: return "NONE";
 }
}

constexpr SyncMode selectSyncMode(bool wireFresh, bool espNowFresh) {
 if (wireFresh) return SyncMode::WIRE;
 if (espNowFresh) return SyncMode::ESPNOW;
 return SyncMode::NONE;
}

constexpr int32_t wrapPhaseErrorUs(int32_t diffUs, int32_t periodUs) {
 if (periodUs <= 0) return diffUs;
 int64_t r = int64_t(diffUs) % int64_t(periodUs);
 int32_t half = periodUs / 2;
 if (r > half) r -= periodUs;
 if (r < -half) r += periodUs;
 return int32_t(r);
}

constexpr uint16_t computeTargetVts(
 uint16_t vtsNominal,
 uint16_t vtsMin,
 int32_t errUs,
 int32_t periodUs,
 SyncMode mode) {
 if (mode == SyncMode::NONE || mode == SyncMode::MASTER || periodUs <= 0 || vtsNominal == 0) {
  return vtsNominal;
 }
 int32_t absErr = errUs < 0 ? -errUs : errUs;
 int32_t deadband = (mode == SyncMode::WIRE) ? 150 : 600;
 if (absErr <= deadband) {
  return vtsNominal;
 }

 int32_t linesForPeriod = (vtsNominal >= 100) ? int32_t(vtsNominal) : 360;
 int32_t usPerLine = periodUs / linesForPeriod;
 if (usPerLine < 1) usPerLine = 1;

 if (absErr <= 2500) {
  int32_t delta = -errUs / (usPerLine * 2);
  if (delta == 0) delta = (errUs < 0) ? 1 : -1;
  if (delta > 12) delta = 12;
  if (delta < -12) delta = -12;
  int32_t next = int32_t(vtsNominal) + delta;
  if (next < int32_t(vtsMin)) next = int32_t(vtsMin);
  if (next > 65535) next = 65535;
  return uint16_t(next);
 }

 int32_t delayNeed = (errUs < 0) ? -errUs : (periodUs - errUs);
 int32_t addLines = delayNeed / usPerLine;
 int32_t maxAdd = linesForPeriod / 4;
 if (maxAdd < 1) maxAdd = 1;
 if (addLines < 1) addLines = 1;
 if (addLines > maxAdd) addLines = maxAdd;
 int32_t next = int32_t(vtsNominal) + addLines;
 if (next > 65535) next = 65535;
 return uint16_t(next);
}

} // namespace bridge
