# SPDX-License-Identifier: GPL-3.0-or-later
"""Standalone PC bench-test relay for CympleFaceTracking + SmolSlime PD Hub v0.4.

Reads ESP32-S3 Super Mini TinyUSB CDC binary frames:
  - 'CYU2': dual-eye Cymple V2 video -> UDP 23303
  - 'CYS2': dongle RF/USB stats
  - 'CYT2': SmolSlime tracker IMU batches -> SlimeVR Server UDP 6969 (per-tracker socket)
  - 'CYP2': FUSB302BMPX PD 5V/3A & VBUS_Q2 ADC telemetry
"""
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
TRACKING_MAGIC = b"CYT2"
PD_MAGIC = b"CYP2"

PD_STATE_NAMES = {
    0: "NO_CHIP",
    1: "DETACHED",
    2: "ATTACHED_SNK",
    3: "PR_SWAP_SENT",
    4: "WAIT_PS_RDY",
    5: "SRC_WAIT_REQ",
    6: "SRC_5V3A_OK",
    7: "DISABLED",
    8: "FAULT",
}

SLIME_FW_NAME = b"SmolSlime-PDHub-v0.4"


def fletcher16(data: bytes) -> int:
    s1 = 0x55
    s2 = 0xAA
    for b in data:
        s1 = (s1 + b) % 255
        s2 = (s2 + s1) % 255
    return (s2 << 8) | s1


def encode_slime_handshake(tracker_id: int, imu_type: int) -> bytes:
    mac = bytes([0x02, ord("S"), ord("L"), ord("M"), 0x00, tracker_id & 0xFF])
    return (
        struct.pack(">IQiiiiiiiB", 3, 0, 0, imu_type, 0, 0, 0, 0, 19, len(SLIME_FW_NAME))
        + SLIME_FW_NAME
        + mac
    )


def encode_slime_sensor_info(seq: int, sensor_id: int, imu_type: int) -> bytes:
    return struct.pack(">IQBBB", 15, seq, sensor_id & 0xFF, 1, imu_type & 0xFF)


def encode_slime_rotation(
    seq: int, sensor_id: int, qx: float, qy: float, qz: float, qw: float, accuracy: int
) -> bytes:
    return struct.pack(">IQBBffffB", 17, seq, sensor_id & 0xFF, 1, qx, qy, qz, qw, accuracy & 0xFF)


def encode_slime_accel(seq: int, sensor_id: int, ax: float, ay: float, az: float) -> bytes:
    return struct.pack(">IQfffB", 4, seq, ax, ay, az, sensor_id & 0xFF)


def encode_slime_battery(seq: int, voltage_v: float, pct_0_to_1: float) -> bytes:
    return struct.pack(">IQff", 12, seq, voltage_v, pct_0_to_1)


class SlimeServerForwarder:
    """Forwards decoded CYT2 tracker samples to SlimeVR Server (UDP 6969) using 1 socket/tracker."""

    def __init__(self, target_ip: str | None, port: int = 6969):
        self.target_ip = target_ip
        self.port = port
        self.sockets: dict[int, socket.socket] = {}
        self.seq: dict[int, int] = {}
        self.last_hs: dict[int, float] = {}
        self.last_batt: dict[int, float] = {}
        self.sent_samples = 0
        self.tx_errors = 0

    def set_target(self, ip: str | None):
        if ip and ip != self.target_ip:
            self.target_ip = ip
            self.last_hs.clear()

    def _next_seq(self, tid: int) -> int:
        v = self.seq.get(tid, 0) + 1
        self.seq[tid] = v
        return v

    def _sock(self, tid: int) -> socket.socket:
        s = self.sockets.get(tid)
        if s is None:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setblocking(False)
            self.sockets[tid] = s
        return s

    def poll_rx(self):
        for s in self.sockets.values():
            while True:
                try:
                    data, src = s.recvfrom(128)
                    # SlimeVR PACKET_PING_PONG (ID 10) is 8 bytes: int32 packetType=10 + int32 pingId (fixes audit B6)
                    if len(data) >= 8 and struct.unpack_from(">I", data, 0)[0] == 10:
                        s.sendto(data, src)
                except BlockingIOError:
                    break
                except OSError:
                    break

    def send_sample(self, sample: tuple, now: float):
        if not self.target_ip:
            return
        (tid, sid, flags, imu, qx_i, qy_i, qz_i, qw_i, ax_i, ay_i, az_i,
         batt_mv, batt_pct, _rssi, _pseq, acc, _ts_us) = sample
        if tid < 0 or tid > 15:
            return
        dst = (self.target_ip, self.port)
        s = self._sock(tid)
        try:
            prev_hs = self.last_hs.get(tid)
            if prev_hs is None or (now - prev_hs) >= 3.0:
                self.last_hs[tid] = now
                s.sendto(encode_slime_handshake(tid, imu), dst)
                s.sendto(encode_slime_sensor_info(self._next_seq(tid), sid, imu), dst)
            if flags & 0x01:
                s.sendto(
                    encode_slime_rotation(
                        self._next_seq(tid),
                        sid,
                        qx_i / 32767.0,
                        qy_i / 32767.0,
                        qz_i / 32767.0,
                        qw_i / 32767.0,
                        acc,
                    ),
                    dst,
                )
                self.sent_samples += 1
            if flags & 0x02:
                s.sendto(
                    encode_slime_accel(self._next_seq(tid), sid, ax_i / 100.0, ay_i / 100.0, az_i / 100.0),
                    dst,
                )
            prev_batt = self.last_batt.get(tid)
            if (flags & 0x04) and (prev_batt is None or (now - prev_batt) >= 5.0):
                self.last_batt[tid] = now
                pct = max(0.0, min(1.0, batt_pct / 100.0))
                s.sendto(encode_slime_battery(self._next_seq(tid), batt_mv / 1000.0, pct), dst)
        except OSError:
            self.tx_errors += 1

    def close(self):
        for s in self.sockets.values():
            s.close()
        self.sockets.clear()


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
            dcb.Flags = 0x00000001
            if not k32.SetCommState(h, ctypes.byref(dcb)):
                raise OSError(ctypes.get_last_error(), "SetCommState failed")
            tmo = COMMTIMEOUTS(0xFFFFFFFF, 0xFFFFFFFF, 20, 0, 50)
            if not k32.SetCommTimeouts(h, ctypes.byref(tmo)):
                raise OSError(ctypes.get_last_error(), "SetCommTimeouts failed")
            if not k32.SetupComm(h, 32768, 4096):
                raise OSError(ctypes.get_last_error(), "SetupComm failed")
            if not k32.EscapeCommFunction(h, 5) or not k32.EscapeCommFunction(h, 3):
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
                self.k32.EscapeCommFunction(self.h, 6)
                self.k32.EscapeCommFunction(self.h, 4)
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
    ap.add_argument("--pc-ip", default="127.0.0.1", help="Target PC IP for Cymple UDP 23303 / SlimeVR 6969")
    ap.add_argument("--force-direct", action="store_true", help="Skip 23302 heartbeat and push directly to --pc-ip:23303")
    ap.add_argument("--slime-port", type=int, default=6969, help="SlimeVR Server UDP port (0 disables)")
    ap.add_argument("--slime-ip", default="", help="Explicit SlimeVR Server IP (defaults to --pc-ip)")
    ap.add_argument("--rate", type=int, default=0, help="ESP-NOW PHY rate override (0=auto, 1..5=11G 6..36M, 6..11=MCS0..4)")
    ap.add_argument("--pair", action="store_true", help="Send CYQ2 on connect to enter SmolSlime pairing mode")
    ap.add_argument("--pd-off", action="store_true", help="Send CYP0 and confirm via CYP2 that VBUS_Q2 stays disabled")
    args = ap.parse_args()
    if args.rate < 0 or args.rate > 11:
        raise SystemExit("--rate must be between 0 and 11")
    ping_bytes = HOST_PING if args.rate == 0 else f"CYR{args.rate:X}".encode("ascii")

    ser, is_pyserial = open_serial(args.port)
    hb_sock = None
    tx_sock = None
    slime_init_ip = args.slime_ip.strip() or args.pc_ip
    slime_manual = bool(args.slime_ip.strip() or args.force_direct)
    slime = SlimeServerForwarder(slime_init_ip if args.slime_port > 0 else None, args.slime_port) if args.slime_port > 0 else None

    buf = bytearray()
    peer = args.pc_ip if args.force_direct else None
    last_hb = 0.0
    last_ping = 0.0
    last_pd_off_tx = 0.0
    pd_off_confirmed = not args.pd_off
    last_log = time.monotonic()
    pkts_l = 0
    pkts_r = 0
    tx_errors = 0
    stats_txt = "stats=none"
    pd_txt = "pd=none"

    print(
        f"Listening on {args.port}; force_direct={args.force_direct} target={args.pc_ip}:23303 slime={slime_init_ip}:{args.slime_port}",
        flush=True,
    )
    try:
        if args.pair:
            try:
                ser.write(b"CYQ2")
            except OSError as e:
                print(f"USB pair cmd error: {e}", flush=True)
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

            # Re-send CYP0 every 500 ms until CYP2 telemetry confirms auto-swap disabled (fixes audit W10)
            if not pd_off_confirmed and (now - last_pd_off_tx) >= 0.5:
                try:
                    ser.write(b"CYP0")
                except OSError as e:
                    print(f"USB CYP0 error: {e}", flush=True)
                last_pd_off_tx = now

            if hb_sock is not None:
                while True:
                    try:
                        d, src = hb_sock.recvfrom(64)
                        if is_cymple_hb(d):
                            if peer != src[0]:
                                print(f"Cymple heartbeat from {src[0]}", flush=True)
                            peer = src[0]
                            if slime is not None and not slime_manual:
                                slime.set_target(peer)
                            last_hb = now
                    except BlockingIOError:
                        break
                if peer and (now - last_hb) >= 5.0:
                    peer = None
                    if slime is not None and not slime_manual:
                        slime.target_ip = None

            if slime is not None:
                slime.poll_rx()

            if is_pyserial:
                avail = getattr(ser, "in_waiting", 0)
                chunk = ser.read(avail or 1)
            else:
                chunk = ser.read(2048)
            if chunk:
                buf.extend(chunk)

            while len(buf) >= 8:
                candidates = [
                    x for x in (
                        buf.find(VIDEO_MAGIC),
                        buf.find(STATS_MAGIC),
                        buf.find(TRACKING_MAGIC),
                        buf.find(PD_MAGIC),
                    )
                    if x >= 0
                ]
                if not candidates:
                    if len(buf) > 3:
                        del buf[:-3]
                    break
                pos = min(candidates)
                if pos > 0:
                    del buf[:pos]
                if len(buf) < 8:
                    break
                tag = buf[2]
                if tag == ord("U"):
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
                elif tag == ord("S"):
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
                elif tag == ord("T"):
                    plen = buf[4] | (buf[5] << 8)
                    flags = buf[6]
                    chk = buf[7]
                    count = flags & 0x0F
                    exp = ((plen & 0xFF) ^ (plen >> 8) ^ flags ^ 0x5A) & 0xFF
                    if count < 1 or count > 4 or plen != count * 28 or chk != exp:
                        del buf[:1]
                        continue
                    total = 8 + plen + 2
                    if len(buf) < total:
                        break
                    payload = bytes(buf[8 : 8 + plen])
                    got_fl = buf[8 + plen] | (buf[8 + plen + 1] << 8)
                    if got_fl != fletcher16(payload):
                        del buf[:1]
                        continue
                    del buf[:total]
                    if slime is not None:
                        for i in range(count):
                            sample = struct.unpack_from("<BBBBhhhhhhhHBbBBI", payload, i * 28)
                            slime.send_sample(sample, now)
                else:  # 'P' (PD telemetry)
                    if len(buf) < 20:
                        break
                    x = 0x5A
                    for b in buf[4:19]:
                        x ^= b
                    if (x & 0xFF) != buf[19]:
                        del buf[:1]
                        continue
                    st, cc, fl, cid, vbus_mv, c_mv, c_ma, swaps, last_rx, rx_cnt = struct.unpack_from(
                        "<BBBBHHHBBH", buf, 4
                    )
                    del buf[:20]
                    if not pd_off_confirmed and (st == 7 or (fl & 0x08) == 0 or st == 0):
                        pd_off_confirmed = True
                        print("Confirmed CYP0: VBUS_Q2 auto-swap disabled", flush=True)
                    faults = ""
                    if fl & 0x10:
                        faults += ",OVP"
                    if fl & 0x20:
                        faults += ",UVP"
                    if (fl & 0x08) == 0:
                        faults += ",DIS"
                    pd_txt = (
                        f"pd({PD_STATE_NAMES.get(st, st)},v={vbus_mv}mV,cc={cc},"
                        f"{c_mv}mV/{c_ma}mA,sw={swaps},id=0x{cid:02X},fl=0x{fl:02X}{faults})"
                    )

            if now - last_log >= 2.0:
                slime_txt = (
                    f"T={slime.sent_samples}({len(slime.sockets)},err={slime.tx_errors})" if slime is not None else "T=off"
                )
                print(
                    f"relay L={pkts_l} R={pkts_r} {slime_txt} err={tx_errors} peer={peer or 'waiting_23302'} {stats_txt} {pd_txt}",
                    flush=True,
                )
                last_log = now
    except KeyboardInterrupt:
        pass
    finally:
        try:
            ser.write(b"CYW2")
        except Exception:
            pass
        ser.close()
        if hb_sock is not None:
            hb_sock.close()
        if tx_sock is not None:
            tx_sock.close()
        if slime is not None:
            slime.close()


if __name__ == "__main__":
    main()
