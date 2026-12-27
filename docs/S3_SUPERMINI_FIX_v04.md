# Quest 2 `v0.4` 已打板补救指南：ESP32-S3 SuperMini 供电、发热与射频优化

> **适用版本**：**Quest 2 专用 `v0.4 RC1` 电路板**（已打板无法改 PCB 时使用）。  
> **验证状态说明**：
> - `dongle_s3` 软件改动：**已完成编译验证**（`esp32:esp32 3.3.12` / `IDF 5.5.5`），**尚未在实体 `v0.4` 板与 SuperMini 上实测温度、RSSI、丢包与帧率**。
> - 硬件补强与天线改法：来源于海外社区（Reddit `r/esp32`、Home Assistant / ESPHome、Peter Neufeld 等）的公开实测总结，**待在你手头 `v0.4` 实板上验证**。

---

## 一、已合入 `dongle_s3` 固件的软件修复（免动烙铁）

改动位于 [`firmware/dongle_s3/dongle_s3.ino`](../firmware/dongle_s3/dongle_s3.ino) 与 [`firmware/build.py`](../firmware/build.py)：

| 优化项 | 修改前 | 修改后（默认） | 可选覆盖方式 / 说明 |
|---|---|---|---|
| **发射功率上限** | `80`（**20 dBm** 满功率） | **`34`（8.5 dBm）** | `--dongle-tx-power-qdbm 40`（10 dBm）或 `44`（11 dBm）；明显减轻 `ME6217C33` LDO 发热、瞬态掉压与陶瓷天线反射功率 |
| **PSRAM** | `PSRAM=disabled` | 保持 **`PSRAM=disabled`** | `dongle_s3` 不用 PSRAM，保持关闭降低发热 |
| **CPU 主频** | `240 MHz` | **`160 MHz`** | `--dongle-cpu-freq 80`（极限降温待实测；需确认 SPI2 DMA + TinyUSB + ESP-NOW 不丢包）或 `240` |
| **板载 GPIO 48 双 LED** | 未显式关闭 | 启动时 **`rgbLedWrite(48,0,0,0)` → `rmtDeinit(48)` → `OUTPUT LOW`** | 同时关断 WS2812 RGB 灯并释放 RMT 时钟；极少数高电平熄灭的红灯改版若常亮，可改宏 `-DDONGLE_ONBOARD_LED_PIN=-1` |
| **ESP-NOW 信道** | 信道 `1`（易受路由器与 S3 原生 USB 低频干扰） | **`6`**（`2427–2447 MHz`） | **左右眼 + `dongle_s3` 必须一起重刷**；避开 S3 native USB 在信道 `1–5` 的谐波干扰，并与 `nRF52840` SmolSlime（`2460–2480 MHz`）留出隔离；`--espnow-channel` 可统一覆盖 |
| **NVS / PHY 校准** | 依赖底层隐式初始化 | 启动 Wi-Fi 前显式调用 **`nvs_flash_init()`**（带损坏擦除重建） | 确保 RF 校准数据（`phy_init`）正常读写 |
| **国家码与信道策略** | 未设置 | 手动 **`CN` / 1–13 信道**（`WIFI_COUNTRY_POLICY_MANUAL`） | `-DDONGLE_WIFI_COUNTRY_CC=\"US\"` / `DONGLE_WIFI_NCHAN=11` 可改；`dongle_s3` 走纯 ESP-NOW 不连路由器，**不涉及静态 IP**（静态 IP 仅在眼追切到 Wi-Fi UDP 模式时有效） |
| **无线协议模式** | `11B \| 11G \| 11N` | **保持 `11B \| 11G \| 11N`**（**关键说明见下**） | 提供 `--dongle-force-11b` 仅作低速台架测试 |

> **⚠️ 为什么不能默认强制 `WIFI_PROTOCOL_11B`？**  
> 左右眼 `ESP32-CAM` 在 [`wireless_fallback.hpp`](../firmware/common/wireless_fallback.hpp) 中默认以 **`11G 12M`**（自动回退 `6M`）向 `dongle_s3` 发送双眼 JPEG 眼追流。如果把 `dongle_s3` 锁死在纯 `11B`，会把所有 `11G` / `11N` 视频包直接丢弃导致黑屏！若弱信号下想增强抗失配解调能力，请在 PC 联调脚本用 `--rate 1` 把眼追侧降到 `11G 6M`。

### 重新编译命令

```powershell
# 同时编出配套信道 6 的左右眼 + dongle_s3（必须三块一起刷！）
$env:ARDUINO_CLI = "D:\tools\ArduinoCLI\arduino-cli.exe"
$env:ARDUINO_CLI_CONFIG = "D:\tools\ArduinoCLI\arduino-cli.yaml"
$env:FIRMWARE_BUILD_CACHE = "C:\temp\cymple_fw_cache"  # 仓库路径含中文时必须指定纯英文缓存目录
py firmware/build.py --eye all --dongle

# 如需改到信道 9 / 10 dBm / 尝试 80 MHz：
py firmware/build.py --eye all --dongle --espnow-channel 9 --dongle-tx-power-qdbm 40 --dongle-cpu-freq 80
```

编译产物输出在 `firmware/out/release/dongle_s3/`（首次刷机用 `dongle_s3.ino.merged.bin` @ `0x0`，或通过一键刷机工具刷入）。

### 路由器与摆放习惯
- **2.4 GHz 路由器/AP 避开信道 `6`**（新版 `left`/`right`/`dongle_s3` 统一默认在 ESP-NOW 信道 `6`；建议路由器固定到 **`1` 或 `11`**，20 MHz 频宽；Quest 2 连 **5 GHz**）。
- 调试时**不要把 S3 贴在路由器 10 cm 以内**（保持 2–3 m 避免过载前端）。
- 脱离 `v0.4` PD Hub 单独直插电脑测试/刷机时，优先用 **USB-A 转 USB-C 线**（避开部分双 C 口握手掉压）。
- **快速排雷**：若不接任何外设、单插 USB 2–5 秒就烫手且串口没反应，说明 LDO 或电源轨已击穿短路，直接换板。

---

## 二、`v0.4` 已打板上的轻度供电补强（推荐先做）

对照 [`HARDWARE_DESIGN_v04.md`](HARDWARE_DESIGN_v04.md) §4.1 引脚图：

1. **在 `5V–GND` 就近并接储能电容（首选）**
   - 直接焊在 `v0.4` 主板 **`S3_A` Pin 1（`V5_MAIN`）↔ Pin 2（`GND`）**（相邻 2.54 mm 间距），或焊在 S3 SuperMini 背面 `5V` ↔ `GND` 焊盘上。
   - 推荐：**1 颗 `100 µF`（`50–470 µF` 均可，耐压 ≥ 10V）电解电容**，可再并 **1 颗 `100 nF` 低 ESR 陶瓷电容**（也可在 `S3_A.3 (V3V3_S3)` ↔ `S3_A.2 (GND)` 并 `100 nF`）。
   - **装壳提醒**：`v0.4` 外壳顶盖内净高有限，电解电容请**卧倒贴板摆放**，注意正负极别焊反，且避开 S3 陶瓷天线 Keepout 区（`Y = 51.31..60.96 mm`）。
2. **主控 / LDO 微型散热片**
   - 可贴薄型散热片（原设计预留约 `10×10×5 mm` 高度，**切勿贴到或靠近红色陶瓷天线区域**）。
3. **彻底绕开或替换板载 `ME6217C33` LDO（仅在 LDO 仍明显烫手时用）**
   - 方案 A（推荐）：改用外部独立 **3.3V Buck 降压模块**直接接 `S3_A.3 (3V3)` 与 `S3_A.2 (GND)` 给 S3（以及板上 `U5` `FUSB302B`）供电。**⚠️ 红线**：外接 3.3V Buck 时**必须断开 `S3_A.1` 的 `5V` 供入**，且**严禁同时插 USB 5V 给 S3 供电**！
   - 方案 B（进阶吹焊）：原位替换更高瞬态响应的 SOT-23-5 LDO（如 `AP2112K-3.3` 或 `RT9080`，动手前核对原板丝印脚位）；在 `5V` 输入串联肖特基二极管（`SS14`/`SS24`）仅能压掉 `0.2–0.4 V`，持续高负载时缓解有限。

---

## 三、3 种海外社区实测的 S3 天线改法（动烙铁前看装壳约束）

![ESP32-S3 SuperMini 天线改造示意图](images/s3_antenna_mods.png)

| 改法 | 要点 | 对已装入 `v0.4` 外壳的影响 |
|---|---|---|
| **1. Peter Neufeld「32 mm 环+立」铜线法**（不拆原天线） | 取 `31–32 mm` 长、直径 `1 mm` 镀银铜线：绕 `8 mm` 钻头弯出约 `16 mm` 小环焊在陶瓷天线两端焊盘（注意带白环馈电端），后 `15–16 mm` 垂直折起 | **装壳会顶盖**：`v0.4` 顶盖高度有限，直立 16 mm 需开孔伸出或改为沿 `+Y` 方向贴外壳外侧走线，且注意别碰 `GND` 铜皮和右侧 `nRF52840` 天线 |
| **2. 吹下陶瓷天线转 90° 竖焊**（零耗材） | 热风枪吹下红色 `C3` 陶瓷天线，转 `90°` **仅焊有电气连接的信号馈电端**（另一端为固定空脚），让天线远离地平面 | 同上，竖焊后注意是否顶撞 `Top_Lid_v04`，适合先裸板对比验证 |
| **3. 焊 `MHF1`（IPEX）座 + 外置 FPC 天线**（**最适合已封壳**） | 拆原陶瓷天线，刮开旁边地平面绿油，信号脚焊左侧斜角馈电焊盘、接地脚焊刮铜处并用 UV 绿油加固，接外置 FPC 柔性天线 | **装壳最友好**：可将 FPC 贴到 `v0.4` 外壳外侧/内壁远离 `CR3520`、金属电池与 `nRF52840` 天线处 |

---

## 四、建议排查顺序

1. 先把 **`left`、`right`、`dongle_s3` 三块板一起刷入新版**（默认信道 `6`、`160 MHz` + `8.5 dBm` + `PSRAM disabled` + 关 `GPIO48` LED + 显式 `nvs_flash_init()` + `CN` 1–13 信道），并把路由器 2.4 GHz 固定在 **`1` 或 `11`**。
2. 若仍偶发掉流/重启，在 **`S3_A.1 (V5_MAIN)` ↔ `S3_A.2 (GND)`** 卧倒并一颗 **`100 µF` 电容** + 贴小散热片。
3. 若眼追/全追信号仍然偏弱或 LDO 仍发热，优先做 **32 mm 铜线法**（裸板验证）或 **`MHF1` + 外置 FPC 天线**（装进 `v0.4` 外壳），必要时再考虑外接 3.3V Buck 绕开板载 LDO。
