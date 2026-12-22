# Cymple 眼追三模桥接 + SmolSlime PD Hub 开源套件

> **3 句话先看懂：**
> 1. **不用写代码、不用装 Python、不用装 SideQuest、不用装 ADB**——Windows 新手只需点击下面下载 **1 个全合一 EXE**，刷机 + 直写 Wi-Fi + 装 Quest 软件全包圆！
> 2. **电脑上不用跑任何黑框脚本**——平时用的时候，电脑只要正常打开 `appCymple` 就行。
> 3. **照着做肯定能跑通**的是：`左右眼 ESP32-CAM + ESP32-S3 Super Mini + Quest 2`；仓库里的 **PD Hub 电路板（PCB）和 3D 打印外壳目前还没实物验证过，新手先别急着做！**
>
> **安全与走线红线（动手前必看）：**
> - ❌ **禁止死折摄像头 FPC 排线**，也不要把排线压在硬质面罩接缝处。
> - ❌ **不要直视高功率红外补光灯**；确认电源供电为 **5V**，勿接高压。
> - ✅ **天线建议尽量竖直朝外摆放**，避免被金属件/头显电池遮挡（帧率更稳）。

![一张图看懂整个眼追系统怎么连](docs/images/guide_01_architecture.png)

---

## 一、先看清：哪些能放心用，哪些还不能？

| 内容 | 状态 | 新手建议 |
|---|---|---|
| 左右眼 ESP32-CAM + ESP32-S3 + Quest 2 APK → PC `appCymple` | **✅ 已实机验证**（左 ~46.9 / 右 ~40.2 FPS） | **放心照着本教程做** |
| Wi-Fi 2.4GHz 后台调亮度 / 画质 + 无线升级（Web OTA） | **✅ 已实机验证** | **放心使用** |
| `Cymple全合一工具`（刷机+直写Wi-Fi+内置ADB装APK） | **🟡 单测与启动自检通过**（NVS v2 CRC 字节级回读通过） | 待实体板完成一轮实刷实测 |
| `GPIO2` 双眼硬件同步线（可选） | **🟡 仅软件实现 / 未完成双板验收** | 不接也能无线同步 |
| `hardware/` PD Hub `v0.4 RC1` 四层 PCB | **❌ 未实物验证**（仅 DRC 0/0/0） | **新手先别打样** |
| `enclosure/` `v0.4` 3D 打印散热外壳 | **❌ 未实物验证**（仅 STL 检查） | **新手先别打印** |
| PD Hub 软件栈（`FUSB302` `5V/3A` + `nRF52840` SPI 全追 + `SlimeUdpRelay`） | **🟡 已写完并编译/单测通过** | 未在 PD Hub 实体板与头显上电联调（Zephyr 真 ESB 需 NCS 编译） |

---

## 二、准备清单（只要这 5 样）

| 序号 | 物品 | 说明 / 避坑要点 |
|---:|---|---|
| 1 | **ESP32-CAM 摄像头板 × 2** | 左眼 1 块、右眼 1 块（就是原版 Cymple DIY 用的那种，配 `OV2640` / `OV3660` 镜头） |
| 2 | **ESP32-S3 Super Mini × 1** | 插在 Quest 2 上当无线接收器（**不需要买带屏幕的大板子**） |
| 3 | **能传数据的 Type-C 线 × 1** | **千万别用只能充电的线！** 用来刷 S3，平时用来连 S3 和 Quest 2 |
| 4 | **ESP32-CAM-MB 下载底板 × 1** | （或 USB 转 TTL）只用来给左右眼刷一次固件，刷完就能收起来 |
| 5 | **Meta Quest 2 + Windows 电脑** | 电脑装好 `appCymple`；两台设备连同一个路由器，**Quest 2 连 5GHz Wi-Fi** |

---

## 三、第 1 步：直接点击下载（Windows 新手只要下载这 1 个文件！）

> *提示：仓库转公开后下面链接点一下就能直接下载（私密预览期间需登录有权限的 GitHub 账号）。*

- **[⬇ 点击下载：Cymple全合一工具（刷机 + 直写 Wi-Fi + 内置 ADB 装 APK）.exe](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/Cymple-AIO-Flasher-WiFi-ADB-v0.4-rc1.exe)**（约 32 MB）  
  *已经内嵌：`esptool v5.3.1` + 左眼 / 右眼 / 接收棒 3 套 `0x0` 整包固件 + `adb.exe` + `Quest2桥接软件 APK`，双击即用、完全离线！*

<details>
<summary><b>▸ 展开查看：想手动刷机 / 用 SideQuest 装 APK / 以后无线 OTA？点这里单独下载</b></summary>

- **Quest 2 桥接软件 APK（仅当不用 EXE 内置安装时需要）**
  - [Quest2桥接软件_debug测试签名.apk](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/cymple-ch347-bridge-debug.apk)
- **首次刷机整包（地址必须填 `0x0`）**
  - [左眼_ESP32-CAM_首次刷机整包_0x0地址.bin](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/left-esp32cam-merged-0x0.bin)
  - [右眼_ESP32-CAM_首次刷机整包_0x0地址.bin](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/right-esp32cam-merged-0x0.bin)
  - [接收棒_ESP32-S3_首次刷机整包_0x0地址.bin](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/dongle-esp32s3-merged-0x0.bin)
- **后续升级小包（⚠️ 仅用于网页 `/ota` 或 `0x10000` 更新，第一次刷机千万别用！）**
  - [左眼_ESP32-CAM_无线OTA升级包.bin](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/left-esp32cam-ota.bin)
  - [右眼_ESP32-CAM_无线OTA升级包.bin](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/right-esp32cam-ota.bin)
  - [接收棒_ESP32-S3_应用升级包.bin](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/dongle-esp32s3-app.bin)
  - [全追接收端_nRF52840_SPI桥接_DFU包.zip](https://github.com/skyslight1/cymple-bridge-pdhub/releases/download/v0.4-rc1/nrf52840-slime-spi-dfu.zip)（仅 PD Hub `v0.4` 扩展用，**未实板联调**）
- 查看全部附件与 SHA-256 校验值：[v0.4-rc1 Release 页面](https://github.com/skyslight1/cymple-bridge-pdhub/releases/tag/v0.4-rc1)

</details>

---

## 四、第 2 步：接线与进入下载模式（刷机必看）

![新手接线与进入下载模式速查图](docs/images/guide_02_wiring_boot.png)

- **刷左眼 / 右眼 ESP32-CAM**：插在 `ESP32-CAM-MB` 下载底板上即可；如果手接杜邦线，刷机前必须短接 **`IO0 ↔ GND`**（**如果两眼之间接过 `GPIO2` 同步线，刷机前务必先拔掉！**）。
- **刷 ESP32-S3 Super Mini**：**先按住 `BOOT` 按钮不松手** → 再把数据线插进电脑 → 等 1 秒松手。
- **排错小贴士**：插上电脑没新增 `COM` 口？大概率是 **Type-C 线只能充电**、底板没插紧，或电脑没装 `CH340` 驱动。

---

## 五、第 3 步：双击 EXE，一键刷进 3 块板子（可直接写好 Wi-Fi！）

双击运行下载好的全合一 EXE，按图里 **① → ② → ③ → ④** 的顺序把 **左眼、右眼、接收棒 S3** 依次刷一遍：

> *（如果 Windows 弹出“未知发布者 / SmartScreen 蓝框”，是因为开源免费工具没买商业证书，点 **「更多信息 → 仍要运行」** 即可。）*

![一键刷写固件界面操作图解](docs/images/guide_04_flash_gui.png)

1. **① 选板子**：依次选 **`左眼 ESP32-CAM`** → **`右眼 ESP32-CAM`** → **`接收棒 ESP32-S3 Super Mini`**。
2. **② 选串口**：插上板子后点 **「刷新串口」**，选中新增的那个 `COM` 口。
3. **③（超省事！）直接顺便刷入家里 2.4GHz Wi-Fi**：刷左眼/右眼时，**勾上第四步「刷机时同时写入 Wi-Fi」**，填入家里 **2.4GHz** Wi-Fi 名称和密码，之后**完全不用再连设备热点配网**！（*接收棒 S3 不需要填 Wi-Fi；如果之前已经刷好固件，也可以直接填完后点 **「仅串口写入 Wi-Fi」**，2 秒搞定不用重刷 4MB 整包！*）
4. **④ 点「一键刷写固件」**：等进度条走到 **100%** 并弹出成功提示。
5. **收尾动作**：
   - 左/右眼刷完：断电、拔掉 `IO0` 短接线，**立刻贴纸写上「左眼」「右眼」**防止混装！
   - ESP32-S3 刷完：**拔掉数据线再插回来**（或按一下 `RST` 键）才算正式启动。

---

## 六、第 4 步：给 Quest 2 装软件，日常 4 步直接开用！

### 1. 一键安装桥接软件 APK（只需做 1 次，不用装 SideQuest！）
直接切到工具的 **「3. 一键装 Quest APK」** 标签页（已内置 `ADB` 和 `APK`）：

![一键装 Quest APK 界面图解](docs/images/guide_06_apk_gui.png)

1. **① 准备 Quest 2**：在 Meta Quest 手机 App 里开启头显「开发者模式」，用数据线连电脑，**戴上头显点「允许 USB 调试」（建议勾选始终允许）**。
2. **② 确认 APK**：默认已经自动选中内置的 `cymple-ch347-bridge-debug.apk`。
3. **③ 点「检测 Quest 连接」→「一键安装到 Quest 2」**：安装成功后会自动帮你在 Quest 上打开！

*(如果你更习惯用 SideQuest，也可展开第 1 步折叠栏单独下载 APK 拖进去安装。)*

### 2. 日常开用 4 步（全程不用开电脑脚本！）

![日常开用 4 步图解](docs/images/guide_03_quest_daily.png)

1. **连对网络**：电脑连路由器，Quest 2 连同一个路由器的 **5GHz Wi-Fi**（别连 2.4GHz）。
2. **插接收棒**：用**能传数据的 Type-C 线**把刷好的 **ESP32-S3** 插进 Quest 2。
3. **打开 Quest 里的 App**：去 **应用库 → 右上角下拉选「未知来源」** → 打开 **`Cymple Quest USB 中继桥`** → 保持勾选 **`ESP32-S3 ESP-NOW 直连`** → `PC IPv4` 留空 → 点 **`开始 / 显式重新连接`** → 弹窗 **全部点「允许」**。
4. **打开电脑 `appCymple`**：给左右眼上电等 3~5 秒，Quest 底部变成 `STREAMING ESPNOW_S3_RELAY` 就成功出图啦！

---

## 七、画面太亮太暗 / 想无线更新 / 以后改 Wi-Fi？（备用方式）

> **如果你刚刚刷机时已经勾了「刷机时同时写入 Wi-Fi」，那配网就已经完成了！**  
> 只需记住：**S3 接收棒插着** = 极速直连（关网页后台）；**拔掉 S3 等 5~15 秒** = 自动切回 Wi-Fi 模式，网页后台自动打开：
> - 左眼后台：`http://cymple-left.local/`　｜　右眼后台：`http://cymple-right.local/`
> - 里面可以 **看实时截图、调亮度 / 曝光 / 画质、一键恢复原版默认亮度、看日志**；以后无线升级在这里上传 **`无线OTA升级包.bin`**（**只有网页 OTA 才传小包！**）。

<details>
<summary><b>▸ 展开查看：当初没填 Wi-Fi 或换了路由器？用无线热点配网（备用）</b></summary>

![一键无线配网界面操作图解](docs/images/guide_05_wifi_gui.png)

1. **① 先拔掉 S3**，只给左眼或右眼上电等 **15~20 秒** → 切到工具的 **「2. 无线改Wi-Fi(备用)」** → 点 **「扫描热点」** 选中 `Cymple-Setup-left-xxxx`（或 `right`）→ 填家里 **2.4GHz Wi-Fi 名称和密码**。
2. **② 点「一键连热点并配网」**：自动写入密码（日志全程隐藏）并**自动把电脑切回原网络**。
3. **③ 点「检测设备状态」或「打开网页控制台」**。

*(提示：如果 `.local` 打不开，去你家路由器后台看设备真实 IP，访问 `http://那个IP/` 即可。)*

</details>

---

## 八、画面出来以后怎么做？（校准 / VRCFT 接力）

当电脑 **`appCymple`** 已经看到左右双目画面后，后面的软件操作和原版 Cymple 完全一致：
1. **取景与水平对齐**：在 `appCymple` 里调整旋转角度、ROI 框位置和大小，让绿色识别框包住整只眼睛且大致水平。
2. **眼球校准与形态键**：按照 Cymple 官方《眼动追踪设备使用说明书》完成范围校准与双眼居中。
3. **接入 VRCFT**：在 Steam 安装 **VRCFaceTracking**，在官方模块库安装 Cymple 插件并启用即可。

<details>
<summary><b>▸ 展开查看：可选进阶 `GPIO2` 双眼硬件同步线（不接也能用）</b></summary>

- **不接这根线**：系统默认走 **方案 A（ESP-NOW 无线同步信标）**，完全够用。
- **想接硬件同步线**：在左眼和右眼的 `GPIO2` 之间串联一颗 `330Ω ~ 1kΩ` 电阻，并让两块板共地 `GND`。
- **注意**：接了这根线后，**每次用 USB 串口刷机前必须先断开它**（网页无线 OTA 不受影响）。该方案的双板锁相精度目前尚未完成最终示波器验收。

</details>

---

## 九、常见问题 Q&A

- **Q：打开 `appCymple` 完全没画面怎么办？**  
  **A：** 检查 ① S3 连 Quest 的 Type-C 线是否**能传数据**（别用纯充电线）；② Quest 桥接 App 弹窗是否**全点了允许**；③ Quest 与电脑是否连在**同一个路由器**（Quest 连 5GHz）。
- **Q：Quest App 显示正常，但电脑 `appCymple` 收不到图？**  
  **A：** 关掉电脑上其他占用了 `23302/23303` 端口的测试脚本或多余 Cymple 窗口，只保留一个 `appCymple`。
- **Q：帧率忽然变低或一卡一卡的？**  
  **A：** 确认 Quest 2 连的是 **5GHz Wi-Fi**，并检查 ESP32-CAM 和 S3 天线附近有没有被金属/手掌挡住（建议竖直朝外）。
- **Q：刷机连不上 / 找不到 COM 口？**  
  **A：** 刷左/右眼确认断开了 `GPIO2` 同步线并插紧底板（或短接 `IO0↔GND`）；刷 ESP32-S3 **先按住 `BOOT` 不放再插 USB**，等 1 秒松手；仍无新 COM 口请换数据线或安装 `CH340` 驱动。
- **Q：网页打不开 `http://cymple-left.local/`？**  
  **A：** 确认 **S3 接收棒没插着通电**；若仍打不开，去路由器后台查该设备的真实 IP 访问 `http://那个IP/`。
- **Q：刷完机无限重启？**  
  **A：** 常见原因是手动刷机时地址没填 **`0x0`** 或误刷了 OTA 小包。直接用全合一 EXE 重刷一次内置整包即可恢复。

---

---

# 开发者与技术资料（进阶）

> **重要声明**：本项目**仅包含自主编写的代码、硬件工程与原创测试样本**，**不捆绑**闭源 Cymple 程序、`cympleface.dll`、模型文件、WCH 官方闭源库、用户 Wi-Fi 凭据或任何个人购买链接。Cymple 电脑端软件须由使用者自行合法获取并安装。

## 系统架构

```text
左眼 ESP32-CAM ──┐                                              ┌─► Quest 2 Android App (5GHz Wi-Fi) ──┐
                 ├─► [优先级1] CH347T 双片选 SPI (mode 1) ──────┤                                       ├─► PC appCymple (UDP 23302/23303)
右眼 ESP32-CAM ──┤                                              │                                       │
                 ├─► [优先级2] ESP-NOW v2.0 ──► ESP32-S3 USB ───┴─► [可选] pc/s3_usb_to_cymple.py ──────┘
                 └─► [优先级3] 2.4GHz Wi-Fi UDP V2 + Web 控制台 / OTA (双分区 min_spiffs)

可选扩展（PD Hub v0.4 RC1，❌ 尚未实物验证）：
  12V/15V PD 诱骗输入 ──► CR3520 (5V) ──┬─► FUSB302BMPX + 背靠背 P-MOS ──► Quest 2 (5V/3A + USB2.0)
                                        ├─► SW1 / Q4 ──► 外部 5V Type-C (1.5A)
                                        ├─► SW2 / Q5 ──► AUX 5V 焊盘 / 排针
                                        └─► 3007 散热风扇 + ESP32-S3 ◄─SPI─► ProMicro nRF52840 (SmolSlime)
```

## 仓库目录结构

| 目录 | 内容说明 |
|---|---|
| [`firmware/`](firmware/) | ESP32-CAM 左右眼固件（`left/`、`right/`）、`dongle_s3/`（含 `fusb302_pd.hpp` 与 SPI2 DMA）、`nrf52840_slime_spi/`（含 Zephyr overlay）、共享协议（`common/`）及构建脚本 |
| [`android/`](android/) | Quest 中继 APK 源码（`org.cymple.ch347bridge`，含 `EspNowUsbTransport`、`EspNowUsbFramer`、`SlimeUdpRelay`） |
| [`pc/`](pc/) | PC 端桥接工具与 `s3_usb_to_cymple.py`（**仅可选调试用**，Quest 2 正常使用无需运行任何 PC 脚本） |
| [`protocol_tests/`](protocol_tests/) | 跨语言协议测试与原创合成 `tiny.jpg` 测试向量 |
| [`tools/`](tools/) | 自动化验证脚本 `verify.py`、**Windows 全合一工具源码（[`tools/flash_tool/`](tools/flash_tool/)）** 及驱动辅助脚本 |
| [`hardware/`](hardware/) | PD Hub `v0.4 RC1` EasyEDA Pro 工程、`Gerber_RC1.zip`、SMT/混合 BOM 与 CPL（详见 [`hardware/README.md`](hardware/README.md)） |
| [`enclosure/`](enclosure/) | `v0.4` 3D 打印外壳 `.stl`、Blender `.blend`、`.glb` 预览及参数化脚本（详见 [`enclosure/README.md`](enclosure/README.md)） |
| [`docs/`](docs/) | 总览、设计文档、协议规范、构建/安装/回滚文档与渲染图 |
| [`archive/`](archive/) | 早期基于上游固件的纯 Wi-Fi 优化 patch（历史归档参考） |

## 渲染预览（PD Hub `v0.4` — ❌ 尚未实物打样验证）

| 顶盖闭盖 | 前脸开孔 | 开盖内部 | 顶盖内侧（3007 风扇槽） |
|---|---|---|---|
| ![顶盖](docs/images/v04_top.png) | ![前脸](docs/images/v04_front.png) | ![开盖](docs/images/v04_open.png) | ![顶盖内侧](docs/images/v04_lid_under.png) |

## 文档索引

- 独立版新手教程：[`docs/BEGINNER_GUIDE.md`](docs/BEGINNER_GUIDE.md)
- 完整使用教程（含编译命令与全部验证状态）：[`docs/USER_GUIDE.md`](docs/USER_GUIDE.md)
- 项目全貌与演进：[`docs/PROJECT_OVERVIEW.md`](docs/PROJECT_OVERVIEW.md)
- 开源发布前检查清单：[`docs/OPEN_SOURCE_CHECKLIST.md`](docs/OPEN_SOURCE_CHECKLIST.md)
- 三模传输 / 无线 OTA / 双眼同步：[`docs/DUAL_TRANSPORT.md`](docs/DUAL_TRANSPORT.md)
- PD Hub `v0.4` 完整硬件设计文档：[`docs/HARDWARE_DESIGN_v04.md`](docs/HARDWARE_DESIGN_v04.md)
- 公共协议规范 v1：[`docs/PROTOCOL.md`](docs/PROTOCOL.md)
- 构建与验证指南：[`docs/BUILD.md`](docs/BUILD.md)
- 安装、接线与诊断：[`docs/INSTALL_ZH.md`](docs/INSTALL_ZH.md)
- 回滚方案：[`docs/ROLLBACK.md`](docs/ROLLBACK.md)

## 许可证与第三方声明

本项目新增源码按 **GPL-3.0-or-later** 开源，完整许可证文本见 [`LICENSE`](LICENSE)。上游项目引用、构建工具及闭源外部软件边界详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。

无线协议（ESP-NOW / UDP V2）不含加密与身份认证，请仅在可信局域网环境中使用。
