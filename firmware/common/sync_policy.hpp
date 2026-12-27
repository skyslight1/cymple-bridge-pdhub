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

constexpr uint16_t computeTargetVtsPi(
 uint16_t vtsNominal,
 uint16_t vtsMin,
 int32_t errUs,
 int32_t periodUs,
 SyncMode mode,
 int32_t& iTermQ8) {
 if (mode == SyncMode::NONE || mode == SyncMode::MASTER || periodUs <= 0 || vtsNominal == 0) {
  iTermQ8 = 0;
  return vtsNominal;
 }
 // OV2640 QVGA empirically measured ~48.4 us/line (90 lines = +4.36 ms at 21.5 ms period).
 int32_t linesForPeriod = (vtsNominal >= 100) ? int32_t(vtsNominal) : 445;
 int32_t usPerLine = periodUs / linesForPeriod;
 if (usPerLine < 1) usPerLine = 1;

 int32_t absErr = errUs < 0 ? -errUs : errUs;
 int32_t deadband = (mode == SyncMode::WIRE) ? 150 : 600;
 int32_t maxTrimQ8 = ((mode == SyncMode::WIRE) ? 16 : 20) * 256;

 // Slow integral trim learns crystal frequency mismatch between the two cameras.
 if (absErr > deadband && absErr <= 6000) {
  int32_t stepQ8 = -errUs / (usPerLine * 2); // ~1/512 line per usPerLine error
  if (stepQ8 > 96) stepQ8 = 96;
  if (stepQ8 < -96) stepQ8 = -96;
  iTermQ8 += stepQ8;
  if (iTermQ8 > maxTrimQ8) iTermQ8 = maxTrimQ8;
  if (iTermQ8 < -maxTrimQ8) iTermQ8 = -maxTrimQ8;
 }

 int32_t baseTrim = iTermQ8 / 256;
 int32_t pTerm = 0;
 if (absErr > deadband) {
  // Critically damped proportional gain for double-buffered OV2640 ADDVSL latency.
  // For large errors, take the shortest path and bound slew so FPS never tanks to 38.
  int32_t maxStep = (mode == SyncMode::WIRE) ? 40 : 24;
  if (mode == SyncMode::ESPNOW && errUs > 6500) {
   // Near half a frame late: gently delay forward around the wrap at bounded rate.
   pTerm = maxStep;
  } else {
   pTerm = -errUs / (usPerLine * 3);
   if (pTerm == 0) pTerm = (errUs < 0) ? 1 : -1;
   if (pTerm > maxStep) pTerm = maxStep;
   if (pTerm < -maxStep) pTerm = -maxStep;
  }
 }

 int32_t next = int32_t(vtsNominal) + baseTrim + pTerm;
 int32_t maxVts = int32_t(vtsNominal) + ((mode == SyncMode::WIRE) ? 80 : 32);
 if (next < int32_t(vtsMin)) next = int32_t(vtsMin);
 if (next > maxVts) next = maxVts;
 if (next > 65535) next = 65535;
 return uint16_t(next);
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

 int32_t linesForPeriod = (vtsNominal >= 100) ? int32_t(vtsNominal) : 445;
 int32_t usPerLine = periodUs / linesForPeriod;
 if (usPerLine < 1) usPerLine = 1;

 if (mode == SyncMode::ESPNOW) {
  int32_t dummyI = 0;
  return computeTargetVtsPi(vtsNominal, vtsMin, errUs, periodUs, mode, dummyI);
 }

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
