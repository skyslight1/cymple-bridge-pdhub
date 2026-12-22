# Generate crisp, original, Feishu-style annotated Chinese tutorial images for BEGINNER_GUIDE.md
# Zero personal metadata, zero third-party copied images.
import os
from PIL import Image, ImageDraw, ImageFont

from pathlib import Path
OUT_DIR = str(Path(__file__).resolve().parents[2] / "docs" / "images")
os.makedirs(OUT_DIR, exist_ok=True)

FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_MONO = r"C:\Windows\Fonts\consola.ttf" if os.path.exists(r"C:\Windows\Fonts\consola.ttf") else FONT_REG

def fnt(size, bold=False, mono=False):
    path = FONT_MONO if mono else (FONT_BOLD if bold else FONT_REG)
    return ImageFont.truetype(path, size)

def rrect(draw, box, r=14, fill="#ffffff", outline=None, width=2):
    draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)

def badge(draw, x, y, text, bg="#ef4444", fg="#ffffff", size=20):
    f = fnt(size, bold=True)
    bbox = draw.textbbox((0, 0), text, font=f)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 14, 7
    rrect(draw, (x, y, x + tw + pad_x * 2, y + th + pad_y * 2), r=16, fill=bg)
    draw.text((x + pad_x, y + pad_y - 2), text, fill=fg, font=f)
    return x + tw + pad_x * 2, y + th + pad_y * 2

def num_circle(draw, cx, cy, num, r=18, bg="#dc2626", fg="#ffffff"):
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg, outline="#ffffff", width=3)
    f = fnt(int(r * 1.1), bold=True)
    t = str(num)
    bbox = draw.textbbox((0, 0), t, font=f)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((cx - tw / 2, cy - th / 2 - 2), t, fill=fg, font=f)

def arrow(draw, p1, p2, color="#dc2626", width=5, head=15):
    import math
    draw.line([p1, p2], fill=color, width=width)
    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    left = (p2[0] - head * math.cos(ang - 0.5), p2[1] - head * math.sin(ang - 0.5))
    right = (p2[0] - head * math.cos(ang + 0.5), p2[1] - head * math.sin(ang + 0.5))
    draw.polygon([p2, left, right], fill=color)

def text_wrap(draw, x, y, text, font, fill="#1f2937", max_w=300, line_h=28):
    cur_y = y
    for para in text.split("\n"):
        line = ""
        for ch in para:
            test = line + ch
            if draw.textbbox((0, 0), test, font=font)[2] > max_w and line:
                draw.text((x, cur_y), line, fill=fill, font=font)
                cur_y += line_h
                line = ch
            else:
                line = test
        if line:
            draw.text((x, cur_y), line, fill=fill, font=font)
            cur_y += line_h
    return cur_y

def save_clean(img, name):
    p = os.path.join(OUT_DIR, name)
    img.save(p, format="PNG", optimize=True)
    print("SAVED:", p, img.size, os.path.getsize(p), "B")

# -------------------------------------------------------------------------
# 1. guide_01_architecture.png — 一张图看懂怎么连（含验证状态）
# -------------------------------------------------------------------------
def make_arch():
    W, H = 1440, 760
    img = Image.new("RGB", (W, H), "#f8fafc")
    d = ImageDraw.Draw(img)

    # Header bar
    d.rectangle((0, 0, W, 92), fill="#0f172a")
    d.text((40, 24), "一张图看懂：整个眼追系统怎么连（零基础版）", fill="#ffffff", font=fnt(30, bold=True))
    badge(d, 1080, 26, "电脑上不用跑脚本！", bg="#16a34a", size=20)

    # Main verified card background
    rrect(d, (32, 118, W - 32, 470), r=18, fill="#ffffff", outline="#86efac", width=3)
    badge(d, 56, 134, "推荐路线 · [已实机验证通过]（实测左 ~46.9 FPS / 右 ~40.2 FPS）", bg="#15803d", size=19)

    # Node 1: Eyes
    rrect(d, (56, 204, 290, 320), r=14, fill="#eff6ff", outline="#3b82f6", width=3)
    d.text((78, 222), "左眼 ESP32-CAM", fill="#1e3a8a", font=fnt(22, bold=True))
    d.text((78, 260), "刷：左眼整包 (0x0)", fill="#334155", font=fnt(17))
    d.text((78, 286), "5V 供电即可", fill="#64748b", font=fnt(16))

    rrect(d, (56, 336, 290, 450), r=14, fill="#eff6ff", outline="#3b82f6", width=3)
    d.text((78, 354), "右眼 ESP32-CAM", fill="#1e3a8a", font=fnt(22, bold=True))
    d.text((78, 392), "刷：右眼整包 (0x0)", fill="#334155", font=fnt(17))
    d.text((78, 418), "5V 供电即可", fill="#64748b", font=fnt(16))

    # Wireless arrows to S3
    arrow(d, (295, 262), (425, 315), color="#ea580c", width=5)
    arrow(d, (295, 392), (425, 340), color="#ea580c", width=5)
    d.text((302, 232), "ESP-NOW", fill="#c2410c", font=fnt(17, bold=True))
    d.text((300, 408), "无线直连", fill="#c2410c", font=fnt(17, bold=True))

    # Node 2: S3 Super Mini
    rrect(d, (430, 240, 680, 415), r=14, fill="#fff7ed", outline="#f97316", width=3)
    d.text((456, 258), "ESP32-S3", fill="#9a3412", font=fnt(24, bold=True))
    d.text((456, 290), "Super Mini 接收棒", fill="#9a3412", font=fnt(20, bold=True))
    d.text((456, 332), "刷：接收棒整包 (0x0)", fill="#334155", font=fnt(17))
    d.text((456, 362), "不需要路由器！", fill="#16a34a", font=fnt(17, bold=True))

    # USB arrow to Quest 2
    arrow(d, (685, 328), (795, 328), color="#2563eb", width=6)
    d.text((692, 286), "Type-C", fill="#1d4ed8", font=fnt(17, bold=True))
    d.text((690, 342), "数据线", fill="#1d4ed8", font=fnt(17, bold=True))

    # Node 3: Quest 2
    rrect(d, (800, 232, 1055, 422), r=14, fill="#f5f3ff", outline="#7c3aed", width=3)
    d.text((838, 252), "Meta Quest 2", fill="#4c1d95", font=fnt(24, bold=True))
    d.text((826, 296), "装：桥接软件 APK", fill="#334155", font=fnt(17, bold=True))
    d.text((826, 328), "点「开始」全点允许", fill="#334155", font=fnt(17))
    d.text((826, 364), "连家里 5GHz Wi-Fi", fill="#6d28d9", font=fnt(17, bold=True))

    # Wi-Fi arrow to PC
    arrow(d, (1060, 328), (1168, 328), color="#16a34a", width=6)
    d.text((1066, 286), "5GHz", fill="#15803d", font=fnt(17, bold=True))
    d.text((1066, 342), "Wi-Fi", fill="#15803d", font=fnt(17, bold=True))

    # Node 4: PC
    rrect(d, (1170, 240, 1396, 415), r=14, fill="#ecfdf5", outline="#10b981", width=3)
    d.text((1192, 260), "你的 Windows 电脑", fill="#065f46", font=fnt(20, bold=True))
    d.text((1192, 304), "直接打开", fill="#334155", font=fnt(18))
    d.text((1192, 334), "appCymple", fill="#047857", font=fnt(23, bold=True, mono=True))
    d.text((1192, 372), "零额外脚本！", fill="#16a34a", font=fnt(16, bold=True))

    # Bottom row: 2 side-by-side cards (Wi-Fi fallback & Unverified PCB warning)
    rrect(d, (32, 496, 704, 728), r=16, fill="#fefce8", outline="#eab308", width=3)
    badge(d, 56, 514, "想调亮度 / 无线升级？ · [已实机验证]", bg="#ca8a04", size=18)
    text_wrap(
        d, 56, 568,
        "1. 把 ESP32-S3 接收棒拔掉或断电，等 5~15 秒。\n"
        "2. 左右眼会自动切回「2.4GHz Wi-Fi 模式」，打开网页后台：\n"
        "    左眼：http://cymple-left.local/    右眼：http://cymple-right.local/\n"
        "3. 用「一键刷机配网工具」的【2. 一键无线配网】自动填好 Wi-Fi。\n"
        "    注意：插着 S3 时网页后台会关闭（为了最低延迟）。",
        fnt(18), fill="#422006", max_w=620, line_h=30
    )

    rrect(d, (736, 496, W - 32, 728), r=16, fill="#fef2f2", outline="#ef4444", width=3)
    badge(d, 760, 514, "新手先别急着做 · [未实物验证 / 开发中]", bg="#dc2626", size=18)
    text_wrap(
        d, 760, 568,
        "• PD Hub v0.4 RC1 电路板（hardware/）：\n"
        "   仅通过软件 DRC 0/0/0 检查，还没打样焊接上电测过！\n"
        "• v0.4 3D 打印散热外壳（enclosure/）：\n"
        "   仅通过 STL 网格检查，还没实物打印试装！\n"
        "• Quest 2 边充边用（FUSB302）& 全追 SPI 转发固件：开发中（WIP）。",
        fnt(18), fill="#7f1d1d", max_w=620, line_h=30
    )

    save_clean(img, "guide_01_architecture.png")

# -------------------------------------------------------------------------
# 2. guide_02_wiring_boot.png — 接线与进入下载模式速查图
# -------------------------------------------------------------------------
def make_wiring():
    W, H = 1440, 680
    img = Image.new("RGB", (W, H), "#f8fafc")
    d = ImageDraw.Draw(img)

    d.rectangle((0, 0, W, 92), fill="#0f172a")
    d.text((40, 24), "新手接线与进入下载模式速查图（刷机必看）", fill="#ffffff", font=fnt(30, bold=True))
    badge(d, 1086, 26, "全篇重点：地址填 0x0", bg="#dc2626", size=20)

    # Card 1: ESP32-CAM
    rrect(d, (32, 120, 480, 646), r=16, fill="#ffffff", outline="#3b82f6", width=3)
    badge(d, 56, 140, "左眼 / 右眼：ESP32-CAM", bg="#2563eb", size=20)

    # Mock board diagram
    rrect(d, (88, 210, 250, 395), r=10, fill="#1e293b", outline="#475569", width=3)
    d.text((112, 224), "ESP32-CAM", fill="#e2e8f0", font=fnt(17, bold=True))
    d.ellipse((134, 262, 204, 332), fill="#334155", outline="#94a3b8", width=4)
    d.ellipse((152, 280, 186, 314), fill="#0f172a")
    d.text((116, 352), "IO0", fill="#fbbf24", font=fnt(17, bold=True))
    d.text((178, 352), "GND", fill="#93c5fd", font=fnt(17, bold=True))
    # Jumper line IO0 <-> GND
    d.ellipse((124, 376, 138, 390), fill="#fbbf24")
    d.ellipse((190, 376, 204, 390), fill="#93c5fd")
    d.line([(131, 383), (131, 412), (197, 412), (197, 383)], fill="#ef4444", width=5)
    d.text((266, 258), "有 MB 下载底板：", fill="#0f172a", font=fnt(18, bold=True))
    d.text((266, 288), "直接插紧即用，", fill="#334155", font=fnt(17))
    d.text((266, 316), "不用手接短接线！", fill="#16a34a", font=fnt(17, bold=True))
    arrow(d, (262, 392), (206, 408), color="#dc2626", width=4)
    d.text((268, 378), "手动接线才需短接", fill="#dc2626", font=fnt(16, bold=True))
    d.text((268, 402), "刷完务必拔掉！", fill="#dc2626", font=fnt(16, bold=True))

    rrect(d, (54, 448, 456, 622), r=12, fill="#fef2f2", outline="#fca5a5", width=2)
    text_wrap(
        d, 72, 466,
        "[注意] 刷机防坑提醒：\n"
        "• 接过 GPIO2 同步线？刷机前先断开！\n"
        "• 刷完后拔掉 IO0 短接线并断电重上电\n"
        "• 立刻贴纸写上「左眼」「右眼」别混了！",
        fnt(18), fill="#7f1d1d", max_w=368, line_h=34
    )

    # Card 2: ESP32-S3 Super Mini
    rrect(d, (504, 120, 952, 646), r=16, fill="#ffffff", outline="#f97316", width=3)
    badge(d, 528, 140, "接收棒：ESP32-S3 Super Mini", bg="#ea580c", size=20)

    rrect(d, (578, 210, 724, 398), r=10, fill="#1e293b", outline="#475569", width=3)
    rrect(d, (620, 198, 682, 224), r=5, fill="#cbd5e1", outline="#64748b", width=2)
    d.text((627, 200), "USB", fill="#0f172a", font=fnt(13, bold=True))
    d.text((598, 240), "ESP32-S3", fill="#f8fafc", font=fnt(18, bold=True))
    rrect(d, (598, 294, 644, 332), r=6, fill="#dc2626", outline="#ffffff", width=2)
    d.text((604, 304), "BOOT", fill="#ffffff", font=fnt(12, bold=True))
    rrect(d, (658, 294, 704, 332), r=6, fill="#475569", outline="#ffffff", width=2)
    d.text((667, 304), "RST", fill="#ffffff", font=fnt(12, bold=True))

    num_circle(d, 548, 312, 1, r=16)
    arrow(d, (566, 312), (596, 312), color="#dc2626", width=4)
    num_circle(d, 748, 210, 2, r=16)
    arrow(d, (730, 210), (686, 210), color="#2563eb", width=4)
    d.text((768, 198), "再插 USB", fill="#1d4ed8", font=fnt(18, bold=True))
    d.text((740, 270), "① 先按住 BOOT", fill="#dc2626", font=fnt(18, bold=True))
    d.text((740, 304), "② 保持按住插电脑", fill="#1d4ed8", font=fnt(18, bold=True))
    d.text((740, 338), "③ 等 1 秒松手", fill="#15803d", font=fnt(18, bold=True))
    d.text((740, 372), "④ 点工具「一键刷写」", fill="#0f172a", font=fnt(18, bold=True))

    rrect(d, (526, 448, 928, 622), r=12, fill="#fff7ed", outline="#fdba74", width=2)
    text_wrap(
        d, 544, 466,
        "[提示] 为什么刷不上 / 找不到串口？\n"
        "• 必须用能传数据的 Type-C 线！\n"
        "• 刷完后拔插一次 USB（或按 RST 键）\n"
        "  才会进入正常工作模式！",
        fnt(18), fill="#7c2d12", max_w=368, line_h=34
    )

    # Card 3: Optional GPIO2 sync
    rrect(d, (976, 120, W - 32, 646), r=16, fill="#ffffff", outline="#64748b", width=3)
    badge(d, 1000, 140, "可选进阶：双眼同步线（可不接）", bg="#475569", size=19)

    rrect(d, (1006, 224, 1134, 344), r=10, fill="#eff6ff", outline="#3b82f6", width=3)
    d.text((1030, 240), "左眼", fill="#1e3a8a", font=fnt(22, bold=True))
    d.text((1020, 278), "GPIO2", fill="#0f172a", font=fnt(19, bold=True, mono=True))
    d.text((1020, 308), "GND", fill="#334155", font=fnt(18, mono=True))

    rrect(d, (1250, 224, 1378, 344), r=10, fill="#eff6ff", outline="#3b82f6", width=3)
    d.text((1274, 240), "右眼", fill="#1e3a8a", font=fnt(22, bold=True))
    d.text((1264, 278), "GPIO2", fill="#0f172a", font=fnt(19, bold=True, mono=True))
    d.text((1264, 308), "GND", fill="#334155", font=fnt(18, mono=True))

    # Resistor on GPIO2
    d.line([(1134, 288), (1162, 288)], fill="#dc2626", width=4)
    rrect(d, (1162, 274, 1222, 302), r=5, fill="#fde68a", outline="#b45309", width=2)
    d.text((1168, 279), "330Ω~1k", fill="#78350f", font=fnt(12, bold=True))
    d.line([(1222, 288), (1250, 288)], fill="#dc2626", width=4)
    # GND line
    d.line([(1134, 318), (1250, 318)], fill="#1e293b", width=4)
    d.text((1154, 326), "共地 GND", fill="#334155", font=fnt(16, bold=True))

    rrect(d, (1000, 448, W - 56, 622), r=12, fill="#fefce8", outline="#fde047", width=2)
    text_wrap(
        d, 1018, 466,
        "[状态] 验证情况说明：\n"
        "• 不接这根线也能自动无线同步（方案 A）\n"
        "• 接了这根线优先硬件脉冲（方案 B）\n"
        "• 双板硬件锁相精度尚未做最终示波器验收\n"
        "• 记住：串口刷机前一定要先拔掉！",
        fnt(17), fill="#713f12", max_w=368, line_h=30
    )

    save_clean(img, "guide_02_wiring_boot.png")

# -------------------------------------------------------------------------
# 3. guide_03_quest_daily.png — 装 App + 日常 4 步开用图解
# -------------------------------------------------------------------------
def make_daily():
    W, H = 1440, 620
    img = Image.new("RGB", (W, H), "#f8fafc")
    d = ImageDraw.Draw(img)

    d.rectangle((0, 0, W, 92), fill="#0f172a")
    d.text((40, 24), "刷好固件后：日常开用只需这 4 步！", fill="#ffffff", font=fnt(30, bold=True))
    badge(d, 1044, 26, "全程不用开电脑黑框脚本", bg="#16a34a", size=20)

    steps = [
        ("连对 Wi-Fi", "#7c3aed", "#f5f3ff",
         "• 电脑连路由器\n• Quest 2 连同一个路由器\n  的 5GHz Wi-Fi！\n• 别连 2.4GHz（容易卡）"),
        ("把 S3 插进 Quest", "#ea580c", "#fff7ed",
         "• 用能传数据的 Type-C 线\n• 把刷好的 ESP32-S3\n  插到 Quest 2 接口上\n• 记得别用纯充电线"),
        ("打开 Quest 桥接 App", "#2563eb", "#eff6ff",
         "• 应用库右上角选「未知来源」\n• 打开 Cymple Quest USB 中继桥\n• 保持勾选 ESP-NOW 直连\n• 点「开始」，弹窗全点「允许」"),
        ("打开电脑 appCymple", "#16a34a", "#ecfdf5",
         "• 左右眼通电等 3~5 秒\n• App 底部变成 STREAMING\n  ESPNOW_S3_RELAY\n• 直接打开 appCymple 看图！"),
    ]

    cw, gap = 316, 30
    x0 = 40
    for i, (title, color, bg, body) in enumerate(steps):
        x = x0 + i * (cw + gap)
        rrect(d, (x, 128, x + cw, 408), r=16, fill=bg, outline=color, width=3)
        num_circle(d, x + 36, 168, i + 1, r=20, bg=color)
        d.text((x + 68, 152), title, fill=color, font=fnt(21, bold=True))
        text_wrap(d, x + 24, 212, body, fnt(18), fill="#1e293b", max_w=cw - 44, line_h=38)
        if i < 3:
            arrow(d, (x + cw + 4, 268), (x + cw + gap - 4, 268), color="#dc2626", width=5, head=12)

    # Bottom switch logic card (Feishu-style visual contrast!)
    rrect(d, (40, 442, W - 40, 588), r=16, fill="#0f172a", outline="#334155", width=2)
    d.text((70, 462), "记住这个超好用开关逻辑（经常有人问「为什么网页后台打不开？」）：", fill="#fde047", font=fnt(21, bold=True))
    rrect(d, (70, 504, 680, 566), r=10, fill="#1e293b", outline="#f97316", width=2)
    d.text((92, 520), "S3 接收棒插着  =  极速直连模式（为了不卡，自动关掉网页后台）", fill="#fdba74", font=fnt(18, bold=True))
    rrect(d, (720, 504, W - 70, 566), r=10, fill="#1e293b", outline="#22c55e", width=2)
    d.text((742, 520), "S3 拔掉/断电等 5 秒  =  自动切回 Wi-Fi 模式，网页后台自动打开！", fill="#86efac", font=fnt(18, bold=True))

    save_clean(img, "guide_03_quest_daily.png")

if __name__ == "__main__":
    make_arch()
    make_wiring()
    make_daily()
