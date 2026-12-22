# SPDX-License-Identifier: GPL-3.0-or-later
"""Cymple 眼追一键刷机与配网工具（Windows 图形界面，面向零基础用户）.

功能：
1. 一键刷写左眼 ESP32-CAM、右眼 ESP32-CAM、ESP32-S3 Super Mini 整包固件（固定地址 0x0）。
2. 自动扫描 Cymple-Setup-* 配网热点并一键下发 2.4GHz Wi-Fi 配置（支持完成后自动切回原 Wi-Fi）。
3. 支持局域网在线检测（status.json）、改配 Wi-Fi、打开网页控制台与远程重启。
"""
import ctypes
import html
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import serial.tools.list_ports
    HAS_PYSERIAL = True
except ImportError:
    HAS_PYSERIAL = False


APP_TITLE = "Cymple 全合一刷机 · 配网 · 装APK工具 v0.4-rc1"
REPO_RELEASES_URL = "https://github.com/skyslight1/cymple-bridge-pdhub/releases/tag/v0.4-rc1"
BEGINNER_GUIDE_URL = "https://github.com/skyslight1/cymple-bridge-pdhub/blob/main/docs/BEGINNER_GUIDE.md"
QUEST_APK_PACKAGE = "org.cymple.ch347bridge"
QUEST_MAIN_ACTIVITY = "org.cymple.ch347bridge/.MainActivity"
DEFAULT_APK_NAMES = (
    "cymple-ch347-bridge-debug.apk",
    "Quest2桥接软件_debug测试签名.apk",
)

BOARD_PROFILES = {
    "left": {
        "label": "左眼 ESP32-CAM",
        "chip": "esp32",
        "baud": "460800",
        "default_bins": [
            "left-esp32cam-merged-0x0.bin",
            "左眼_ESP32-CAM_首次刷机整包_0x0地址.bin",
            "left.ino.merged.bin",
        ],
        "tip": (
            "1) 用 ESP32-CAM-MB 底板插入电脑（若接过 GPIO2 双眼同步线，刷机前请先拔掉）。\n"
            "2) 若手动接杜邦线，需先短接 IO0 与 GND 再上电。\n"
            "3) 刷完断电、拔掉 IO0 短接线，贴标签写上「左眼」。"
        ),
    },
    "right": {
        "label": "右眼 ESP32-CAM",
        "chip": "esp32",
        "baud": "460800",
        "default_bins": [
            "right-esp32cam-merged-0x0.bin",
            "右眼_ESP32-CAM_首次刷机整包_0x0地址.bin",
            "right.ino.merged.bin",
        ],
        "tip": (
            "1) 用 ESP32-CAM-MB 底板插入电脑（若接过 GPIO2 双眼同步线，刷机前请先拔掉）。\n"
            "2) 若手动接杜邦线，需先短接 IO0 与 GND 再上电。\n"
            "3) 刷完断电、拔掉 IO0 短接线，贴标签写上「右眼」。"
        ),
    },
    "dongle_s3": {
        "label": "接收棒 ESP32-S3 Super Mini",
        "chip": "esp32s3",
        "baud": "460800",
        "default_bins": [
            "dongle-esp32s3-merged-0x0.bin",
            "接收棒_ESP32-S3_首次刷机整包_0x0地址.bin",
            "dongle_s3.ino.merged.bin",
        ],
        "tip": (
            "1) 先按住板子上的 BOOT 小按钮不松手，再把数据线插进电脑 USB 口。\n"
            "2) 等 1 秒后松开 BOOT，点击「刷新串口」选中新出现的 COM 口。\n"
            "3) 刷完后拔插一次 USB 线（或按 RST 键）即可启动。"
        ),
    },
}

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def resource_dirs():
    dirs = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(Path(meipass))
            dirs.append(Path(meipass) / "firmware")
    here = Path(__file__).resolve().parent
    dirs.extend([here, here / "firmware", Path.cwd()])
    return dirs


def find_esptool():
    for d in resource_dirs():
        for name in ("esptool.exe", "esptool"):
            cand = d / name
            if cand.exists() and cand.is_file():
                return str(cand)
    found = shutil.which("esptool") or shutil.which("esptool.exe")
    if found:
        return found
    return None


def find_adb():
    extra = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            extra.append(Path(meipass) / "adb")
        extra.append(Path(sys.executable).resolve().parent / "adb")
    extra.append(Path(__file__).resolve().parent / "adb")
    for d in extra + resource_dirs():
        for name in ("adb.exe", "adb"):
            cand = d / name
            if cand.exists() and cand.is_file():
                return str(cand)
    return shutil.which("adb") or shutil.which("adb.exe")


def find_default_apk():
    extra = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            extra.append(Path(meipass) / "apk")
        extra.append(Path(sys.executable).resolve().parent / "apk")
    extra.append(Path(__file__).resolve().parent / "apk")
    for d in extra + resource_dirs():
        for name in DEFAULT_APK_NAMES:
            cand = d / name
            if cand.exists() and cand.is_file():
                return str(cand)
    return ""


def translate_adb_error(text):
    t = text.lower()
    if "unauthorized" in t:
        return "Quest 尚未授权电脑！请戴上头显，在弹窗里勾选「始终允许」并点「允许 USB 调试」，然后重试。"
    if "no devices" in t or "device not found" in t or "more than one device" in t:
        if "more than one" in t:
            return "检测到多台安卓设备，请先拔掉手机或其他安卓设备，只留 Quest 2。"
        return "没检测到 Quest 2：请检查① 已开启开发者模式；② 用的是能传数据的 USB 线；③ 头显没有休眠。"
    if "install_failed_update_incompatible" in t or "signatures do not match" in t:
        return "旧版本签名冲突：请先在 Quest 2 中卸载旧的 Cymple 桥接 App（或点下方「先卸载旧版」），再重新安装。"
    if "offline" in t:
        return "设备显示 offline：请拔插一次 Quest 的 USB 线，戴上头显重新点允许调试。"
    return "操作失败，请查看上方日志提示并检查 USB 连接与头显授权状态。"


def find_default_bin(board_key):
    profile = BOARD_PROFILES[board_key]
    for d in resource_dirs():
        for name in profile["default_bins"]:
            cand = d / name
            if cand.exists() and cand.is_file():
                return str(cand)
    return ""


def is_likely_partial_bin(bin_path):
    p = Path(bin_path)
    low = p.name.lower()
    if any(k in low for k in ("ota", "应用升级", "-app.")):
        return True
    if "merged" in low or "整包" in p.name or "0x0" in low:
        return False
    try:
        return p.stat().st_size < 2 * 1024 * 1024
    except OSError:
        return False


def translate_esptool_error(output_text):
    t = output_text.lower()
    if "permissionerror" in t or "could not open port" in t or "access is denied" in t:
        return "串口被占用或打不开：请关闭 Arduino IDE、串口助手、其他刷机工具，或重新插拔 USB 线后重试。"
    if "failed to connect" in t or "wrong boot mode" in t or "no serial data received" in t:
        return (
            "没有进入下载模式！\n"
            "• ESP32-CAM：确认 IO0 已短接 GND（或底板已插紧）并断掉 GPIO2 同步线；点刷写时可轻按一下 RST。\n"
            "• ESP32-S3：先按住 BOOT 键不放再插 USB，1 秒后松手重试。"
        )
    if "this chip is esp32-s3" in t:
        return "选错板子型号了！你插的是 ESP32-S3，请在上面改选「接收棒 ESP32-S3 Super Mini」。"
    if "this chip is esp32," in t or "this chip is esp32 " in t:
        return "选错板子型号了！你插的是普通 ESP32（ESP32-CAM），请在上面改选「左眼」或「右眼」。"
    if "serialexception" in t or "device disconnected" in t or "stopped responding" in t:
        return "刷写中途连接断开：请换一根质量更好的数据线（不要只充电线），尽量直接插电脑主板 USB 口。"
    return "刷写失败，请查看上方日志末尾报错，确认串口号、板子型号、下载模式和数据线后重试。"


def run_netsh(args, timeout=15):
    proc = subprocess.run(
        ["netsh", *args],
        capture_output=True,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )
    raw = proc.stdout + proc.stderr
    for enc in ("utf-8", "gbk", "mbcs"):
        try:
            return proc.returncode, raw.decode(enc)
        except Exception:
            continue
    return proc.returncode, raw.decode("utf-8", errors="replace")


def get_current_wifi_ssid():
    if sys.platform != "win32":
        return ""
    try:
        rc, out = run_netsh(["wlan", "show", "interfaces"])
        if rc != 0:
            return ""
        for line in out.splitlines():
            m = re.match(r"^\s*SSID\s*:\s*(.+?)\s*$", line, re.I)
            if m and not line.strip().upper().startswith("BSSID"):
                return m.group(1).strip()
    except Exception:
        pass
    return ""


def scan_wifi_ssids():
    if sys.platform != "win32":
        return []
    rc, out = run_netsh(["wlan", "show", "networks"])
    if rc != 0:
        return []
    ssids = []
    seen = set()
    for line in out.splitlines():
        m = re.match(r"^\s*SSID\s+\d+\s*:\s*(.*?)\s*$", line, re.I)
        if m:
            name = m.group(1).strip()
            if name and name not in seen:
                seen.add(name)
                ssids.append(name)
    ssids.sort(key=lambda s: (0 if s.lower().startswith("cymple-setup-") else 1, s.lower()))
    return ssids


def build_open_wifi_profile_xml(ssid):
    esc = html.escape(ssid, quote=True)
    return (
        '<?xml version="1.0"?>'
        '<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">'
        f"<name>{esc}</name>"
        "<SSIDConfig><SSID>"
        f"<name>{esc}</name>"
        "</SSID></SSIDConfig>"
        "<connectionType>ESS</connectionType>"
        "<connectionMode>manual</connectionMode>"
        "<MSM><security><authEncryption>"
        "<authentication>open</authentication>"
        "<encryption>none</encryption>"
        "<useOneX>false</useOneX>"
        "</authEncryption></security></MSM>"
        "</WLANProfile>"
    )


def http_get_json(url, timeout=4.0):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-store"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def http_post_form(url, fields, timeout=6.0):
    data = urllib.parse.urlencode(fields).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def list_serial_ports():
    if HAS_PYSERIAL:
        ports = []
        for p in serial.tools.list_ports.comports():
            desc = (p.description or "").strip()
            label = f"{p.device}  —  {desc}" if desc else p.device
            ports.append((p.device, label))
        ports.sort(key=lambda x: x[0])
        return ports
    return []


class CympleFlasherApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("860x710")
        self.root.minsize(780, 620)

        self.ui_queue = queue.Queue()
        self.flash_proc = None
        self.flashing = False
        self.wifi_busy = False
        self.adb_busy = False
        self.port_map = {}

        self.board_var = tk.StringVar(value="left")
        self.port_var = tk.StringVar(value="")
        self.bin_var = tk.StringVar(value="")
        self.erase_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="准备就绪。请先选择要刷写的板子并插入电脑 USB。")

        self.setup_ap_var = tk.StringVar(value="")
        self.home_ssid_var = tk.StringVar(value=get_current_wifi_ssid())
        self.home_pass_var = tk.StringVar(value="")
        self.show_pass_var = tk.BooleanVar(value=False)
        self.lan_target_var = tk.StringVar(value="http://cymple-left.local")
        self.wifi_status_var = tk.StringVar(value="请先拔掉 S3 接收棒，只给左/右眼上电并等待约 15 秒。")

        self.apk_var = tk.StringVar(value=find_default_apk())
        self.adb_status_var = tk.StringVar(value="请用数据线把 Quest 2 连到电脑，然后点「检测 Quest」。")
        self.launch_after_var = tk.BooleanVar(value=True)

        self._setup_style()
        self._build_ui()
        self._on_board_change()
        self._refresh_ports()
        self.root.after(80, self._drain_queue)

    def _setup_style(self):
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except Exception:
            pass
        default_font = ("Microsoft YaHei UI", 9)
        self.root.option_add("*Font", default_font)
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 13, "bold"))
        style.configure("Section.TLabelframe.Label", font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("Primary.TButton", font=("Microsoft YaHei UI", 10, "bold"), padding=(14, 6))

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=(14, 10, 14, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Cymple 全合一刷机 · 配网 · 装APK工具", style="Title.TLabel").pack(side="left")
        esptool_ok = find_esptool() is not None
        adb_ok = find_adb() is not None
        badge_txt = f"esptool:{'就绪' if esptool_ok else '缺失'}  |  ADB:{'就绪' if adb_ok else '缺失'}"
        badge_fg = "#1b7a3d" if (esptool_ok and adb_ok) else "#b45309"
        ttk.Label(top, text=badge_txt, foreground=badge_fg).pack(side="right")

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=12, pady=(4, 10))

        self.tab_flash = ttk.Frame(nb, padding=12)
        self.tab_wifi = ttk.Frame(nb, padding=12)
        self.tab_apk = ttk.Frame(nb, padding=12)
        self.tab_help = ttk.Frame(nb, padding=12)
        nb.add(self.tab_flash, text="  1. 一键刷写固件  ")
        nb.add(self.tab_wifi, text="  2. 一键无线配网  ")
        nb.add(self.tab_apk, text="  3. 一键装 Quest APK  ")
        nb.add(self.tab_help, text="  4. 新手必读与状态  ")

        self._build_flash_tab()
        self._build_wifi_tab()
        self._build_apk_tab()
        self._build_help_tab()

    def _build_flash_tab(self):
        f = self.tab_flash

        board_box = ttk.LabelFrame(f, text="第一步：你要刷哪一块板子？", style="Section.TLabelframe", padding=10)
        board_box.pack(fill="x", pady=(0, 8))
        btn_row = ttk.Frame(board_box)
        btn_row.pack(fill="x")
        for key in ("left", "right", "dongle_s3"):
            ttk.Radiobutton(
                btn_row,
                text=BOARD_PROFILES[key]["label"],
                variable=self.board_var,
                value=key,
                command=self._on_board_change,
            ).pack(side="left", padx=(0, 22))
        self.board_tip_lbl = ttk.Label(board_box, text="", foreground="#444444", justify="left")
        self.board_tip_lbl.pack(fill="x", pady=(8, 0))

        port_box = ttk.LabelFrame(f, text="第二步：选择串口（插上 USB 后点刷新）", style="Section.TLabelframe", padding=10)
        port_box.pack(fill="x", pady=(0, 8))
        prow = ttk.Frame(port_box)
        prow.pack(fill="x")
        self.port_combo = ttk.Combobox(prow, textvariable=self.port_var, state="readonly")
        self.port_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(prow, text="刷新串口", command=self._refresh_ports).pack(side="left")

        bin_box = ttk.LabelFrame(f, text="第三步：固件整包文件（默认已自动匹配，烧录地址固定 0x0）", style="Section.TLabelframe", padding=10)
        bin_box.pack(fill="x", pady=(0, 8))
        brow = ttk.Frame(bin_box)
        brow.pack(fill="x")
        ttk.Entry(brow, textvariable=self.bin_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(brow, text="手动选择 .bin", command=self._browse_bin).pack(side="left")
        ttk.Checkbutton(
            bin_box,
            text="刷写前清空旧配置（抹除旧 Wi-Fi 密码；第一次刷或遇到故障时可勾选）",
            variable=self.erase_var,
        ).pack(anchor="w", pady=(6, 0))

        act = ttk.Frame(f)
        act.pack(fill="x", pady=(2, 8))
        self.flash_btn = ttk.Button(act, text="一键刷写固件", style="Primary.TButton", command=self._start_flash)
        self.flash_btn.pack(side="left")
        self.cancel_btn = ttk.Button(act, text="停止", command=self._cancel_flash, state="disabled")
        self.cancel_btn.pack(side="left", padx=(8, 0))
        ttk.Label(act, textvariable=self.status_var, foreground="#1d4ed8").pack(side="left", padx=(14, 0))

        self.progress = ttk.Progressbar(f, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(0, 8))

        log_box = ttk.LabelFrame(f, text="刷写日志", style="Section.TLabelframe", padding=6)
        log_box.pack(fill="both", expand=True)
        self.flash_log = tk.Text(log_box, height=11, wrap="word", font=("Consolas", 9), state="disabled", bg="#0f172a", fg="#e2e8f0")
        sb = ttk.Scrollbar(log_box, command=self.flash_log.yview)
        self.flash_log.configure(yscrollcommand=sb.set)
        self.flash_log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def _build_wifi_tab(self):
        f = self.tab_wifi

        note = ttk.Label(
            f,
            text=(
                "使用前提：只给「左眼」或「右眼」上电，先不要插 ESP32-S3 接收棒，等约 15 秒后眼睛会放出配网热点 Cymple-Setup-xxx。\n"
                "重要提醒：ESP32 只支持 2.4GHz Wi-Fi（搜不到 5GHz）；本工具不会上传或保存你的密码到日志。"
            ),
            foreground="#b45309",
            justify="left",
            wraplength=790,
        )
        note.pack(fill="x", pady=(0, 10))

        ap_box = ttk.LabelFrame(f, text="方式 A（推荐）：自动连设备热点一键配网", style="Section.TLabelframe", padding=10)
        ap_box.pack(fill="x", pady=(0, 10))

        r1 = ttk.Frame(ap_box)
        r1.pack(fill="x", pady=(0, 6))
        ttk.Label(r1, text="设备配网热点：", width=16).pack(side="left")
        self.ap_combo = ttk.Combobox(r1, textvariable=self.setup_ap_var, state="normal")
        self.ap_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r1, text="扫描热点", command=self._scan_aps).pack(side="left")

        r2 = ttk.Frame(ap_box)
        r2.pack(fill="x", pady=(0, 6))
        ttk.Label(r2, text="家里 2.4G Wi-Fi：", width=16).pack(side="left")
        ttk.Entry(r2, textvariable=self.home_ssid_var).pack(side="left", fill="x", expand=True)

        r3 = ttk.Frame(ap_box)
        r3.pack(fill="x", pady=(0, 8))
        ttk.Label(r3, text="Wi-Fi 密码：", width=16).pack(side="left")
        self.pass_entry = ttk.Entry(r3, textvariable=self.home_pass_var, show="•")
        self.pass_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Checkbutton(r3, text="显示密码", variable=self.show_pass_var, command=self._toggle_pass).pack(side="left")

        r4 = ttk.Frame(ap_box)
        r4.pack(fill="x")
        self.auto_wifi_btn = ttk.Button(r4, text="一键连热点并配网", style="Primary.TButton", command=self._start_auto_wifi)
        self.auto_wifi_btn.pack(side="left")
        ttk.Label(r4, textvariable=self.wifi_status_var, foreground="#1d4ed8").pack(side="left", padx=(12, 0))

        lan_box = ttk.LabelFrame(f, text="方式 B：已连上家里的 Wi-Fi（或已手动连上 192.168.4.1）", style="Section.TLabelframe", padding=10)
        lan_box.pack(fill="x", pady=(0, 10))
        lr1 = ttk.Frame(lan_box)
        lr1.pack(fill="x", pady=(0, 8))
        ttk.Label(lr1, text="设备地址：", width=16).pack(side="left")
        self.lan_combo = ttk.Combobox(
            lr1,
            textvariable=self.lan_target_var,
            values=["http://cymple-left.local", "http://cymple-right.local", "http://192.168.4.1"],
        )
        self.lan_combo.pack(side="left", fill="x", expand=True)

        lr2 = ttk.Frame(lan_box)
        lr2.pack(fill="x")
        ttk.Button(lr2, text="检测设备状态", command=self._check_lan_status).pack(side="left", padx=(0, 8))
        ttk.Button(lr2, text="直接下发上方 Wi-Fi", command=self._send_wifi_direct).pack(side="left", padx=(0, 8))
        ttk.Button(lr2, text="打开网页控制台", command=lambda: webbrowser.open(self.lan_target_var.get().strip() or "http://192.168.4.1")).pack(side="left", padx=(0, 8))
        ttk.Button(lr2, text="重启该设备", command=self._reboot_device).pack(side="left")

        wlog_box = ttk.LabelFrame(f, text="配网与检测日志（已隐藏密码）", style="Section.TLabelframe", padding=6)
        wlog_box.pack(fill="both", expand=True)
        self.wifi_log = tk.Text(wlog_box, height=10, wrap="word", font=("Consolas", 9), state="disabled", bg="#0f172a", fg="#e2e8f0")
        wsb = ttk.Scrollbar(wlog_box, command=self.wifi_log.yview)
        self.wifi_log.configure(yscrollcommand=wsb.set)
        self.wifi_log.pack(side="left", fill="both", expand=True)
        wsb.pack(side="right", fill="y")

    def _build_apk_tab(self):
        f = self.tab_apk

        tip_box = ttk.LabelFrame(f, text="连接 Quest 2 准备（不用再装 SideQuest 或 ADB！）", style="Section.TLabelframe", padding=10)
        tip_box.pack(fill="x", pady=(0, 10))
        ttk.Label(
            tip_box,
            text=(
                "1) 在 Meta Quest 手机 App 中开启头显的「开发者模式」。\n"
                "2) 用能传数据的 Type-C 线把 Quest 2 连接到电脑。\n"
                "3) 戴上头显，看到「允许 USB 调试」弹窗后勾选「始终允许」并点「允许」。"
            ),
            foreground="#334155",
            justify="left",
        ).pack(anchor="w")

        apk_box = ttk.LabelFrame(f, text="要安装的桥接软件 APK（默认已内置）", style="Section.TLabelframe", padding=10)
        apk_box.pack(fill="x", pady=(0, 10))
        arow = ttk.Frame(apk_box)
        arow.pack(fill="x")
        ttk.Entry(arow, textvariable=self.apk_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(arow, text="手动选择 .apk", command=self._browse_apk).pack(side="left")
        ttk.Checkbutton(apk_box, text="安装完成后自动在 Quest 2 上打开该软件", variable=self.launch_after_var).pack(anchor="w", pady=(6, 0))

        act = ttk.Frame(f)
        act.pack(fill="x", pady=(0, 8))
        ttk.Button(act, text="检测 Quest 连接", command=self._check_adb_devices).pack(side="left", padx=(0, 8))
        self.install_apk_btn = ttk.Button(act, text="一键安装到 Quest 2", style="Primary.TButton", command=self._start_install_apk)
        self.install_apk_btn.pack(side="left", padx=(0, 8))
        ttk.Button(act, text="先卸载旧版", command=self._uninstall_old_apk).pack(side="left")

        ttk.Label(f, textvariable=self.adb_status_var, foreground="#1d4ed8", wraplength=790, justify="left").pack(fill="x", pady=(0, 8))

        alog_box = ttk.LabelFrame(f, text="ADB 安装日志", style="Section.TLabelframe", padding=6)
        alog_box.pack(fill="both", expand=True)
        self.adb_log = tk.Text(alog_box, height=12, wrap="word", font=("Consolas", 9), state="disabled", bg="#0f172a", fg="#e2e8f0")
        asb = ttk.Scrollbar(alog_box, command=self.adb_log.yview)
        self.adb_log.configure(yscrollcommand=asb.set)
        self.adb_log.pack(side="left", fill="both", expand=True)
        asb.pack(side="right", fill="y")

    def _build_help_tab(self):
        f = self.tab_help
        txt = (
            "傻瓜式 4 步上手流程（只需要这 1 个 EXE！）：\n"
            "  1. 「1. 一键刷写固件」：依次刷好 左眼、右眼、接收棒 ESP32-S3（整包自动从 0x0 烧录）。\n"
            "  2. 「3. 一键装 Quest APK」：Quest 连电脑点「允许 USB 调试」，一键安装桥接软件。\n"
            "  3. 平时使用时：Quest 2 连 5GHz Wi-Fi，把 ESP32-S3 插到 Quest 上，打开 App 点「开始」并允许权限，\n"
            "     然后直接打开电脑上的 appCymple —— 平时电脑上不需要运行任何脚本！\n"
            "  4. 如果想调画面亮度或无线升级固件：先拔掉 S3 等 5~15 秒，用「2. 一键无线配网」连上家里 2.4G Wi-Fi，\n"
            "     然后打开 http://cymple-left.local/ 或 http://cymple-right.local/。\n\n"
            "验证状态说明：\n"
            "  • ✅ 已实机验证：ESP32-CAM 左右眼 + ESP32-S3 + Quest 2 APK → PC appCymple 出图（左 ~46.9 / 右 ~40.2 FPS）\n"
            "  • ✅ 已实机验证：Wi-Fi 灰度/亮度对齐 + 双分区 Web OTA 升级\n"
            "  • ❌ 尚未实物验证：PD Hub v0.4 RC1 四层 PCB 与 v0.4 3D 打印外壳（新手先别急着做）\n"
            "  • 🚧 尚未实现：FUSB302BMPX 边充边用与 nRF52840 SPI 全追转发固件\n"
        )
        ttk.Label(f, text=txt, justify="left", anchor="nw").pack(fill="x", pady=(4, 14))
        br = ttk.Frame(f)
        br.pack(anchor="w")
        ttk.Button(br, text="打开 Releases 下载页面", command=lambda: webbrowser.open(REPO_RELEASES_URL)).pack(side="left", padx=(0, 10))
        ttk.Button(br, text="打开零基础图文教程", command=lambda: webbrowser.open(BEGINNER_GUIDE_URL)).pack(side="left")

    def _append_log(self, widget, msg):
        widget.configure(state="normal")
        widget.insert("end", msg.rstrip() + "\n")
        widget.see("end")
        widget.configure(state="disabled")

    def _drain_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "flash_log":
                    self._append_log(self.flash_log, payload)
                elif kind == "flash_progress":
                    self.progress["value"] = payload
                elif kind == "flash_status":
                    self.status_var.set(payload)
                elif kind == "flash_done":
                    ok, msg = payload
                    self.flashing = False
                    self.flash_btn.configure(state="normal")
                    self.cancel_btn.configure(state="disabled")
                    self.status_var.set(msg)
                    if ok:
                        self.progress["value"] = 100
                        messagebox.showinfo("刷写完成", msg)
                    else:
                        messagebox.showwarning("刷写未完成", msg)
                elif kind == "wifi_log":
                    self._append_log(self.wifi_log, payload)
                elif kind == "wifi_status":
                    self.wifi_status_var.set(payload)
                elif kind == "wifi_aps":
                    self.ap_combo["values"] = payload
                    setup_hits = [s for s in payload if s.lower().startswith("cymple-setup-")]
                    if setup_hits:
                        self.setup_ap_var.set(setup_hits[0])
                        self.wifi_status_var.set(f"找到 {len(setup_hits)} 个 Cymple 配网热点，直接点「一键连热点并配网」")
                    elif payload:
                        self.wifi_status_var.set("未发现 Cymple-Setup-*，请确认已拔掉 S3 并等待 15~20 秒")
                    else:
                        self.wifi_status_var.set("未扫描到 Wi-Fi 热点，请检查电脑无线网卡是否开启")
                elif kind == "wifi_done":
                    ok, msg = payload
                    self.wifi_busy = False
                    self.auto_wifi_btn.configure(state="normal")
                    self.wifi_status_var.set(msg)
                    if ok:
                        messagebox.showinfo("配网成功", msg)
                    else:
                        messagebox.showwarning("配网提示", msg)
                elif kind == "adb_log":
                    self._append_log(self.adb_log, payload)
                elif kind == "adb_status":
                    self.adb_status_var.set(payload)
                elif kind == "adb_done":
                    ok, msg, popup = payload
                    self.adb_busy = False
                    self.install_apk_btn.configure(state="normal")
                    self.adb_status_var.set(msg)
                    if popup:
                        if ok:
                            messagebox.showinfo("操作成功", msg)
                        else:
                            messagebox.showwarning("安装提示", msg)
        except queue.Empty:
            pass
        self.root.after(80, self._drain_queue)

    def _on_board_change(self):
        key = self.board_var.get()
        profile = BOARD_PROFILES[key]
        self.board_tip_lbl.configure(text=profile["tip"])
        default_bin = find_default_bin(key)
        self.bin_var.set(default_bin)
        if default_bin:
            self.status_var.set(f"已自动匹配 {profile['label']} 整包固件")
        else:
            self.status_var.set("未检测到默认整包固件，请点「手动选择 .bin」")

    def _refresh_ports(self):
        ports = list_serial_ports()
        self.port_map = {}
        labels = []
        for dev, label in ports:
            self.port_map[label] = dev
            labels.append(label)
        self.port_combo["values"] = labels
        if labels:
            cur = self.port_var.get()
            if cur not in self.port_map:
                self.port_var.set(labels[-1])
        else:
            self.port_var.set("")
            self.status_var.set("没有检测到 COM 串口，请检查 USB 数据线或 CH340 驱动")

    def _browse_bin(self):
        p = filedialog.askopenfilename(
            title="选择固件 .bin 文件（首次刷机请选择整包 0x0 文件）",
            filetypes=[("固件文件", "*.bin"), ("所有文件", "*.*")],
        )
        if p:
            self.bin_var.set(p)
            if is_likely_partial_bin(p):
                messagebox.showwarning(
                    "提醒：这可能不是首次刷机整包",
                    "你选择的文件像是 OTA / 应用升级包（不是 4MB 整包）。\n"
                    "首次从 0x0 串口刷机必须使用包含「merged / 整包 / 0x0」的 4MB 整包文件！",
                )

    def _toggle_pass(self):
        self.pass_entry.configure(show="" if self.show_pass_var.get() else "•")

    def _start_flash(self):
        if self.flashing:
            return
        esptool = find_esptool()
        if not esptool:
            messagebox.showerror("缺少刷机工具", "未找到 esptool.exe。请下载官方打包的单文件 EXE，或把 esptool.exe 放在同目录。")
            return
        port_label = self.port_var.get()
        port = self.port_map.get(port_label, port_label.split()[0] if port_label else "")
        if not port:
            messagebox.showwarning("请先选串口", "请先插上板子并点击「刷新串口」，然后选中对应的 COM 口。")
            return
        bin_path = self.bin_var.get().strip()
        if not bin_path or not Path(bin_path).exists():
            messagebox.showwarning("请先选固件", "找不到指定的 .bin 固件文件，请点击「手动选择 .bin」。")
            return
        if is_likely_partial_bin(bin_path):
            go = messagebox.askyesno(
                "确认是否继续？",
                "你选中的文件像是「无线 OTA / 应用升级包」，不是 4MB 整包！\n"
                "从 0x0 地址刷入它会导致板子无法启动。\n\n确定仍要继续吗？",
            )
            if not go:
                return

        profile = BOARD_PROFILES[self.board_var.get()]
        cmd = [
            esptool,
            "--chip", profile["chip"],
            "--port", port,
            "--baud", profile["baud"],
            "--before", "default-reset",
            "--after", "hard-reset",
            "write-flash",
        ]
        if self.erase_var.get():
            cmd.append("--erase-all")
        cmd.extend(["0x0", bin_path])

        self.flashing = True
        self.flash_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress["value"] = 0
        self.status_var.set(f"正在刷写 {profile['label']}（{port}）...")
        self._append_log(self.flash_log, f"\n=== 开始刷写 {profile['label']} @ {port} ===")
        self._append_log(self.flash_log, f"文件: {Path(bin_path).name}  地址: 0x0")

        threading.Thread(target=self._flash_worker, args=(cmd, profile["label"]), daemon=True).start()

    def _cancel_flash(self):
        proc = self.flash_proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                self.ui_queue.put(("flash_log", "[已请求停止刷写]"))
            except Exception:
                pass

    def _flash_worker(self, cmd, label):
        collected = []
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=CREATE_NO_WINDOW,
            )
            self.flash_proc = proc
            for line in proc.stdout:
                line = line.rstrip()
                if not line:
                    continue
                collected.append(line)
                self.ui_queue.put(("flash_log", line))
                m = re.search(r"\((\d{1,3})\s*%\)", line)
                if m:
                    self.ui_queue.put(("flash_progress", min(100, int(m.group(1)))))
            rc = proc.wait()
            if rc == 0:
                self.ui_queue.put(("flash_done", (True, f"{label} 刷写成功！请断开短接线/拔插 USB 重启板子。")))
            else:
                hint = translate_esptool_error("\n".join(collected))
                self.ui_queue.put(("flash_done", (False, hint)))
        except Exception as exc:
            self.ui_queue.put(("flash_done", (False, f"启动刷写工具失败：{exc}")))
        finally:
            self.flash_proc = None

    def _scan_aps(self):
        self.wifi_status_var.set("正在扫描周围 Wi-Fi 热点...")
        threading.Thread(target=lambda: self.ui_queue.put(("wifi_aps", scan_wifi_ssids())), daemon=True).start()

    def _start_auto_wifi(self):
        if self.wifi_busy:
            return
        if sys.platform != "win32":
            messagebox.showinfo("提示", "自动切换热点仅支持 Windows，请在方式 B 中手动连热点后下发。")
            return
        ap = self.setup_ap_var.get().strip()
        home_ssid = self.home_ssid_var.get().strip()
        home_pass = self.home_pass_var.get()
        if not ap:
            messagebox.showwarning("请先选择设备热点", "请点击「扫描热点」，选中 Cymple-Setup-left/right-xxxx。")
            return
        if not home_ssid or len(home_ssid.encode("utf-8")) > 32:
            messagebox.showwarning("Wi-Fi 名称无效", "请填写你家 2.4GHz Wi-Fi 名称（1~32 字节）。")
            return
        if len(home_pass.encode("utf-8")) > 63:
            messagebox.showwarning("密码过长", "Wi-Fi 密码不能超过 63 字节。")
            return
        if home_ssid.lower().startswith("cymple-setup-"):
            messagebox.showwarning("填错了", "「家里 2.4G Wi-Fi」应填你家路由器名称，不是设备配网热点。")
            return

        self.wifi_busy = True
        self.auto_wifi_btn.configure(state="disabled")
        self.wifi_status_var.set("正在自动配网，请勿断电...")
        threading.Thread(target=self._auto_wifi_worker, args=(ap, home_ssid, home_pass), daemon=True).start()

    def _auto_wifi_worker(self, ap_ssid, home_ssid, home_pass):
        prev_ssid = get_current_wifi_ssid()
        temp_xml = None
        added_profile = False
        try:
            self.ui_queue.put(("wifi_log", f"\n=== 开始自动配网：{ap_ssid} ==="))
            if prev_ssid and prev_ssid != ap_ssid:
                self.ui_queue.put(("wifi_log", f"已记住原网络：{prev_ssid}（完成后自动切回）"))

            fd, temp_xml = tempfile.mkstemp(prefix="cymple_ap_", suffix=".xml")
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write(build_open_wifi_profile_xml(ap_ssid))

            rc, out = run_netsh(["wlan", "add", "profile", f"filename={temp_xml}", "user=current"])
            if rc != 0:
                self.ui_queue.put(("wifi_done", (False, f"添加临时热点配置失败：{out.strip()}")))
                return
            added_profile = True

            rc, out = run_netsh(["wlan", "connect", f"name={ap_ssid}"])
            if rc != 0:
                self.ui_queue.put(("wifi_done", (False, f"连接 {ap_ssid} 失败：{out.strip()}")))
                return

            self.ui_queue.put(("wifi_log", f"正在连接 {ap_ssid}，等待设备 192.168.4.1 响应..."))
            ready = False
            for _ in range(20):
                try:
                    st = http_get_json("http://192.168.4.1/status.json", timeout=1.5)
                    self.ui_queue.put(("wifi_log", f"设备已响应！eye={st.get('eye')} mode={st.get('mode')}"))
                    ready = True
                    break
                except Exception:
                    time.sleep(1.0)
            if not ready:
                self.ui_queue.put(("wifi_done", (False, f"连上 {ap_ssid} 超时，请确认电脑靠近设备并关闭手机自动抢连该热点。")))
                return

            self.ui_queue.put(("wifi_log", f"正在写入 Wi-Fi（SSID={home_ssid}，密码已隐藏）..."))
            code, resp = http_post_form("http://192.168.4.1/wifi", {"ssid": home_ssid, "password": home_pass})
            if code != 200:
                self.ui_queue.put(("wifi_done", (False, f"设备拒绝配网（HTTP {code}）：{resp[:120]}")))
                return

            self.ui_queue.put(("wifi_log", "配网信息已保存！设备正在重启连网。"))
            self.ui_queue.put(("wifi_done", (True, "已成功把 Wi-Fi 写入设备！正在自动切回你原本的网络，稍等 5~10 秒即可打开网页后台。")))
        except Exception as exc:
            self.ui_queue.put(("wifi_done", (False, f"自动配网出错：{exc}")))
        finally:
            if temp_xml and os.path.exists(temp_xml):
                try:
                    os.remove(temp_xml)
                except OSError:
                    pass
            if added_profile:
                try:
                    run_netsh(["wlan", "delete", "profile", f"name={ap_ssid}"])
                except Exception:
                    pass
            if prev_ssid and prev_ssid != ap_ssid:
                try:
                    time.sleep(1.0)
                    run_netsh(["wlan", "connect", f"name={prev_ssid}"])
                    self.ui_queue.put(("wifi_log", f"已尝试切回原 Wi-Fi：{prev_ssid}"))
                except Exception:
                    pass

    def _check_lan_status(self):
        base = self.lan_target_var.get().strip().rstrip("/")
        def work():
            try:
                st = http_get_json(f"{base}/status.json", timeout=4.0)
                eye = "左眼" if st.get("eye") == 0 else ("右眼" if st.get("eye") == 1 else str(st.get("eye")))
                self.ui_queue.put(("wifi_log", f"[在线] {base} -> {eye} | mode={st.get('mode')} | ip={st.get('ip')} | rssi={st.get('rssi')} | sync={st.get('sync_mode')}"))
            except Exception as exc:
                self.ui_queue.put(("wifi_log", f"[连不上] {base} -> {exc}（若插着 S3 接收棒，Web 后台会自动关闭）"))
        threading.Thread(target=work, daemon=True).start()

    def _send_wifi_direct(self):
        base = self.lan_target_var.get().strip().rstrip("/")
        home_ssid = self.home_ssid_var.get().strip()
        home_pass = self.home_pass_var.get()
        if not home_ssid:
            messagebox.showwarning("缺少 Wi-Fi 名称", "请在上方输入你家的 2.4GHz Wi-Fi 名称。")
            return
        def work():
            try:
                code, _ = http_post_form(f"{base}/wifi", {"ssid": home_ssid, "password": home_pass})
                self.ui_queue.put(("wifi_log", f"[POST /wifi] {base} 返回 HTTP {code}（SSID={home_ssid}，密码已隐藏）"))
            except Exception as exc:
                self.ui_queue.put(("wifi_log", f"[下发失败] {base} -> {exc}"))
        threading.Thread(target=work, daemon=True).start()

    def _browse_apk(self):
        p = filedialog.askopenfilename(
            title="选择 Quest 桥接软件 .apk 文件",
            filetypes=[("Android 安装包", "*.apk"), ("所有文件", "*.*")],
        )
        if p:
            self.apk_var.set(p)

    def _run_adb(self, args, timeout=60):
        adb = find_adb()
        if not adb:
            raise FileNotFoundError("未找到内置 adb.exe，请下载全合一版 EXE。")
        proc = subprocess.run(
            [adb, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode, out

    def _check_adb_devices(self):
        if self.adb_busy:
            return
        self.adb_busy = True
        self.adb_status_var.set("正在检测 Quest 2 连接...")
        def work():
            try:
                rc, out = self._run_adb(["devices"], timeout=20)
                self.ui_queue.put(("adb_log", f"$ adb devices\n{out}"))
                lines = [l.strip() for l in out.splitlines() if l.strip() and not l.startswith("List of devices") and not l.startswith("*")]
                if any("\tdevice" in l for l in lines):
                    devs = [l.split()[0] for l in lines if "\tdevice" in l]
                    self.ui_queue.put(("adb_done", (True, f"已检测到已授权设备：{', '.join(devs)}，可以直接点「一键安装到 Quest 2」！", False)))
                elif any("unauthorized" in l for l in lines):
                    self.ui_queue.put(("adb_done", (False, translate_adb_error("unauthorized"), True)))
                elif any("offline" in l for l in lines):
                    self.ui_queue.put(("adb_done", (False, translate_adb_error("offline"), True)))
                else:
                    self.ui_queue.put(("adb_done", (False, translate_adb_error("no devices"), False)))
            except Exception as exc:
                self.ui_queue.put(("adb_done", (False, f"检测失败：{exc}", True)))
        threading.Thread(target=work, daemon=True).start()

    def _start_install_apk(self):
        if self.adb_busy:
            return
        apk_path = self.apk_var.get().strip()
        if not apk_path or not Path(apk_path).exists():
            messagebox.showwarning("缺少 APK", "未找到 APK 文件，请点「手动选择 .apk」或使用内置版 EXE。")
            return
        self.adb_busy = True
        self.install_apk_btn.configure(state="disabled")
        self.adb_status_var.set("正在安装桥接软件到 Quest 2，请稍候...")
        launch_after = self.launch_after_var.get()
        def work():
            try:
                self.ui_queue.put(("adb_log", f"\n=== 开始安装：{Path(apk_path).name} ==="))
                rc, out = self._run_adb(["install", "-r", apk_path], timeout=90)
                self.ui_queue.put(("adb_log", out))
                if rc != 0 or "Success" not in out:
                    self.ui_queue.put(("adb_done", (False, translate_adb_error(out), True)))
                    return
                if launch_after:
                    rc2, out2 = self._run_adb(["shell", "am", "start", "-n", QUEST_MAIN_ACTIVITY], timeout=20)
                    self.ui_queue.put(("adb_log", f"[自动启动] rc={rc2} {out2}"))
                msg = "安装成功！已在 Quest 2 未知来源中就绪" + ("，并已尝试自动打开！" if launch_after else "。")
                self.ui_queue.put(("adb_done", (True, msg, True)))
            except Exception as exc:
                self.ui_queue.put(("adb_done", (False, f"安装出错：{exc}", True)))
        threading.Thread(target=work, daemon=True).start()

    def _uninstall_old_apk(self):
        if self.adb_busy:
            return
        self.adb_busy = True
        self.adb_status_var.set("正在卸载旧版桥接软件...")
        def work():
            try:
                rc, out = self._run_adb(["uninstall", QUEST_APK_PACKAGE], timeout=30)
                self.ui_queue.put(("adb_log", f"$ adb uninstall {QUEST_APK_PACKAGE}\n{out}"))
                if rc == 0:
                    self.ui_queue.put(("adb_done", (True, "旧版已卸载，现在可以重新点「一键安装到 Quest 2」。", False)))
                else:
                    self.ui_queue.put(("adb_done", (False, f"未卸载（可能原本没装）：{out}", False)))
            except Exception as exc:
                self.ui_queue.put(("adb_done", (False, f"卸载出错：{exc}", True)))
        threading.Thread(target=work, daemon=True).start()

    def _reboot_device(self):
        base = self.lan_target_var.get().strip().rstrip("/")
        def work():
            try:
                code, _ = http_post_form(f"{base}/reboot", {})
                self.ui_queue.put(("wifi_log", f"[已重启] {base} HTTP {code}"))
            except Exception as exc:
                self.ui_queue.put(("wifi_log", f"[重启失败] {base} -> {exc}"))
        threading.Thread(target=work, daemon=True).start()


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    CympleFlasherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
