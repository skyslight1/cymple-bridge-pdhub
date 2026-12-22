# 项目全貌与资产清单

本仓库整合自 2026-12-03 ～ 2026-12-22 期间完成的全部可开源成果，按功能收敛为可直接初始化 Git 并发布的单一仓库。

## 一、演进时间线

### 阶段 1：Wi-Fi 低延迟优化、无线 OTA、双眼同步与亮度对齐（2026-12-03）
- 最初基于上游 `Project_Cymple` 的 `esp32-cam` 固件做了 9 个文件的优化补丁（现归档至 [`archive/esp-optimized-patch/`](../archive/esp-optimized-patch/)）。
- 随后将无线调试、双核解耦（Core 1 跑 `cameraTask` 与 `mgmtTask`）、原生 lwIP UDP 套接字、动态发包节流（120–800 µs）、`min_spiffs` 双 OTA 分区（Web `/ota` + ArduinoOTA 3232）、Web 控制台（`/status.json`、`/logs`、`/snapshot.jpg`、`/camera`、`/reboot`）、原版 Cymple 亮度/纯灰度参数对齐以及双眼同步（`GPIO2` 硬件脉冲优先 / ESP-NOW 广播回退）全部整合进 `firmware/common/`。
- **实机验证**：双目 Web OTA 更新成功（左眼 6.41s / 右眼 7.55s），左眼均亮从 `109.36` 降至 `19.22`（色度差 `9.32 → 0.0`），右眼均亮从 `103.72` 降至 `15.81`（色度差 `12.75 → 0.0`）。

### 阶段 2：ESP-NOW v2.0 直连 → ESP32-S3 Super Mini → Quest 2 桥接（2026-12-17）
- 为进一步降低延迟并摆脱路由器负载，引入 **ESP-NOW v2.0（信道 1，单片 ≤1404B，含 `"CEN2"` + 12B Cymple V2 头 + ≤1388B JPEG）** 直连到 **ESP32-S3 Super Mini**（TinyUSB CDC OTG）。
- 实现三模自动优先级：`CH347 SPI (3s 探测)` → `ESP-NOW Direct S3 (2.5s 探测)` → `Wi-Fi UDP + Web OTA`。
- 同步更新 Android Quest APK（新增 `EspNowUsbTransport`、`EspNowUsbFramer`、`CympleUdpRelay`）与 PC 可选联调脚本 `pc/s3_usb_to_cymple.py`。
- **实机验证**：跑通 `ESP32-CAM (ESP-NOW 11G 12M) → S3 Super Mini → Quest 2 OTG → 5GHz Wi-Fi → PC appCymple` 全链路出图；实测双目约左 46.9 FPS / 右 40.2 FPS（~441 KB/s，占 S3 USB FS 实用上限约一半，`usbDrops=0`）。

### 阶段 3：CympleFaceTracking + SmolSlime PD Hub `v0.4 RC1` PCB（2026-12-22）
- 目标：把 `ESP32-S3 Super Mini` 与 10 点 SmolSlime 全追接收器 `ProMicro nRF52840` 整合到同一块紧凑主板（SPI 互联预留），并提供适合 **Meta Quest 2** 的 `5V/3A` PD 边充边用供电与两路独立受控 5V 输出。
- 采用现成模块降本：`13×10 mm` PD 诱骗器（跳线设 `12V` 或 `15V`）+ `1 × CR3520` 固定 5V 降压（支持风扇感性负载，自带顺 Y 轴铝鳍片）+ `FUSB302BMPX`（`PR_SWAP`）+ 背靠背 P-MOS（`AO4407A`）。
- EasyEDA Pro `4.1.128` 工程：`86.0 × 62.0 mm` 四层单面贴片板（51 颗器件），正交双 2.4 GHz 天线四层全挖空，已完成独立审查 B1–B4 / W1–W5 修复，复核 `DRC 0/0/0`。**尚未打样焊接实测。**

### 阶段 4：`v0.4` 紧凑型 3D 打印散热外壳（2026-12-22）
- 采用平躺 `3007`（`30×30×7 mm`）5V 风扇下吹 `CR3520` 鳍片、两侧排风的紧凑风道；总尺寸 `92.0 × 68.0 × 26.1 mm`。
- 两件 STL 均已按免支撑方向摆放，满足单笔免费打样规格（单件 ≤100³ mm、2 款合计 `45.29 cm³ ≤ 70 cm³`），实测 `non_manifold = 0, open_edges = 0`。**尚未实物打印试装。**
- **螺丝规格更正**：经图纸孔深复核，四角锁壳螺丝应买 **`M2.5 × 22 mm`**（平底沉孔配圆柱头 `DIN912` 或盘头 `GB818`，**勿买锥形沉头 `DIN7991`**，且原口头估算 20 mm 吃不到螺纹）。

---

## 二、未纳入 Git 的预编译产物（供 GitHub Releases 参考）

为了避免仓库体积膨胀，下列本地构建产物未被拷贝进源码树，建议在完成 SDK 许可证审计后单独上传至 GitHub Releases：

| 文件名 | 大小 | 构建时间 | SHA-256 | 说明 |
|---|---:|---|---|---|
| `left.ino.merged.bin` | 4,194,304 B | 2026-12-17 16:39 | `5c1920db1a99e19168b58c69e1f0661206b9c267775b8f65e5e47c9bbd5bbb33` | 左眼首次串口 0 地址刷写（含 `min_spiffs` 分区表） |
| `left.ino.bin` | 1,152,000 B | 2026-12-17 16:39 | `d29487f01a585ed886901b9dae065a42b6b5771a7a9261716022c48f8e39c5eb` | 左眼后续无线 OTA 升级包 |
| `right.ino.merged.bin` | 4,194,304 B | 2026-12-17 16:39 | `7a16d8161241b00bb09946a4b27ec05e72612f7afbac2f2d3a6911bb190c0788` | 右眼首次串口 0 地址刷写 |
| `right.ino.bin` | 1,153,728 B | 2026-12-17 16:39 | `7ebff675c7dd035d74559acf2409390c21f8f2e30c68d6b5f870ddb733be3980` | 右眼后续无线 OTA 升级包 |
| `dongle_s3.ino.merged.bin` | 4,194,304 B | 2026-12-17 16:25 | `facbbe1ef5a7f6bab094a042367429e33c500bc26c48a463fef44668ced5a05f` | ESP32-S3 Super Mini 接收棒首次 0 地址刷写 |
| `dongle_s3.ino.bin` | 925,632 B | 2026-12-17 16:25 | `89a7f9d084efab304b1bc25ace290f5c9bf85dac22756866f143b9e2c0988294` | ESP32-S3 接收棒应用固件 |
| `cymple-ch347-bridge-debug.apk` | 90,576 B | 2026-12-17 15:36 | `71fbab073e870656e2e2fe241882add14dcc60a54eec79d61a52559e061758f9` | Quest debug 测试签名 APK（正式发布请自行重新签名） |

> 注：本机原始目录均保持原样未删除，便于对照与回滚。
