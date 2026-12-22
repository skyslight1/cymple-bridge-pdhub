// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <Arduino.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

namespace bridge {

struct TelemetrySnapshot {
 uint8_t eye = 0;
 bool spiMode = true;
 uint16_t cameraStatus = 0;
 uint16_t dmaStatus = 0;
 uint32_t drops = 0;
 uint32_t spiFrame = 0;
 uint32_t wifiFrames = 0;
 uint32_t wifiSendErrors = 0;
};

class DebugLog {
 static constexpr size_t CAP = 4096;
 portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
 char ring[CAP] = {};
 size_t head = 0;
 size_t len = 0;

 void pushBytes(const char* data, size_t n) {
  if (!data || n == 0) return;
  if (n >= CAP) {
   data += (n - CAP);
   n = CAP;
  }
  portENTER_CRITICAL(&mux);
  for (size_t i = 0; i < n; ++i) {
   ring[(head + len) % CAP] = data[i];
   if (len < CAP) {
    ++len;
   } else {
    head = (head + 1) % CAP;
   }
  }
  portEXIT_CRITICAL(&mux);
 }

public:
 void println(const char* text) {
  if (!text) return;
  size_t textLen = strlen(text);
  if (Serial.availableForWrite() >= int(textLen + 2)) {
   Serial.println(text);
  }
  char entry[256];
  int prefixLen = snprintf(entry, sizeof(entry), "[%lums] ", (unsigned long)millis());
  if (prefixLen < 0) prefixLen = 0;
  size_t pos = size_t(prefixLen) < sizeof(entry) ? size_t(prefixLen) : sizeof(entry) - 1;
  size_t avail = sizeof(entry) - 1 - pos;
  size_t copyLen = textLen < avail ? textLen : avail;
  if (copyLen > 0) memcpy(entry + pos, text, copyLen);
  pos += copyLen;
  if (pos < sizeof(entry) - 1) entry[pos++] = '\n';
  pushBytes(entry, pos);
 }

 void printf(const char* fmt, ...) {
  char line[224];
  va_list args;
  va_start(args, fmt);
  int n = vsnprintf(line, sizeof(line), fmt, args);
  va_end(args);
  if (n < 0) return;
  while (n > 0 && (line[n - 1] == '\n' || line[n - 1] == '\r')) {
   line[--n] = '\0';
  }
  println(line);
 }

 size_t copyOut(char* out, size_t outCap) {
  if (!out || outCap == 0) return 0;
  portENTER_CRITICAL(&mux);
  size_t n = len < outCap ? len : outCap;
  size_t skip = len - n;
  size_t start = (head + skip) % CAP;
  size_t first = CAP - start;
  if (first >= n) {
   memcpy(out, ring + start, n);
  } else {
   memcpy(out, ring + start, first);
   memcpy(out + first, ring, n - first);
  }
  portEXIT_CRITICAL(&mux);
  return n;
 }

 static constexpr size_t capacity() { return CAP; }
};

inline DebugLog& debugLog() {
 static DebugLog instance;
 return instance;
}

} // namespace bridge
