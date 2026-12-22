// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;

import java.util.Arrays;

/** Streaming parser for ESP32-S3 TinyUSB binary frames ("CYU2" video and "CYS2" stats). */
public final class EspNowUsbFramer {
 public static final int VIDEO_HEADER_BYTES = 8;
 public static final int VIDEO_TRAILER_BYTES = 2;
 public static final int STATS_BYTES = 24;
 public static final int MIN_VIDEO_PAYLOAD = 12;
 public static final int MAX_VIDEO_PAYLOAD = 1400;

 public static final class DongleStats {
  public final long leftPkts, rightPkts, ringDrops, usbDrops;
  public final int channel, lastRssi, flags;
  public DongleStats(long lp, long rp, long rd, long ud, int ch, int rssi, int fl) {
   leftPkts = lp;
   rightPkts = rp;
   ringDrops = rd;
   usbDrops = ud;
   channel = ch;
   lastRssi = rssi;
   flags = fl;
  }
 }

 public interface Listener {
  void onVideoPacket(int eye, byte[] cympleV2, int len);
  void onStats(DongleStats stats);
 }

 private final Listener listener;
 private final byte[] buf = new byte[8192];
 private final byte[] pktOut = new byte[MAX_VIDEO_PAYLOAD];
 private int filled = 0;
 public long resyncDrops = 0;

 public EspNowUsbFramer(Listener l) {
  if (l == null) throw new IllegalArgumentException("NULL_LISTENER");
  listener = l;
 }

 public static int headerCheck(int payloadLen, int eye) {
  return ((payloadLen & 0xff) ^ ((payloadLen >>> 8) & 0xff) ^ (eye & 0xff) ^ 0xa5) & 0xff;
 }

 public static int fletcher16(byte[] b, int off, int len) {
  int s1 = 0x55;
  int s2 = 0xaa;
  for (int i = 0; i < len; i++) {
   s1 = (s1 + (b[off + i] & 0xff)) % 255;
   s2 = (s2 + s1) % 255;
  }
  return ((s2 & 0xff) << 8) | (s1 & 0xff);
 }

 public static int statsCheck(byte[] b, int off) {
  int x = 0x5a;
  for (int i = 4; i < 23; i++) {
   x ^= (b[off + i] & 0xff);
  }
  return x & 0xff;
 }

 public static byte[] encodeVideoFrame(byte[] cympleV2) {
  if (cympleV2 == null || cympleV2.length < MIN_VIDEO_PAYLOAD || cympleV2.length > MAX_VIDEO_PAYLOAD) {
   throw new IllegalArgumentException("VIDEO_LEN");
  }
  int eye = cympleV2[10] & 0xff;
  byte[] out = new byte[VIDEO_HEADER_BYTES + cympleV2.length + VIDEO_TRAILER_BYTES];
  out[0] = 'C'; out[1] = 'Y'; out[2] = 'U'; out[3] = '2';
  out[4] = (byte)(cympleV2.length & 0xff);
  out[5] = (byte)((cympleV2.length >>> 8) & 0xff);
  out[6] = (byte)eye;
  out[7] = (byte)headerCheck(cympleV2.length, eye);
  System.arraycopy(cympleV2, 0, out, VIDEO_HEADER_BYTES, cympleV2.length);
  int sum = fletcher16(cympleV2, 0, cympleV2.length);
  out[VIDEO_HEADER_BYTES + cympleV2.length] = (byte)(sum & 0xff);
  out[VIDEO_HEADER_BYTES + cympleV2.length + 1] = (byte)((sum >>> 8) & 0xff);
  return out;
 }

 public static byte[] encodeStatsFrame(long leftPkts, long rightPkts, long ringDrops, long usbDrops, int channel, int lastRssi, int flags) {
  byte[] out = new byte[STATS_BYTES];
  out[0] = 'C'; out[1] = 'Y'; out[2] = 'S'; out[3] = '2';
  putU32(out, 4, leftPkts);
  putU32(out, 8, rightPkts);
  putU32(out, 12, ringDrops);
  putU32(out, 16, usbDrops);
  out[20] = (byte)(channel & 0xff);
  out[21] = (byte)lastRssi;
  out[22] = (byte)(flags & 0xff);
  out[23] = (byte)statsCheck(out, 0);
  return out;
 }

 private static void putU32(byte[] b, int off, long v) {
  b[off] = (byte)(v & 0xff);
  b[off + 1] = (byte)((v >>> 8) & 0xff);
  b[off + 2] = (byte)((v >>> 16) & 0xff);
  b[off + 3] = (byte)((v >>> 24) & 0xff);
 }

 private static long u32(byte[] b, int off) {
  return (b[off] & 0xffL)
       | ((b[off + 1] & 0xffL) << 8)
       | ((b[off + 2] & 0xffL) << 16)
       | ((b[off + 3] & 0xffL) << 24);
 }

 private static int u16(byte[] b, int off) {
  return (b[off] & 0xff) | ((b[off + 1] & 0xff) << 8);
 }

 private void consume(int n) {
  if (n <= 0) return;
  if (n >= filled) {
   filled = 0;
  } else {
   System.arraycopy(buf, n, buf, 0, filled - n);
   filled -= n;
  }
 }

 public void feed(byte[] src, int off, int len) {
  while (len > 0) {
   int chunk = Math.min(len, buf.length - filled);
   System.arraycopy(src, off, buf, filled, chunk);
   filled += chunk;
   off += chunk;
   len -= chunk;
   drain();
  }
 }

 private void drain() {
  for (;;) {
   int sync = -1;
   for (int i = 0; i <= filled - 4; i++) {
    if (buf[i] == 'C' && buf[i + 1] == 'Y' && buf[i + 3] == '2' && (buf[i + 2] == 'U' || buf[i + 2] == 'S')) {
     sync = i;
     break;
    }
   }
   if (sync < 0) {
    if (filled > 3) {
     resyncDrops += (filled - 3);
     System.arraycopy(buf, filled - 3, buf, 0, 3);
     filled = 3;
    }
    return;
   }
   if (sync > 0) {
    resyncDrops += sync;
    consume(sync);
   }
   if (filled < 8) return;

   if (buf[2] == 'U') {
    int plen = u16(buf, 4);
    int eye = buf[6] & 0xff;
    int chk = buf[7] & 0xff;
    if (plen < MIN_VIDEO_PAYLOAD || plen > MAX_VIDEO_PAYLOAD || eye > 1 || chk != headerCheck(plen, eye)) {
     resyncDrops++;
     consume(1);
     continue;
    }
    int total = VIDEO_HEADER_BYTES + plen + VIDEO_TRAILER_BYTES;
    if (filled < total) return;

    int type = u16(buf, VIDEO_HEADER_BYTES);
    int tlvLen = u16(buf, VIDEO_HEADER_BYTES + 2);
    int dataLen = u16(buf, VIDEO_HEADER_BYTES + 8);
    int innerEye = buf[VIDEO_HEADER_BYTES + 10] & 0xff;
    int gotFletcher = u16(buf, VIDEO_HEADER_BYTES + plen);
    if (type != 5 || innerEye != eye || dataLen != plen - 12 || tlvLen != 8 + dataLen ||
        gotFletcher != fletcher16(buf, VIDEO_HEADER_BYTES, plen)) {
     resyncDrops++;
     consume(1);
     continue;
    }
    System.arraycopy(buf, VIDEO_HEADER_BYTES, pktOut, 0, plen);
    consume(total);
    listener.onVideoPacket(eye, pktOut, plen);
   } else {
    if (filled < STATS_BYTES) return;
    if ((buf[23] & 0xff) != statsCheck(buf, 0)) {
     resyncDrops++;
     consume(1);
     continue;
    }
    DongleStats st = new DongleStats(
     u32(buf, 4), u32(buf, 8), u32(buf, 12), u32(buf, 16),
     buf[20] & 0xff, buf[21], buf[22] & 0xff
    );
    consume(STATS_BYTES);
    listener.onStats(st);
   }
  }
 }
}
