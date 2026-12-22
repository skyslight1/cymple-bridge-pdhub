// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge;

import android.hardware.usb.*;
import java.io.Closeable;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;

/** Android USB Host CDC-ACM transport for the ESP32-S3 Super Mini ESP-NOW dongle. */
public final class EspNowUsbTransport implements Closeable {
 public static final int ESPRESSIF_VID = 0x303A;
 private static final byte[] HOST_PING = new byte[]{'C', 'Y', 'H', '2'};

 private final UsbDeviceConnection connection;
 private final UsbInterface commIface;
 private final UsbInterface dataIface;
 private final UsbEndpoint inEp;
 private final UsbEndpoint outEp;
 private final AtomicBoolean closed = new AtomicBoolean(false);
 private final Object ioLock = new Object();

 private UsbRequest rxReq;
 private ByteBuffer rxBuf;
 private ByteBuffer rxPending;

 private static final class Endpoints {
  UsbInterface comm, data;
  UsbEndpoint in, out;
 }

 private static Endpoints inspect(UsbDevice d) {
  if (d == null || d.getVendorId() != ESPRESSIF_VID) return null;
  Endpoints ep = new Endpoints();
  for (int i = 0; i < d.getInterfaceCount(); i++) {
   UsbInterface f = d.getInterface(i);
   if (f.getInterfaceClass() == UsbConstants.USB_CLASS_COMM && ep.comm == null) {
    ep.comm = f;
   }
   UsbEndpoint candIn = null, candOut = null;
   for (int j = 0; j < f.getEndpointCount(); j++) {
    UsbEndpoint e = f.getEndpoint(j);
    if (e.getType() != UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
    if (e.getDirection() == UsbConstants.USB_DIR_IN && candIn == null) candIn = e;
    if (e.getDirection() == UsbConstants.USB_DIR_OUT && candOut == null) candOut = e;
   }
   if (candIn != null && candOut != null) {
    boolean isCdcData = f.getInterfaceClass() == UsbConstants.USB_CLASS_CDC_DATA;
    if (isCdcData || ep.data == null) {
     ep.data = f;
     ep.in = candIn;
     ep.out = candOut;
     if (isCdcData) break;
    }
   }
  }
  return (ep.data != null && ep.in != null && ep.out != null) ? ep : null;
 }

 public static boolean isS3Candidate(UsbDevice d) {
  return inspect(d) != null;
 }

 public EspNowUsbTransport(UsbManager m, UsbDevice d) throws IOException {
  Endpoints ep = inspect(d);
  if (ep == null) throw new IOException("UNSUPPORTED_ESP32_S3_CDC_DEVICE");
  commIface = ep.comm;
  dataIface = ep.data;
  inEp = ep.in;
  outEp = ep.out;

  UsbDeviceConnection c = m.openDevice(d);
  if (c == null) throw new IOException("OPEN_NULL_OR_PERMISSION_REVOKED");
  connection = c;

  if (commIface != null && commIface != dataIface) {
   if (!connection.claimInterface(commIface, true)) {
    connection.close();
    throw new IOException("CLAIM_CDC_COMM_FAILED");
   }
  }
  if (!connection.claimInterface(dataIface, true)) {
   connection.close();
   throw new IOException("CLAIM_CDC_DATA_FAILED");
  }

  int ctrlIdx = commIface != null ? commIface.getId() : dataIface.getId();
  byte[] lineCoding = new byte[]{
   (byte)(115200 & 0xff), (byte)((115200 >>> 8) & 0xff),
   (byte)((115200 >>> 16) & 0xff), (byte)((115200 >>> 24) & 0xff),
   0, 0, 8
  };
  connection.controlTransfer(0x21, 0x20, 0, ctrlIdx, lineCoding, lineCoding.length, 200);
  if (connection.controlTransfer(0x21, 0x22, 0x0003, ctrlIdx, null, 0, 200) < 0) {
   connection.close();
   throw new IOException("CDC_SET_DTR_FAILED");
  }
 }

 public int read(byte[] dst, int timeoutMs) throws IOException {
  if (closed.get()) throw new IOException("DETACHED");
  if (rxPending == null) {
   if (rxReq == null) {
    rxReq = new UsbRequest();
    if (!rxReq.initialize(connection, inEp)) throw new IOException("USB_REQUEST_INIT");
   }
   if (rxBuf == null || rxBuf.capacity() < dst.length) {
    rxBuf = ByteBuffer.allocateDirect(dst.length);
   }
   rxBuf.clear();
   rxBuf.limit(dst.length);
   if (!rxReq.queue(rxBuf)) throw new IOException("USB_REQUEST_QUEUE");
   rxPending = rxBuf;
  }
  try {
   UsbRequest finished = connection.requestWait(timeoutMs);
   if (finished == null) {
    rxPending = null;
    throw new IOException(closed.get() ? "DETACHED" : "USB_REQUEST_ERROR");
   }
   if (finished != rxReq) {
    rxPending = null;
    throw new IOException("USB_REQUEST_MISMATCH");
   }
   int n = rxPending.position();
   if (n > dst.length) {
    rxPending = null;
    throw new IOException("USB_REQUEST_OVERFLOW");
   }
   rxPending.flip();
   rxPending.get(dst, 0, n);
   rxPending = null;
   return n;
  } catch (TimeoutException timeout) {
   if (closed.get()) throw new IOException("DETACHED", timeout);
   return 0;
  }
 }

 public boolean sendHostPing() {
  return sendCommand(HOST_PING);
 }

 public boolean sendCommand(byte[] cmd4) {
  if (cmd4 == null || cmd4.length == 0) return false;
  synchronized (ioLock) {
   if (closed.get()) return false;
   return connection.bulkTransfer(outEp, cmd4, cmd4.length, 40) == cmd4.length;
  }
 }

 @Override
 public void close() {
  synchronized (ioLock) {
   if (closed.compareAndSet(false, true)) {
    if (rxReq != null) {
     try { rxReq.cancel(); } catch (Exception ignored) {}
    }
    connection.close();
   }
  }
 }

 public void releaseReadResources() {
  synchronized (ioLock) {
   if (rxReq != null) {
    rxReq.close();
    rxReq = null;
   }
   rxPending = null;
   rxBuf = null;
  }
 }
}
