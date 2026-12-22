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

### 阶段 5：PD Hub `v0.4` 全套软件栈（2026-12-23）
- **板间与 USB 协议**：`firmware/common/slime_spi_protocol.hpp`（`128 B` 定长 DMA `CSL1`/`CSC1` + `Fletcher-16`）、`espnow_protocol.hpp` 扩展 `CYT2` / `CYP2` / `CYQ2/0` / `CYP0/1`。
- **ESP32-S3 主控**：`firmware/dongle_s3/fusb302_pd.hpp`（`I2C 0x22`，上电先拉低 `GPIO7`，`PR_SWAP` → `5V/3A`，拒绝 `DR_SWAP`，OVP/UVP 与拔出断电）+ `dongle_s3.ino`（`SPI2` DMA 从机 + 双环形队列隔离）。编译通过（Flash `49%`，RAM `45%`）。
- **nRF52840 SPI 主机**：`firmware/nrf52840_slime_spi/`（裸机 `NRF_SPIM2` `4 MHz` Mode 0 + `J_PAIR=P0.06` + `10×100 Hz` 合成流测试），另有 `zephyr_smolslime_overlay/` 供接入上游 `SlimeVR-Tracker-nRF-Receiver`。编译通过（Flash `7.5%`，RAM `3.7%`）。
- **Quest Android & PC**：新增 `SlimeUdpRelay.java`（每 tracker 独立 socket 发 SlimeVR `UDP 6969`）、UI 配对与 PD 开关按钮、`pc/s3_usb_to_cymple.py` 双路转发与 `--pair`/`--pd-off`/`--slime-ip`。
- **独立审查闭环（B1–B8 / W1–W12，2026-12-23）**：已修复 `dongle_s3` 双缓冲 ping-pong DMA 竞态、`fusb302_pd.hpp` `CONTROL0` 位域与非阻塞 `PR_SWAP` 状态机（`WAIT_GCRC` → `WAIT_VSAFE0V` → `RAMP_VBUS` → `PS_RDY`）、`slime_spi_sink.c` ISR 安全 `K_MSGQ` 与 250ms 空闲心跳、`PACKET_PING_PONG` 长度判定、`BridgeService` 后台 `CMD_QUEUE` + `ioLock` 消除主线程阻塞与 Android 12+ `startService()` 异常，以及 `MEAS_SRC_OPEN_THRESH`、`DRIVE_S0S1`、禁用 `&uart0`、`serialWriteAtomic()`、`ackCmdSeq`、`EVENTS_STOPPED` 等待、`CYP0` 遥测确认等。`CoreTests PASS (272)` + `JAVA_PDHUB_SMOKE PASS`。**以上均待 PD Hub 实体板与 Quest 2 上电联调。**

---

## 二、未纳入 Git 的预编译产物（供 GitHub Releases 参考）

为了避免仓库体积膨胀，下列本地构建产物未被拷贝进源码树，建议在完成 SDK 许可证审计后单独上传至 GitHub Releases：

| 文件名 | 大小 | 构建时间 | SHA-256 | 说明 |
|---|---:|---|---|---|
| `left.ino.merged.bin` | 4,194,304 B | 2026-12-17 16:39 | `5c1920db1a99e19168b58c69e1f0661206b9c267775b8f65e5e47c9bbd5bbb33` | 左眼首次串口 0 地址刷写（含 `min_spiffs` 分区表） |
| `left.ino.bin` | 1,152,000 B | 2026-12-17 16:39 | `d29487f01a585ed886901b9dae065a42b6b5771a7a9261716022c48f8e39c5eb` | 左眼后续无线 OTA 升级包 |
| `right.ino.merged.bin` | 4,194,304 B | 2026-12-17 16:39 | `7a16d8161241b00bb09946a4b27ec05e72612f7afbac2f2d3a6911bb190c0788` | 右眼首次串口 0 地址刷写 |
| `right.ino.bin` | 1,153,728 B | 2026-12-17 16:39 | `7ebff675c7dd035d74559acf2409390c21f8f2e30c68d6b5f870ddb733be3980` | 右眼后续无线 OTA 升级包 |
| `dongle_s3.ino.merged.bin` | 4,194,304 B | 2026-12-23 01:49 | `c3491de0308946a2d3cd9fd60596772423313354c176d86d2d1e11188ed9d340` | ESP32-S3 接收棒/PD Hub 主控首次 0 地址刷写（已合入 B1–B3 等审查修复） |
| `dongle_s3.ino.bin` | 978,192 B | 2026-12-23 01:49 | `14ba7b6ccb6038a9442bf99e2e59c73f0bfc0f11a1b5dd13dd9255616d56c806` | ESP32-S3 应用区固件（`0x10000` 更新用） |
| `nrf52840-slime-spi-dfu.zip` | 62,296 B | 2026-12-23 01:49 | `44f144d25c61700d96245a10ad5175ea4a92ec1c55b98c5224c45db1ce1e1027` | ProMicro nRF52840 `NRF_SPIM2` 桥接固件 DFU 包（已合入审查修复，未实板联调） |
| `cymple-ch347-bridge-debug.apk` | 102,864 B | 2026-12-23 01:49 | `ad6af032471360c658b0512cbe19705f0e527900fe5bfe6586f21307eb5eee17` | Quest debug 测试签名 APK（已合入 B6–B8 等审查修复） |

> 注：本机原始目录均保持原样未删除，便于对照与回滚。
