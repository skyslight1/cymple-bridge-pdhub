// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;

import java.io.IOException;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicIntegerArray;
import java.util.function.Consumer;

/**
 * SlimeVR Server UDP (port 6969, Big-Endian) relay for up to 16 SmolSlime trackers.
 * Each tracker ID gets its own DatagramSocket so SlimeVR Server registers distinct devices.
 */
public final class SlimeUdpRelay implements AutoCloseable {
 public static final int SLIME_PORT = 6969;
 public static final int MAX_TRACKERS = 16;
 public static final int MAX_SENSORS = 2;

 public static final int PKT_HANDSHAKE    = 3;
 public static final int PKT_ACCEL        = 4;
 public static final int PKT_PING_PONG    = 10;
 public static final int PKT_BATTERY      = 12;
 public static final int PKT_SENSOR_INFO  = 15;
 public static final int PKT_ROTATION     = 17;

 private static final byte[] FW_NAME = "SmolSlime-PDHub-v0.4".getBytes(StandardCharsets.UTF_8);

 private final Consumer<String> log;
 private volatile boolean stopped;
 private volatile InetAddress serverAddr;
 private volatile InetAddress broadcastAddr;
 private final DatagramSocket[] sockets = new DatagramSocket[MAX_TRACKERS];
 private final long[] pktSeq = new long[MAX_TRACKERS];
 private final long[] lastHandshakeMs = new long[MAX_TRACKERS];
 private final long[] lastBattMs = new long[MAX_TRACKERS];
 private final AtomicIntegerArray handshaken = new AtomicIntegerArray(MAX_TRACKERS);
 private final int[][] lastImu = new int[MAX_TRACKERS][MAX_SENSORS];
 private final boolean[][] sensorInfoSent = new boolean[MAX_TRACKERS][MAX_SENSORS];

 public volatile long sentSamples;
 public volatile long sendErrors;

 public SlimeUdpRelay(String manualHost, Consumer<String> log) {
  this.log = log == null ? s -> {} : log;
  try {
   this.broadcastAddr = InetAddress.getByName("255.255.255.255");
  } catch (Exception ignored) {}
  String h = manualHost == null ? "" : manualHost.trim();
  if (!h.isEmpty()) {
   setServerHost(h);
  }
 }

 public void setServerHost(String host) {
  if (host == null || host.isEmpty() || "waiting_23302".equals(host)) return;
  try {
   InetAddress a = InetAddress.getByName(host);
   InetAddress prev = serverAddr;
   serverAddr = a;
   if (prev == null || !prev.equals(a)) {
    log.accept("SLIME_TARGET " + a.getHostAddress() + ":" + SLIME_PORT);
    for (int i = 0; i < MAX_TRACKERS; i++) {
     handshaken.set(i, 0);
     for (int s = 0; s < MAX_SENSORS; s++) sensorInfoSent[i][s] = false;
    }
   }
  } catch (Exception ignored) {}
 }

 public synchronized int activeTrackerCount() {
  int n = 0;
  for (int i = 0; i < MAX_TRACKERS; i++) {
   if (sockets[i] != null) n++;
  }
  return n;
 }

 public static byte[] encodeHandshake(int trackerId, int imuType) {
  ByteBuffer bb = ByteBuffer.allocate(4 + 8 + 4 * 7 + 1 + FW_NAME.length + 6);
  bb.order(ByteOrder.BIG_ENDIAN);
  bb.putInt(PKT_HANDSHAKE);
  bb.putLong(0L);
  bb.putInt(0); // board UNKNOWN
  bb.putInt(imuType);
  bb.putInt(0); // mcu UNKNOWN
  bb.putInt(0); bb.putInt(0); bb.putInt(0); // imuInfo[3]
  bb.putInt(19); // firmware build
  bb.put((byte)FW_NAME.length);
  bb.put(FW_NAME);
  bb.put((byte)0x02);
  bb.put((byte)'S');
  bb.put((byte)'L');
  bb.put((byte)'M');
  bb.put((byte)0x00);
  bb.put((byte)(trackerId & 0xff));
  return bb.array();
 }

 public static byte[] encodeSensorInfo(long seq, int sensorId, int imuType) {
  ByteBuffer bb = ByteBuffer.allocate(4 + 8 + 3);
  bb.order(ByteOrder.BIG_ENDIAN);
  bb.putInt(PKT_SENSOR_INFO);
  bb.putLong(seq);
  bb.put((byte)(sensorId & 0xff));
  bb.put((byte)1); // SENSOR_OK
  bb.put((byte)(imuType & 0xff));
  return bb.array();
 }

 public static byte[] encodeRotation(long seq, int sensorId, float qx, float qy, float qz, float qw, int accuracy) {
  ByteBuffer bb = ByteBuffer.allocate(4 + 8 + 2 + 16 + 1);
  bb.order(ByteOrder.BIG_ENDIAN);
  bb.putInt(PKT_ROTATION);
  bb.putLong(seq);
  bb.put((byte)(sensorId & 0xff));
  bb.put((byte)1); // DATA_TYPE_NORMAL
  bb.putFloat(qx);
  bb.putFloat(qy);
  bb.putFloat(qz);
  bb.putFloat(qw);
  bb.put((byte)(accuracy & 0xff));
  return bb.array();
 }

 public static byte[] encodeAccel(long seq, int sensorId, float ax, float ay, float az) {
  ByteBuffer bb = ByteBuffer.allocate(4 + 8 + 12 + 1);
  bb.order(ByteOrder.BIG_ENDIAN);
  bb.putInt(PKT_ACCEL);
  bb.putLong(seq);
  bb.putFloat(ax);
  bb.putFloat(ay);
  bb.putFloat(az);
  bb.put((byte)(sensorId & 0xff));
  return bb.array();
 }

 public static byte[] encodeBattery(long seq, float voltageV, float pct0to1) {
  ByteBuffer bb = ByteBuffer.allocate(4 + 8 + 8);
  bb.order(ByteOrder.BIG_ENDIAN);
  bb.putInt(PKT_BATTERY);
  bb.putLong(seq);
  bb.putFloat(voltageV);
  bb.putFloat(pct0to1);
  return bb.array();
 }

 private synchronized DatagramSocket ensureSocket(final int id) throws IOException {
  if (stopped) throw new IOException("CLOSED");
  if (sockets[id] != null) return sockets[id];
  final DatagramSocket ds = new DatagramSocket();
  ds.setBroadcast(true);
  ds.setSoTimeout(200);
  sockets[id] = ds;
  Thread rx = new Thread(() -> rxLoop(id, ds), "slime-rx-" + id);
  rx.setDaemon(true);
  rx.start();
  return ds;
 }

 private void rxLoop(int id, DatagramSocket ds) {
  byte[] buf = new byte[128];
  DatagramPacket dp = new DatagramPacket(buf, buf.length);
  while (!stopped && !ds.isClosed()) {
   try {
    dp.setLength(buf.length);
    ds.receive(dp);
    int len = dp.getLength();
    if (len >= 13 && buf[0] == PKT_HANDSHAKE && buf[1] == 'H' && buf[2] == 'e' && buf[3] == 'y') {
     handshaken.set(id, 1);
     if (serverAddr == null) {
      InetAddress found = dp.getAddress();
      serverAddr = found;
      log.accept("SLIME_DISCOVERED " + found.getHostAddress() + ":" + SLIME_PORT);
     }
    } else if (len >= 8) {
     // SlimeVR PACKET_PING_PONG (ID 10) is 8 bytes: int32 packetType=10 + int32 pingId (fixes audit B6)
     int ptype = ((buf[0] & 0xff) << 24) | ((buf[1] & 0xff) << 16) | ((buf[2] & 0xff) << 8) | (buf[3] & 0xff);
     if (ptype == PKT_PING_PONG) {
      DatagramPacket echo = new DatagramPacket(buf, len, dp.getAddress(), dp.getPort());
      ds.send(echo);
     }
    }
   } catch (SocketTimeoutException ignored) {
   } catch (IOException ignored) {
    if (stopped || ds.isClosed()) break;
   }
  }
 }

 public void sendSample(EspNowUsbFramer.TrackerSample s) {
  if (stopped || s == null) return;
  int id = s.trackerId;
  int sid = s.sensorId;
  if (id < 0 || id >= MAX_TRACKERS || sid < 0 || sid >= MAX_SENSORS) return;

  try {
   DatagramSocket ds = ensureSocket(id);
   long nowMs = System.nanoTime() / 1_000_000L;
   InetAddress dst = serverAddr;
   if (dst == null) {
    // Auto-discover SlimeVR Server via broadcast handshake when Cymple PC isn't running (fixes audit W9)
    if (broadcastAddr != null && (nowMs - lastHandshakeMs[id]) >= 3000L) {
     lastHandshakeMs[id] = nowMs;
     byte[] hs = encodeHandshake(id, s.imuType);
     ds.send(new DatagramPacket(hs, hs.length, broadcastAddr, SLIME_PORT));
    }
    return;
   }

   if (handshaken.get(id) == 0 || (nowMs - lastHandshakeMs[id]) >= 3000L) {
    lastHandshakeMs[id] = nowMs;
    byte[] hs = encodeHandshake(id, s.imuType);
    ds.send(new DatagramPacket(hs, hs.length, dst, SLIME_PORT));
    for (int k = 0; k < MAX_SENSORS; k++) sensorInfoSent[id][k] = false;
   }
   if (!sensorInfoSent[id][sid] || lastImu[id][sid] != s.imuType) {
    sensorInfoSent[id][sid] = true;
    lastImu[id][sid] = s.imuType;
    byte[] si = encodeSensorInfo(++pktSeq[id], sid, s.imuType);
    ds.send(new DatagramPacket(si, si.length, dst, SLIME_PORT));
   }

   if ((s.flags & 0x01) != 0) {
    byte[] rot = encodeRotation(++pktSeq[id], sid, s.qx, s.qy, s.qz, s.qw, s.accuracy);
    ds.send(new DatagramPacket(rot, rot.length, dst, SLIME_PORT));
    sentSamples++;
   }
   if ((s.flags & 0x02) != 0) {
    byte[] acc = encodeAccel(++pktSeq[id], sid, s.ax, s.ay, s.az);
    ds.send(new DatagramPacket(acc, acc.length, dst, SLIME_PORT));
   }
   if ((s.flags & 0x04) != 0 && (nowMs - lastBattMs[id]) >= 5000L) {
    lastBattMs[id] = nowMs;
    float v = s.battMv / 1000.0f;
    float pct = Math.max(0.0f, Math.min(1.0f, s.battPct / 100.0f));
    byte[] bat = encodeBattery(++pktSeq[id], v, pct);
    ds.send(new DatagramPacket(bat, bat.length, dst, SLIME_PORT));
   }
  } catch (IOException e) {
   sendErrors++;
  }
 }

 @Override
 public synchronized void close() {
  stopped = true;
  for (int i = 0; i < MAX_TRACKERS; i++) {
   DatagramSocket ds = sockets[i];
   sockets[i] = null;
   if (ds != null) ds.close();
  }
 }
}
