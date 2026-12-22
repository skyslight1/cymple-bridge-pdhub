# Cymple 眼追三模桥接 + SmolSlime PD Hub 开源套件

一套面向 **Meta Quest 2** + **Cymple** 的完整软硬件开源方案，涵盖：

1. **ESP32-CAM 左右眼三模固件**：自动优先级 `CH347T SPI (3s)` → `ESP-NOW v2.0 直连 S3 (2.5s)` → `Wi-Fi UDP + Web 控制台 / 无线 OTA`，含双眼时间同步（`GPIO2` 硬同步优先 / ESP-NOW 广播回退）与原版 Cymple 亮度/灰度对齐。
2. **ESP32-S3 Super Mini 接收棒固件**：固定信道 1 接收双目 ESP-NOW v2.0（≤1404B/片），经原生 USB-OTG TinyUSB CDC（`"CYU2"`/`"CYS2"` 校验帧）转发给 Quest 2 或 PC。
3. **Android（Quest）中继 App & PC 工具链**：默认开启 ESP-NOW S3 模式（可切回 CH347 SPI），监听 Cymple PC `UDP 23302` 心跳并通过 5GHz Wi-Fi 推流至 `UDP 23303`；附可选 PC 端串口直连联调脚本与跨语言协议测试。
4. **CympleFaceTracking + SmolSlime PD Hub `v0.4 RC1`（仅适配 Quest 2）**：`86 × 62 mm` 4 层 PCB（EasyEDA Pro 工程 + Gerber + BOM/CPL），集成 `FUSB302BMPX`（`5V/3A PR_SWAP`）、背靠背 P-MOS、双独立 5V 输出开关、`CR3520` 5V 降压、`ESP32-S3` 与 `ProMicro nRF52840` 正交双天线布局及 SPI 预留互联。
5. **`v0.4` 3D 打印散热外壳**：`92 × 68 × 26.1 mm` 免支撑双件套（平躺 `3007` 风扇下吹 `CR3520` 铝鳍片），附 Blender 源工程、参数化建模脚本与可直接打印的 `.stl`。

> **完全不懂代码？** 直接看 [**零基础傻瓜式使用教程（`docs/BEGINNER_GUIDE.md`）**](docs/BEGINNER_GUIDE.md)，去 [Releases](https://github.com/skyslight1/cymple-bridge-pdhub/releases) 下载做好的 APK 和中文命名固件就能用，电脑上不用跑任何脚本！

> **重要声明**：本项目**仅包含自主编写的代码、硬件工程与原创测试样本**，**不捆绑**闭源 Cymple 程序、`cympleface.dll`、模型文件、WCH 官方闭源库、用户 Wi-Fi 凭据或任何个人购买链接。Cymple 电脑端软件须由使用者自行合法获取并安装。

---

## 系统架构

```text
左眼 ESP32-CAM ──┐                                              ┌─► Quest 2 Android App (5GHz Wi-Fi) ──┐
                 ├─► [优先级1] CH347T 双片选 SPI (mode 1) ──────┤                                       ├─► PC appCymple (UDP 23302/23303)
右眼 ESP32-CAM ──┤                                              │                                       │
                 ├─► [优先级2] ESP-NOW v2.0 ──► ESP32-S3 USB ───┴─► [可选] pc/s3_usb_to_cymple.py ──────┘
                 └─► [优先级3] 2.4GHz Wi-Fi UDP V2 + Web 控制台 / OTA (双分区 min_spiffs)

可选扩展（PD Hub v0.4 RC1）：
  12V/15V PD 诱骗输入 ──► CR3520 (5V) ──┬─► FUSB302BMPX + 背靠背 P-MOS ──► Quest 2 (5V/3A + USB2.0)
                                        ├─► SW1 / Q4 ──► 外部 5V Type-C (1.5A)
                                        ├─► SW2 / Q5 ──► AUX 5V 焊盘 / 排针
                                        └─► 3007 散热风扇 + ESP32-S3 ◄─SPI─► ProMicro nRF52840 (SmolSlime)
```

---

## 仓库目录结构

| 目录 | 内容说明 |
|---|---|
| [`firmware/`](firmware/) | ESP32-CAM 左右眼固件（`left/`、`right/`）、`dongle_s3/` 接收棒、共享协议与无线/同步核心（`common/`）及构建脚本 `build.py` |
| [`android/`](android/) | Quest 中继 APK 源码（`org.cymple.ch347bridge`，含 `EspNowUsbTransport`、`EspNowUsbFramer`、`CympleUdpRelay`） |
| [`pc/`](pc/) | PC 端桥接工具与 `s3_usb_to_cymple.py`（**仅可选调试用**，Quest 2 正常使用无需运行任何 PC 脚本） |
| [`protocol_tests/`](protocol_tests/) | 跨语言协议测试与原创合成 `tiny.jpg` 测试向量 |
| [`tools/`](tools/) | 自动化验证脚本 `verify.py`、**Windows 一键刷机与配网 GUI 源码（[`tools/flash_tool/`](tools/flash_tool/)）** 及驱动辅助脚本 |
| [`hardware/`](hardware/) | PD Hub `v0.4 RC1` EasyEDA Pro 工程、`Gerber_RC1.zip`、SMT/混合 BOM 与 CPL（详见 [`hardware/README.md`](hardware/README.md)） |
| [`enclosure/`](enclosure/) | `v0.4` 3D 打印外壳 `.stl`、Blender `.blend`、`.glb` 预览及参数化脚本（详见 [`enclosure/README.md`](enclosure/README.md)） |
| [`docs/`](docs/) | 总览、设计文档、协议规范、构建/安装/回滚文档与渲染图 |
| [`archive/`](archive/) | 早期基于上游固件的纯 Wi-Fi 优化 patch（历史归档参考） |

---

## 关键实测与验证状态

| 模块 | 状态与关键数据 |
|---|---|
| **Wi-Fi 原版画质对齐** | 左右眼实机 Web OTA 验证：左眼均亮 `109.36 → 19.22`（色差 `9.32 → 0.0`），右眼均亮 `103.72 → 15.81`（色差 `12.75 → 0.0`），`wifi_errors=0` |
| **ESP-NOW v2.0 → S3 → Quest → PC** | 端到端打通 `appCymple` 实时出图；实测双目约 **左 46.9 FPS / 右 40.2 FPS**（~441 KB/s，占 S3 USB FS 实用上限约一半，`usbDrops=0`） |
| **PD Hub `v0.4 RC1` PCB** | EasyEDA Pro `DRC 0 错误 / 0 警告 / 0 未布线`；**尚未打样上电实测**，下单前须核对 `M2` DNP 与 `C357962` 库存 |
| **`v0.4` 3D 打印外壳** | 双件合计 `45.29 cm³`，STL 实测 `non_manifold = 0, open_edges = 0`；**尚未实物打印试装**（四角锁壳螺丝请使用 **`M2.5 × 22 mm`**） |

> **状态提示**：ESP32-CAM 无线/ESP-NOW 链路与 Web OTA 已实机验证；**PD Hub `v0.4 RC1` PCB 与 `v0.4` 3D 外壳尚未实物打样验证**，`FUSB302BMPX` `PR_SWAP` 与 `nRF52840` SPI 转发固件尚未合入。详尽步骤与逐项验证状态见 [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md)。

---

## 渲染预览（PD Hub `v0.4`）

| 顶盖闭盖 | 前脸开孔 | 开盖内部 | 顶盖内侧（3007 风扇槽） |
|---|---|---|---|
| ![顶盖](docs/images/v04_top.png) | ![前脸](docs/images/v04_front.png) | ![开盖](docs/images/v04_open.png) | ![顶盖内侧](docs/images/v04_lid_under.png) |

---

## 快速导航

- **零基础傻瓜式教程（新手从这里开始）**：[`docs/BEGINNER_GUIDE.md`](docs/BEGINNER_GUIDE.md)
- **完整使用教程（含已验证 / 未验证清单）**：[`docs/USER_GUIDE.md`](docs/USER_GUIDE.md)
- 项目全貌与历史演进：[`docs/PROJECT_OVERVIEW.md`](docs/PROJECT_OVERVIEW.md)
- 开源发布前检查清单：[`docs/OPEN_SOURCE_CHECKLIST.md`](docs/OPEN_SOURCE_CHECKLIST.md)
- 三模传输 / 无线 OTA / 双眼同步：[`docs/DUAL_TRANSPORT.md`](docs/DUAL_TRANSPORT.md)
- PD Hub `v0.4` 完整硬件设计文档：[`docs/HARDWARE_DESIGN_v04.md`](docs/HARDWARE_DESIGN_v04.md)
- 公共协议规范 v1：[`docs/PROTOCOL.md`](docs/PROTOCOL.md)
- 构建与验证指南：[`docs/BUILD.md`](docs/BUILD.md)
- 安装、接线与诊断：[`docs/INSTALL_ZH.md`](docs/INSTALL_ZH.md)
- 回滚方案：[`docs/ROLLBACK.md`](docs/ROLLBACK.md)

---

## 许可证与第三方声明

本项目新增源码按 **GPL-3.0-or-later** 开源，完整许可证文本见 [`LICENSE`](LICENSE)。上游项目引用、构建工具及闭源外部软件边界详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。

无线协议（ESP-NOW / UDP V2）不含加密与身份认证，请仅在可信局域网环境中使用。
