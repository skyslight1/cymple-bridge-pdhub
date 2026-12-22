# Cymple 眼追三模桥接 + SmolSlime PD Hub 使用教程

> **阅读前先看验证状态！**  
> 本教程严格区分每个模块的真实状态，避免把“仅编译/DRC 通过”误当成“已上板验证”。

## 一、验证状态总览

| 模块 / 功能 | 状态标签 | 实际验证情况说明 |
|---|---|---|
| ESP32-CAM Wi-Fi UDP V2 + 原版灰度/亮度对齐 | `✅ 已实机验证` | 左右眼实机 Web OTA 升级并通过抓图对比：左眼均亮 `109.36 → 19.22`（色差 `9.32 → 0.0`），右眼均亮 `103.72 → 15.81`（色差 `12.75 → 0.0`），`wifi_errors=0` |
| `min_spiffs` 双分区 + Web 控制台 / Web OTA | `✅ 已实机验证` | 左右眼实测 `POST /ota` 上传 `left.ino.bin`（6.41s）/ `right.ino.bin`（7.55s）并成功切换分区启动 |
| ESP-NOW v2.0 → ESP32-S3 Super Mini → Quest 2 → PC `appCymple` | `✅ 已实机验证` | 全链路出图跑通；实测双目约 **左 46.9 FPS / 右 40.2 FPS**（~441 KB/s，`usbDrops=0`） |
| 方案 A：ESP-NOW 双眼软件同步信标 | `🟡 部分实机验证` | 左眼发射与状态字段（`sync_mode=ESPNOW`）已上板看到；双目长时间锁相收敛精度与抖动尚未做定量示波器/抓包验收 |
| 方案 B：`GPIO2` 硬件脉冲双眼同步 | `🟡 仅软件实现 / 未完成双板验收` | 仅在代码与单板初始化层面验证；双板连线后的长时间锁相精度未做实机验收 |
| ArduinoOTA（3232 端口） | `🟡 未实机验证` | 代码已合入，日常更新实际使用的是 Web `/ota`，3232 端口路径未单独回归 |
| CH347T 双片选 SPI 有线桥接模式 | `🟡 软件门禁通过 / 硬件仅早期单线实验` | 新版三模合入后的 CH347T 完整链路、拔插热切回 SPI、长时间 DMA 压力测试尚未做最新回归（历史 SPI-only 记录见 `docs/DELIVERY.md`） |
| PC 端串口直连联调脚本 `pc/s3_usb_to_cymple.py` | `🟡 已编写 / 需按本机串口联调` | 仅作为无 Quest 时的开发/调速率备用脚本 |
| **PD Hub `v0.4 RC1` 四层 PCB（`hardware/`）** | `❌ 未实物验证` | EasyEDA Pro 已通过 `DRC 0 错误 / 0 警告 / 0 未布线`，**尚未打样、焊接、上电实测**；下单前务必完成下文核对项 |
| **`v0.4` 3D 打印散热外壳（`enclosure/`）** | `❌ 未实物验证` | STL 网格已通过 `non_manifold = 0, open_edges = 0`，**尚未实物打印与装机试配** |
| **`FUSB302BMPX` `PR_SWAP`（Quest 2 边充边用）固件** | `🟡 已写完并编译通过 / 未实板联调` | 已实现 `firmware/dongle_s3/fusb302_pd.hpp`（`I2C 0x22`，上电默认拉低 `GPIO7`，`PR_SWAP` → `5V/3A`、拒绝 `DR_SWAP`、OVP/UVP 与拔出断电），随 `dongle_s3` 编译通过（Flash `49%`，RAM `45%`），待实板与 Quest 2 联调 |
| **`nRF52840 ↔ ESP32-S3` SPI2 全追数据转发固件** | `🟡 已写完并编译/单测通过 / 未实板联调` | 已实现 `128 B` DMA `CSL1`/`CSC1` 协议、`dongle_s3` `SPI2` 从机、`nrf52840_slime_spi` PlatformIO 固件（`NRF_SPIM2` `4 MHz`，支持 `t` 开启 `10×100 Hz` 合成测试流）、Android `SlimeUdpRelay`（每 tracker 独立 socket 发 `UDP 6969`）、PC 脚本双路转发（`--pair`/`--pd-off`）；另有 `zephyr_smolslime_overlay/` 需在 Zephyr/NCS 环境编译真 ESB |

---

## 二、准备硬件与选择运行模式

固件内建 **三模自动优先级**，同一份左右眼固件无需反复重刷即可按连接状态自动切换：

1. **优先级 1 — CH347T SPI 有线模式**：上电后给 SPI 主机 **3 秒**探测窗口；只要收到完整 2048-bit 事务就走 SPI。
2. **优先级 2 — ESP-NOW v2.0 直连 S3 模式（推荐）**：SPI 超时后在 **信道 1** 监听 **2.5 秒**；一旦收到 ESP32-S3 接收棒信标（`"CED2"`），立刻关闭 Wi-Fi STA/Web 控制台开销，走低延迟 ESP-NOW 点对点直发。
3. **优先级 3 — 纯 2.4GHz Wi-Fi UDP 模式（兜底 & 调参/OTA）**：既无 SPI 也无 S3（或 S3 断开 4 秒）时自动回退到 Wi-Fi UDP V2，同时开启配网热点或连入路由器并开放 Web 控制台与无线 OTA。

---

## 三、从源码构建固件与 APK（可选）

> 若你已有对应版本的预编译 `.bin` / `.apk`（如自行从 Releases 下载），可跳过本节直接看第四节。  
> **安全提示**：正式分发前请确保自行准备正式签名密钥，不要直接发布本地测试签名 `debug` APK。

### 3.1 环境要求
- Python 3.10+（纯标准库，无需 `pip install`）
- **固件构建**：`arduino-cli`，固定安装 `esp32:esp32` core **`3.3.12`**
- **Android APK 构建**：JDK 17+（含 `javac`/`keytool`）与 Android SDK（含 `platforms/android-34`、`build-tools/34.0.0`、`cmdline-tools/latest/lib/r8.jar`）

### 3.2 设置环境变量并编译
Windows PowerShell 示例：

```powershell
# 1) 如 arduino-cli 不在 PATH 中，或有自定义配置文件/缓存目录：
$env:ARDUINO_CLI = "path\to\arduino-cli.exe"
$env:ARDUINO_CLI_CONFIG = "path\to\arduino-cli.yaml"   # 可选
$env:FIRMWARE_BUILD_CACHE = ".\.build_cache"           # 可选

# 2) 编译左眼、右眼、ESP32-S3 接收棒固件
python -I firmware/build.py --eye all --dongle

# 3) 编译 Quest 中继 APK（需设置 ANDROID_HOME / JAVA_HOME）
$env:ANDROID_HOME = "path\to\android-sdk"
python -I android/build.py --debug --offline

# 4) 运行软件测试门禁（不接硬件）
python -I tools/verify.py --suite protocol
python -I tools/verify.py --suite pc
```

编译产物位于：
- `firmware/out/release/left/`（`left.ino.merged.bin` 与 `left.ino.bin`）
- `firmware/out/release/right/`（`right.ino.merged.bin` 与 `right.ino.bin`）
- `firmware/out/release/dongle_s3/`（`dongle_s3.ino.merged.bin` 与 `dongle_s3.ino.bin`）
- `android/out/cymple-ch347-bridge-debug.apk`

---

## 四、推荐路径：ESP-NOW v2.0 → S3 → Quest 2 → PC `appCymple` `✅ 已实机验证`

### 第 1 步：首次串口刷写固件（重要：地址必须为 `0x0`）
因为分区表已切换到 `min_spiffs`（4MB 双 OTA 槽），**第一次刷写必须写入 `merged.bin` 到 `0x0` 地址**：

- **左眼 ESP32-CAM**：拉低 `GPIO0` 进下载模式 → 写入 `left.ino.merged.bin` 至 `0x0` → 断开 `GPIO0` 复位。
- **右眼 ESP32-CAM**：同上，写入 `right.ino.merged.bin` 至 `0x0`。
- **ESP32-S3 Super Mini 接收棒**：按住 `BOOT` 进下载模式 → 写入 `dongle_s3.ino.merged.bin` 至 `0x0` → 复位。

> ⚠️ **刷机接线提醒**：如果两眼之间接了 `GPIO2` 同步线，**串口刷写时必须先断开 `GPIO2`**；如果使用后续无线 Web OTA，则无需断开。

### 第 2 步：安装 Quest 2 中继 APK
通过 ADB（或 SideQuest）安装编译好的 APK 到 Quest 2：

```bash
adb install -r android/out/cymple-ch347-bridge-debug.apk
```

### 第 3 步：连接与启动
1. 确保 **Quest 2 与 PC 在同一局域网**，Quest 2 尽量连接 **5GHz Wi-Fi**。
2. 用支持数据线的 USB OTG 把 **ESP32-S3 Super Mini** 插到 **Quest 2**。
3. 在 Quest 2 中打开 **`Cymple Quest USB 中继桥`**，确认：
   - 勾选 **`ESP32-S3 ESP-NOW 直连 → Cymple PC (推荐，默认开启)`**
   - `PC IPv4` 可留空（默认自动监听 `UDP 23302` 心跳发现 PC），若网络隔离收不到心跳再填 PC IP 并勾选 `跳过 23302 心跳，强制直发`
   - 点击 **`开始 / 显式重新连接`**，并允许 USB 与通知权限。
4. 给左右眼 ESP32-CAM 上电，等待约 3~5 秒（跳过 SPI 探测 → 自动探测到 S3 信标）。
5. 在 PC 上打开 **Cymple 软件（`appCymple`）**，等待 Quest 状态转为 `STREAMING ESPNOW_S3_RELAY`，即可在 Cymple 中看到双目画面。

> **排障小贴士**：Windows 下若同时运行 Python 抓包/监听脚本与 `appCymple`，可能因为 `SO_REUSEADDR` 导致单播 `UDP 23303` 包只被先绑定的程序收走。正式看画面时请关闭其他占着 `23302/23303` 的脚本。

---

## 五、纯 Wi-Fi 模式、Web 控制台与无线 OTA `✅ 已实机验证`

当你**不插 S3 接收棒**也不接 CH347T 时，左右眼会在约 5.5 秒后自动回退到 Wi-Fi 模式。

### 5.1 首次配网
1. 若板内无 Wi-Fi 配置或连接路由器 15 秒超时，ESP32 会开启热点：  
   `Cymple-Setup-left-<suffix>` / `Cymple-Setup-right-<suffix>`（无密码，仅请在可信环境配网）。
2. 手机或电脑连上该热点后，**手动在浏览器打开 `http://192.168.4.1`**（无强制跳转）。
3. 填入你的 **2.4GHz Wi-Fi 名称和密码**（ESP32 不支持 5GHz），保存后板子会连接路由器并关闭热点。

### 5.2 日常控制台功能
连上局域网后，访问：
- 左眼：`http://cymple-left.local/`（或设备实际 IPv4）
- 右眼：`http://cymple-right.local/`（或设备实际 IPv4）

可用功能与接口：
- `/status.json`：查看当前模式、帧率、错误数、`sync_mode`、RSSI 等状态
- `/logs`：4KB 环形运行日志
- `/snapshot.jpg`：实时单帧抓图预览（排查亮度/对焦/偏色超方便）
- `/camera`（`POST`）：实时调节画质、亮度、自动/手动曝光、增益上限，并支持一键恢复原版 Cymple 默认（参数存入 NVS）
- `/ota`：无线上传升级包（**⚠️ 只能上传 `left.ino.bin` 或 `right.ino.bin`，严禁上传 `merged.bin`！**）
- `/reboot`：远程重启

> **提醒**：当左右眼处于 `ESPNOW_DIRECT`（S3 正在工作）时，为保证最低延迟与零干扰，Web 控制台和 mDNS 会自动关闭；**拔掉 S3 或断电让其回退 Wi-Fi 后即可打开控制台**。

### 5.3 可选：双眼时间同步 `🟡 部分验证`
- **方案 A（无线 ESP-NOW，无需接线）**：自动启用。左眼每 4 帧广播 16B `SyncBeacon`，右眼未收到硬同步脉冲时自动回退到 `ESPNOW` 锁相。
- **方案 B（硬件 `GPIO2`，优先）**：用 **`330Ω ~ 1kΩ` 保护电阻**连接左眼与右眼的 `GPIO2`，且两板共地 `GND`。右眼 500ms 内检测到上升沿即优先进入 `WIRE` 模式。**串口刷机时记得断开 `GPIO2`**。

---

## 六、进阶 / 备用路径

### 6.1 无 Quest 时在 PC 上直接测试 S3 接收棒 `🟡 备用联调工具`
把刷好 `dongle_s3.ino.merged.bin` 的 S3 直接插到电脑 USB，运行（Windows 下可免装 `pyserial`）：

```bash
python -I pc/s3_usb_to_cymple.py --port COM18
# 或跳过心跳直发本机：
python -I pc/s3_usb_to_cymple.py --port COM18 --force-direct --pc-ip 127.0.0.1
# 调 ESP-NOW 速率（0=自动, 1..5=11G 6..36M, 6..11=MCS0..4）：
python -I pc/s3_usb_to_cymple.py --port COM18 --rate 2
```

### 6.2 CH347T 双片选有线 SPI 模式 `🟡 软件通过 / 最新三模未回归`
仅支持 CH347T **芯片模式 1 bulk**（`1A86:55DB`、interface ID 2、SPI mode 1）。接线、驱动与验收空表见 [`INSTALL_ZH.md`](INSTALL_ZH.md) 与 [`HARDWARE_ACCEPTANCE.md`](HARDWARE_ACCEPTANCE.md)。

---

## 七、硬件扩展：PD Hub `v0.4 RC1` PCB 与散热外壳 `❌ 未实物验证`

> **⚠️ 重要风险提示**：  
> - **PCB（`hardware/`）与外壳（`enclosure/`）截至整理时均未经过实物打样、焊接、上电或装机测试**！它们只完成了软件级 `DRC 0/0/0` 与 STL 网格检查。  
> - **仅适配 Meta Quest 2**（`5V / 3A = 15W`），**不适配 Quest 3**。  
> - 板载 `FUSB302BMPX` `PR_SWAP` 与 `nRF52840` SPI 接收转发固件目前为 **`🚧 WIP`（未合入 `firmware/dongle_s3/`）**。  
> - 完整电路设计、引脚映射与审查记录请先通读 [`HARDWARE_DESIGN_v04.md`](HARDWARE_DESIGN_v04.md)。

### 7.1 PCB 打样与 SMT 必查清单
1. **Gerber 文件**：[`hardware/fab/Gerber_RC1.zip`](../hardware/fab/Gerber_RC1.zip) — 下单选 **4 层板、1.6 mm 板厚、1 oz 铜厚**（尺寸 `86.0 × 62.0 mm`）。
2. **BOM / CPL**：提供纯贴片 [`RC1_37_SMD_BOM.csv`](../hardware/fab/RC1_37_SMD_BOM.csv) 与混合 [`RC1_41_Mixed_BOM.csv`](../hardware/fab/RC1_41_Mixed_BOM.csv)。
3. **提交 SMT 前必做人工核对**：
   - 将 **`M2`（`C9900236824`，CR3520 占位标记）标为 DNP（不贴）**；
   - 核实 **`C357962`（`D2/D3/D4` `SMBJ5.0CA`）** 在料库的当前有效料号、封装、极性与库存；
   - 留意 **`F1`（`1206L300/6NR`，6V max / 3A）**：5V 轨耐压裕量偏紧，封闭温升下有效保持电流约 2.1–2.4A。
4. **模块焊接前必查**：
   - 外置 `13×10 mm` PD 诱骗器跳线必须设为 **`12V` 或 `15V`**（通电空载先用万用表确认；**严禁设为 9V 或 28–48V**）；
   - `CR3520` 确认购买 **固定 `5V` 版**，底部贴高温 Kapton 胶带绝缘；
   - `ESP32-S3 Super Mini` 与 `ProMicro nRF52840` 必须焊接 **≤ 2.5 mm 矮排针**，先单独测试再扣盖；
   - `ESP32-S3` 的 `D+/D-` 未引出到排针，需用 Type-C 公头飞线焊到 `USB_FLY`（**`1=USB_DP`, `2=USB_DN`**）；
   - **禁止**在 `S3` 断电时单独通过 USB 给 `nRF52840` 供电，以防 SPI 引脚经 ESD 二极管反灌。

### 7.2 3D 打印外壳与五金清单
1. **打印文件**：[`enclosure/Base_Shell_v04.stl`](../enclosure/Base_Shell_v04.stl)（`22.30 cm³`）+ [`enclosure/Top_Lid_v04.stl`](../enclosure/Top_Lid_v04.stl)（`22.99 cm³`，已倒置平放 `Z=0` 免支撑）。两件合计 `45.29 cm³`，分开上传即可，**不要拼版连接**。
2. **推荐材料**：优先 **尼龙（`PA12S` MJF / `3301PA` SLS）** 或 **PETG / ABS**（`0.2 mm` 层高，3–4 圈壁厚，无需支撑）。**请勿使用普通 PLA**，长期受热易变形。
3. **散热风扇**：平躺 **`3007`（`30 × 30 × 7 mm`）5V 风扇**。打印前请先实测手头风扇孔距是否为 **`24 × 24 mm M2.5`**（部分批次为 `25 × 25 mm`）。
4. **四角锁壳螺丝（重要更正）**：
   - 规格：**`M2.5 × 22 mm`（304 不锈钢）**，共 4 颗
   - 头型：**圆柱头 `DIN912`（内六角杯头）** 或 **盘头 `GB818`**（头部直径约 `4.5 mm` ≤ 平底沉孔 `Ø4.8 mm`；**勿买锥形沉头 `DIN7991`**）
   - 说明：沉孔底面至底座孔顶净跨 `20.0 mm`，孔底总深 `22.5 mm`，旧文档估算的 `20 mm` 会吃不到螺纹，**`22 mm` 刚好拧入约 `2 mm`**。树脂件建议先用 `M2.5` 丝锥轻攻底孔（`Ø2.16 mm`）。

---

## 八、常见问题排查与回滚

- **网页打开 `http://cymple-left.local/` 失败**：确认当前没有插着 S3（ESP-NOW 直连模式会关闭 Web）；若使用热点配网，手动输 `http://192.168.4.1`。
- **误刷导致无法进系统 / 需回退旧固件**：按住 `GPIO0` 拉低重新上电进下载模式，将备份的 `*.merged.bin` 按 `0x0` 地址重写；详见 [`ROLLBACK.md`](ROLLBACK.md)。
- **Wi-Fi / ESP-NOW 安全边界**：无线图像与信标**不含加密与身份认证**，请仅在可信局域网环境中使用。
