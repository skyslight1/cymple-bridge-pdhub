# Capture clean, sanitized screenshots of our own cymple_flasher GUI using exact live widget bounds.
import os, sys, time, ctypes
import tkinter as tk
from tkinter import ttk
from PIL import ImageDraw, ImageFont, ImageGrab

from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "flash_tool"))
import cymple_flasher as cf

OUT_DIR = str(REPO_ROOT / "docs" / "images")
os.makedirs(OUT_DIR, exist_ok=True)
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"

def fnt(sz): return ImageFont.truetype(FONT_BOLD, sz)

def num_circle(draw, cx, cy, num, r=15, bg="#dc2626"):
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg, outline="#ffffff", width=3)
    t = str(num)
    f = fnt(int(r * 1.15))
    bb = draw.textbbox((0, 0), t, font=f)
    draw.text((cx - (bb[2] - bb[0]) / 2, cy - (bb[3] - bb[1]) / 2 - 2), t, fill="#ffffff", font=f)

def callout_box(draw, x, y, text, bg="#dc2626"):
    f = fnt(14)
    bb = draw.textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    draw.rounded_rectangle((x, y, x + tw + 16, y + th + 10), radius=7, fill=bg, outline="#ffffff", width=2)
    draw.text((x + 8, y + 3), text, fill="#ffffff", font=f)

def grab_with_origin(root):
    root.update_idletasks()
    root.update()
    root.lift()
    root.attributes("-topmost", True)
    root.update()
    time.sleep(0.25)
    ox = root.winfo_rootx() - 2
    oy = root.winfo_rooty() - 30
    w = root.winfo_width() + 4
    h = root.winfo_height() + 32
    img = ImageGrab.grab(bbox=(ox, oy, ox + w, oy + h))
    return img, ox, oy

def rel_box(widget, ox, oy, pad=2):
    x1 = widget.winfo_rootx() - ox - pad
    y1 = widget.winfo_rooty() - oy - pad
    x2 = x1 + widget.winfo_width() + pad * 2
    y2 = y1 + widget.winfo_height() + pad * 2
    return (x1, y1, x2, y2)

def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    app = cf.CympleFlasherApp(root)
    root.geometry("860x720")

    # Show clean "ready" badge just like the real packaged EXE
    for child in root.winfo_children()[0].winfo_children():
        if isinstance(child, ttk.Label) and "esptool" in str(child.cget("text")):
            child.configure(text="刷机内核已就绪", foreground="#1b7a3d")

    # Use clean placeholder values (NO real SSID, NO personal paths!)
    app.port_map = {"COM5  —  USB-SERIAL CH340 (示例)": "COM5"}
    app.port_combo["values"] = ["COM5  —  USB-SERIAL CH340 (示例)"]
    app.port_var.set("COM5  —  USB-SERIAL CH340 (示例)")
    app.bin_var.set("left-esp32cam-merged-0x0.bin（已内置）")
    app.status_var.set("已自动匹配 左眼 ESP32-CAM 整包固件")
    app._append_log(app.flash_log, "=== 等待点击「一键刷写固件」===")
    app._append_log(app.flash_log, "提示：烧录地址已固定为 0x0，会自动检测并阻止误刷 OTA 小包。")

    # Grab Tab 1: Flash
    img1, ox, oy = grab_with_origin(root)
    d1 = ImageDraw.Draw(img1)
    lf_list = [w for w in app.tab_flash.winfo_children() if isinstance(w, ttk.LabelFrame)]
    # lf_list: [board_box, port_box, bin_box, log_box]
    b_board = rel_box(lf_list[0], ox, oy, pad=1)
    b_port  = rel_box(lf_list[1], ox, oy, pad=1)
    b_bin   = rel_box(lf_list[2], ox, oy, pad=1)
    b_btn   = rel_box(app.flash_btn, ox, oy, pad=3)

    d1.rounded_rectangle(b_board, radius=6, outline="#dc2626", width=3)
    num_circle(d1, b_board[0] + 2, b_board[1] + 2, 1)
    callout_box(d1, b_board[2] - 145, b_board[1] - 14, "① 选要刷的板子", "#dc2626")

    d1.rounded_rectangle(b_port, radius=6, outline="#ea580c", width=3)
    num_circle(d1, b_port[0] + 2, b_port[1] + 2, 2, bg="#ea580c")
    callout_box(d1, b_port[2] - 175, b_port[1] - 14, "② 刷新并选 COM 口", "#ea580c")

    d1.rounded_rectangle(b_bin, radius=6, outline="#2563eb", width=3)
    num_circle(d1, b_bin[0] + 2, b_bin[1] + 2, 3, bg="#2563eb")
    callout_box(d1, b_bin[2] - 215, b_bin[1] - 14, "③ 默认已匹配 0x0 整包", "#2563eb")

    d1.rounded_rectangle(b_btn, radius=6, outline="#16a34a", width=3)
    num_circle(d1, b_btn[0], b_btn[1], 4, bg="#16a34a")
    callout_box(d1, b_btn[2] - 4, b_btn[1] - 32, "④ 点此一键刷写，看进度条到 100%", "#16a34a")

    p1 = os.path.join(OUT_DIR, "guide_04_flash_gui.png")
    img1.save(p1, format="PNG", optimize=True)
    print("SAVED:", p1, img1.size, os.path.getsize(p1), "B")

    # Switch to Tab 2: Wi-Fi
    for w in app.tab_wifi.winfo_children():
        if isinstance(w, ttk.Label):
            w.configure(wraplength=780)
    app.setup_ap_var.set("Cymple-Setup-left-XXXX（示例）")
    app.ap_combo["values"] = ["Cymple-Setup-left-XXXX（示例）", "Cymple-Setup-right-XXXX（示例）"]
    app.home_ssid_var.set("MyHome_WiFi_2.4G（填你家2.4G名）")
    app.home_pass_var.set("12345678")
    app.wifi_status_var.set("找到 2 个配网热点，点按钮一键配网")
    app._append_log(app.wifi_log, "[提示] 日志全程隐藏 Wi-Fi 密码，配网完成后自动切回原本的 Wi-Fi。")
    nb = [w for w in root.winfo_children() if isinstance(w, ttk.Notebook)][0]
    nb.select(1)

    img2, ox2, oy2 = grab_with_origin(root)
    d2 = ImageDraw.Draw(img2)
    wlf = [w for w in app.tab_wifi.winfo_children() if isinstance(w, ttk.LabelFrame)]
    b_ap  = rel_box(wlf[0], ox2, oy2, pad=1)
    b_wbtn = rel_box(app.auto_wifi_btn, ox2, oy2, pad=3)

    d2.rounded_rectangle(b_ap, radius=6, outline="#dc2626", width=3)
    num_circle(d2, b_ap[0] + 2, b_ap[1] + 2, 1)
    callout_box(d2, b_ap[2] - 285, b_ap[1] - 14, "① 先拔 S3 等 15 秒 → 扫热点 → 填 2.4G", "#dc2626")

    d2.rounded_rectangle(b_wbtn, radius=6, outline="#16a34a", width=3)
    num_circle(d2, b_wbtn[0], b_wbtn[1], 2, bg="#16a34a")
    callout_box(d2, b_ap[2] - 185, b_wbtn[1] + 8, "② 自动写入并切回原网", "#16a34a")

    b_lan = rel_box(wlf[1], ox2, oy2, pad=1)
    d2.rounded_rectangle(b_lan, radius=6, outline="#2563eb", width=3)
    num_circle(d2, b_lan[0] + 2, b_lan[1] + 2, 3, bg="#2563eb")
    callout_box(d2, b_lan[2] - 230, b_lan[1] - 14, "③ 配完点此查状态/开后台", "#2563eb")

    p2 = os.path.join(OUT_DIR, "guide_05_wifi_gui.png")
    img2.save(p2, format="PNG", optimize=True)
    print("SAVED:", p2, img2.size, os.path.getsize(p2), "B")

    root.destroy()

if __name__ == "__main__":
    main()
