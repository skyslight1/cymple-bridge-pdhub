// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;

import java.io.IOException;
import java.net.*;
import java.util.function.Consumer;

/** Native Cymple UDP V2 relay: listens for PC heartbeat on 23302 and pushes packets to 23303. */
public final class CympleUdpRelay implements AutoCloseable {
 public static final int HEARTBEAT_PORT = 23302;
 public static final int IMAGE_PORT = 23303;
 public static final long HEARTBEAT_TIMEOUT_MS = 5000L;

 private final String manualHost;
 private final boolean forceManual;
 private final Consumer<String> log;

 private volatile boolean stopped;
 private volatile DatagramSocket socket;
 private volatile InetAddress manualAddr;
 private volatile InetAddress peerAddr;
 private volatile long lastHeartbeatMs;
 private final DatagramPacket txPacket = new DatagramPacket(new byte[1], 1);

 public volatile long sentLeft;
 public volatile long sentRight;
 public volatile long sendErrors;

 public CympleUdpRelay(String manualHost, boolean forceManual, Consumer<String> log) {
  this.manualHost = manualHost == null ? "" : manualHost.trim();
  this.forceManual = forceManual;
  this.log = log == null ? s -> {} : log;
 }

 public static boolean isCympleHeartbeat(byte[] b, int len) {
  if (b == null || len != 4) return false;
  return (b[0] == 0 || b[0] == 4) && b[1] == 0 && (b[2] == 0 || b[2] == 4) && b[3] == 0;
 }

 public void start() throws IOException {
  if (forceManual) {
   if (manualHost.isEmpty()) throw new IOException("MANUAL_PC_HOST_EMPTY");
   InetAddress resolved = null;
   for (InetAddress a : InetAddress.getAllByName(manualHost)) {
    if (a instanceof Inet4Address) {
     resolved = a;
     break;
    }
   }
   if (resolved == null) resolved = InetAddress.getByName(manualHost);
   manualAddr = resolved;
   socket = new DatagramSocket();
   log.accept("CYMPLE_UDP_RELAY ready direct=" + resolved.getHostAddress() + ":23303");
   return;
  }

  DatagramSocket ds = new DatagramSocket(null);
  try {
   ds.setReuseAddress(true);
   ds.bind(new InetSocketAddress(HEARTBEAT_PORT));
  } catch (IOException e) {
   ds.close();
   throw e;
  }
  ds.setSoTimeout(100);
  socket = ds;

  Thread t = new Thread(this::listenLoop, "cymple-hb");
  t.setDaemon(true);
  t.start();
  log.accept("CYMPLE_UDP_RELAY ready hb_port=23302 img_port=23303");
 }

 private void listenLoop() {
  byte[] buf = new byte[64];
  DatagramPacket dp = new DatagramPacket(buf, buf.length);
  while (!stopped) {
   DatagramSocket ds = socket;
   if (ds == null) break;
   try {
    dp.setLength(buf.length);
    ds.receive(dp);
    if (isCympleHeartbeat(buf, dp.getLength())) {
     InetAddress src = dp.getAddress();
     if (src != null) {
      boolean changed = peerAddr == null || !peerAddr.equals(src);
      lastHeartbeatMs = System.nanoTime() / 1000000L;
      peerAddr = src;
      if (changed) log.accept("CYMPLE_HEARTBEAT_PEER " + src.getHostAddress());
     }
    }
   } catch (SocketTimeoutException ignored) {
   } catch (IOException e) {
    if (!stopped) log.accept("CYMPLE_HB_ERR " + e.getMessage());
   }
  }
 }

 public boolean heartbeatReady() {
  if (forceManual) return manualAddr != null;
  InetAddress p = peerAddr;
  if (p == null) return false;
  long now = System.nanoTime() / 1000000L;
  return (now - lastHeartbeatMs) < HEARTBEAT_TIMEOUT_MS;
 }

 public String targetHost() {
  InetAddress a = forceManual ? manualAddr : (heartbeatReady() ? peerAddr : null);
  return a == null ? "waiting_23302" : a.getHostAddress();
 }

 public void sendPacket(int eye, byte[] payload, int len) {
  DatagramSocket ds = socket;
  if (stopped || ds == null || payload == null || len <= 0) return;
  InetAddress dst = forceManual ? manualAddr : (heartbeatReady() ? peerAddr : null);
  if (dst == null) return;
  try {
   txPacket.setData(payload, 0, len);
   txPacket.setAddress(dst);
   txPacket.setPort(IMAGE_PORT);
   ds.send(txPacket);
   if (eye == 0) sentLeft++;
   else sentRight++;
  } catch (IOException e) {
   sendErrors++;
  }
 }

 @Override
 public void close() {
  stopped = true;
  DatagramSocket ds = socket;
  socket = null;
  if (ds != null) ds.close();
 }
}
