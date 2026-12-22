# SPDX-License-Identifier: GPL-3.0-or-later
"""Standalone PC bench-test relay: reads ESP32-S3 Super Mini TinyUSB CDC ('CYU2'/'CYS2') and pushes Cymple UDP V2."""
import argparse
import ctypes
from ctypes import wintypes
import socket
import struct
import sys
import time

HOST_PING = b"CYH2"
VIDEO_MAGIC = b"CYU2"
STATS_MAGIC = b"CYS2"


def fletcher16(data: bytes) -> int:
    s1 = 0x55
    s2 = 0xAA
    for b in data:
        s1 = (s1 + b) % 255
        s2 = (s2 + s1) % 255
    return (s2 << 8) | s1


class Win32Serial:
    def __init__(self, port: str, baud: int = 115200):
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class DCB(ctypes.Structure):
            _fields_ = [
                ("DCBlength", wintypes.DWORD),
                ("BaudRate", wintypes.DWORD),
                ("Flags", wintypes.DWORD),
                ("wReserved", wintypes.WORD),
                ("XonLim", wintypes.WORD),
                ("XoffLim", wintypes.WORD),
                ("ByteSize", wintypes.BYTE),
                ("Parity", wintypes.BYTE),
                ("StopBits", wintypes.BYTE),
                ("XonChar", ctypes.c_char),
                ("XoffChar", ctypes.c_char),
                ("ErrorChar", ctypes.c_char),
                ("EofChar", ctypes.c_char),
                ("EvtChar", ctypes.c_char),
                ("wReserved1", wintypes.WORD),
            ]

        class COMMTIMEOUTS(ctypes.Structure):
            _fields_ = [
                ("ReadIntervalTimeout", wintypes.DWORD),
                ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
                ("ReadTotalTimeoutConstant", wintypes.DWORD),
                ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
                ("WriteTotalTimeoutConstant", wintypes.DWORD),
            ]

        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.GetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
        k32.GetCommState.restype = wintypes.BOOL
        k32.SetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
        k32.SetCommState.restype = wintypes.BOOL
        k32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
        k32.SetCommTimeouts.restype = wintypes.BOOL
        k32.SetupComm.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD]
        k32.SetupComm.restype = wintypes.BOOL
        k32.EscapeCommFunction.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.EscapeCommFunction.restype = wintypes.BOOL
        k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k32.ReadFile.restype = wintypes.BOOL
        k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k32.WriteFile.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        self.k32 = k32
        dev = port if port.startswith("\\\\.\\") else f"\\\\.\\{port}"
        GENERIC_RW = 0xC0000000
        OPEN_EXISTING = 3
        INVALID_HANDLE = ctypes.c_void_p(-1).value
        h = k32.CreateFileW(dev, GENERIC_RW, 0, None, OPEN_EXISTING, 0, None)
        if not h or h == INVALID_HANDLE:
            raise OSError(ctypes.get_last_error(), f"Failed to open {port}")
        self.h = h

        try:
            dcb = DCB()
            dcb.DCBlength = ctypes.sizeof(DCB)
            if not k32.GetCommState(h, ctypes.byref(dcb)):
                raise OSError(ctypes.get_last_error(), "GetCommState failed")
            dcb.BaudRate = baud
            dcb.ByteSize = 8
            dcb.Parity = 0
            dcb.StopBits = 0
            dcb.Flags = 0x00000001  # fBinary, DTR/DSR handshake disabled
            if not k32.SetCommState(h, ctypes.byref(dcb)):
                raise OSError(ctypes.get_last_error(), "SetCommState failed")
            tmo = COMMTIMEOUTS(0xFFFFFFFF, 0xFFFFFFFF, 20, 0, 50)
            if not k32.SetCommTimeouts(h, ctypes.byref(tmo)):
                raise OSError(ctypes.get_last_error(), "SetCommTimeouts failed")
            if not k32.SetupComm(h, 32768, 4096):
                raise OSError(ctypes.get_last_error(), "SetupComm failed")
            if not k32.EscapeCommFunction(h, 5) or not k32.EscapeCommFunction(h, 3):  # SETDTR | SETRTS
                raise OSError(ctypes.get_last_error(), "EscapeCommFunction(SETDTR/SETRTS) failed")
        except Exception:
            k32.CloseHandle(h)
            self.h = None
            raise

    def read(self, n: int = 2048) -> bytes:
        buf = (ctypes.c_uint8 * n)()
        got = wintypes.DWORD(0)
        if not self.k32.ReadFile(self.h, buf, n, ctypes.byref(got), None):
            raise OSError(ctypes.get_last_error(), "ReadFile failed")
        return bytes(buf[: got.value])

    def write(self, data: bytes) -> int:
        wr = wintypes.DWORD(0)
        buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        if not self.k32.WriteFile(self.h, buf, len(data), ctypes.byref(wr), None):
            raise OSError(ctypes.get_last_error(), "WriteFile failed")
        return wr.value

    def close(self):
        if getattr(self, "h", None):
            try:
                self.k32.EscapeCommFunction(self.h, 6)  # CLRDTR
                self.k32.EscapeCommFunction(self.h, 4)  # CLRRTS
            finally:
                self.k32.CloseHandle(self.h)
                self.h = None


def open_serial(port: str):
    try:
        import serial  # type: ignore
        ser = serial.Serial(port, 115200, timeout=0.02, write_timeout=0.05, dsrdtr=False, rtscts=False)
        ser.dtr = True
        ser.rts = True
        return ser, True
    except ImportError:
        if sys.platform != "win32":
            raise SystemExit("Install pyserial on non-Windows platforms: pip install pyserial")
        return Win32Serial(port), False


def is_cymple_hb(b: bytes) -> bool:
    return len(b) == 4 and b[0] in (0, 4) and b[1] == 0 and b[2] in (0, 4) and b[3] == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="S3 COM port (e.g. COM18 or /dev/ttyACM0)")
    ap.add_argument("--pc-ip", default="127.0.0.1", help="Target PC IP for Cymple UDP 23303")
    ap.add_argument("--force-direct", action="store_true", help="Skip 23302 heartbeat and push directly to --pc-ip:23303")
    ap.add_argument("--rate", type=int, default=0, help="ESP-NOW PHY rate override (0=auto, 1..5=11G 6..36M, 6..11=MCS0..4)")
    args = ap.parse_args()
    if args.rate < 0 or args.rate > 11:
        raise SystemExit("--rate must be between 0 and 11")
    ping_bytes = HOST_PING if args.rate == 0 else f"CYR{args.rate:X}".encode("ascii")

    ser, is_pyserial = open_serial(args.port)
    hb_sock = None
    tx_sock = None

    buf = bytearray()
    peer = args.pc_ip if args.force_direct else None
    last_hb = 0.0
    last_ping = 0.0
    last_log = time.monotonic()
    pkts_l = 0
    pkts_r = 0
    tx_errors = 0
    stats_txt = "stats=none"

    print(f"Listening on {args.port}; force_direct={args.force_direct} target={args.pc_ip}:23303", flush=True)
    try:
        if not args.force_direct:
            hb_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            hb_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            hb_sock.bind(("0.0.0.0", 23302))
            hb_sock.setblocking(False)
        tx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while True:
            now = time.monotonic()
            if now - last_ping >= 0.5:
                try:
                    ser.write(ping_bytes)
                except Exception as e:
                    print(f"USB ping error: {e}", flush=True)
                last_ping = now

            if hb_sock is not None:
                while True:
                    try:
                        d, src = hb_sock.recvfrom(64)
                        if is_cymple_hb(d):
                            if peer != src[0]:
                                print(f"Cymple heartbeat from {src[0]}", flush=True)
                            peer = src[0]
                            last_hb = now
                    except BlockingIOError:
                        break
                if peer and (now - last_hb) >= 5.0:
                    peer = None

            if is_pyserial:
                avail = getattr(ser, "in_waiting", 0)
                chunk = ser.read(avail or 1)
            else:
                chunk = ser.read(2048)
            if chunk:
                buf.extend(chunk)

            while len(buf) >= 8:
                iu = buf.find(VIDEO_MAGIC)
                is_ = buf.find(STATS_MAGIC)
                candidates = [x for x in (iu, is_) if x >= 0]
                if not candidates:
                    if len(buf) > 3:
                        del buf[:-3]
                    break
                pos = min(candidates)
                if pos > 0:
                    del buf[:pos]
                if len(buf) < 8:
                    break
                if buf[:4] == VIDEO_MAGIC:
                    plen = buf[4] | (buf[5] << 8)
                    eye = buf[6]
                    chk = buf[7]
                    exp = ((plen & 0xFF) ^ (plen >> 8) ^ eye ^ 0xA5) & 0xFF
                    if plen < 12 or plen > 1400 or eye > 1 or chk != exp:
                        del buf[:1]
                        continue
                    total = 8 + plen + 2
                    if len(buf) < total:
                        break
                    cymple = bytes(buf[8 : 8 + plen])
                    got_fl = buf[8 + plen] | (buf[8 + plen + 1] << 8)
                    msg_type, tlv_len = struct.unpack_from("<HH", cymple, 0)
                    data_len = struct.unpack_from("<H", cymple, 8)[0]
                    inner_eye = cymple[10]
                    if (
                        msg_type != 5
                        or inner_eye != eye
                        or data_len != plen - 12
                        or tlv_len != 8 + data_len
                        or got_fl != fletcher16(cymple)
                    ):
                        del buf[:1]
                        continue
                    del buf[:total]
                    if peer:
                        try:
                            tx_sock.sendto(cymple, (peer, 23303))
                            if eye == 0:
                                pkts_l += 1
                            else:
                                pkts_r += 1
                        except OSError:
                            tx_errors += 1
                else:
                    if len(buf) < 24:
                        break
                    x = 0x5A
                    for b in buf[4:23]:
                        x ^= b
                    if (x & 0xFF) != buf[23]:
                        del buf[:1]
                        continue
                    lp, rp, rd, ud, ch, rssi, fl = struct.unpack_from("<IIIIBbB", buf, 4)
                    del buf[:24]
                    stats_txt = f"s3(L={lp},R={rp},rDrop={rd},uDrop={ud},ch={ch},rssi={rssi},rate={fl >> 4})"

            if now - last_log >= 2.0:
                print(
                    f"relay L={pkts_l} R={pkts_r} err={tx_errors} peer={peer or 'waiting_23302'} {stats_txt}",
                    flush=True,
                )
                last_log = now
    except KeyboardInterrupt:
        pass
    finally:
        ser.close()
        if hb_sock is not None:
            hb_sock.close()
        if tx_sock is not None:
            tx_sock.close()


if __name__ == "__main__":
    main()
