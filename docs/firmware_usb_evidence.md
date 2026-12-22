# ESP32 相机固件与 CH347 USB/SPI 证据

核查日期：2026-11-12。本文件是本次勘察产物，只记录已经读取或执行的证据与实现约束；没有编写业务代码，没有刷机、运行硬件测试、测量吞吐或延迟。架构固定为两块 AI-Thinker ESP32-CAM → SPI Slave → CH347T SPI Master/USB Device → Quest 2 Android USB Host → Quest 5 GHz Wi-Fi → Windows Cymple。此架构来自本次任务要求。

## 可用结论

可以开始真实 ESP32 camera + DMA Slave 实现，以及 CH347T **模式 1 bulk** 的 Android 移植。模式 1 的 VID/PID、接口号、端点、C0/C1/C3/C4 命令都有公开代码证据。模式 2 官方确认具有 SPI，但本次未确认完整 HID 描述符、报告 ID/长度、传输封装，不应宣称支持或把模式 1 bulk 字节直接发送给 HID。最稳妥软件行为是识别不支持的描述符、提供诊断并提示硬件切到模式 1，不影响模拟源、回放与网络链路开发。

CH347 官方 API 资料和 flashrom 命令实现必须分别标注来源：官方 API 头文件不是完整 USB 命令规范；flashrom 是带明确 GPL 授权的可审计实现，不能把它说成 WCH 官方协议保证。

## 本地资料、历史与现有工具

已执行：

```text
ls -ld _research_Project_Cymple _web_ch347t/page.html _web_ch347t/page-text.txt _web_ch347t_pincheck/module.png _web_ch347t_pincheck/labels.png casio_ai_backpack/ESP32-CAM_引脚资料.md cymple_ch347_bridge
```

输出确认前六项存在；执行时 `cymple_ch347_bridge` 不存在。只新建本文件及其父目录，引用工程保持只读。`_web_ch347t_pincheck/labels.png` 已用 Read 实际查看，确能辨认 CS0、CS1、SCK、MI、MO 标记。这不是电气连通或 GPIO 可用性测试。`module.png` 确认存在，未另作图像电气分析。

执行 `deja recall "CH347 ESP32 Cymple"`，返回限量 5 条，共 10 条匹配，包括 `sess_bec571df-fcb3-4feb-b572-6fd598ab75d7` 中用户已纠正链路为 Quest 回传 Wi-Fi。历史只作为索引，不作为当前测试通过依据。写文件前再次执行 `deja recall "CH347 SPI Mode1 firmware_usb_evidence"`，只有 relevance 排序结果，没有把它计为精确匹配或新增验证。

已查看用户工具线索：`<USER_HOME>/.platformio` 有缓存、`<USER_HOME>/.zcode/commands/deja.md` 存在；未读取任何 secret。现有命令/Skill 中采用 deja-search，GitHub 使用已配置的 gh，没有导入插件或安装依赖。

已执行一次现成实现检索：

```text
gh search repos CH347 --limit 6 --json fullName,description,url
```

返回 WCHSoftGroup/ch347、AIOT-CAT/xvcd-ch347、YTEC-info/CH347-Softwares、nofeletru/UsbAsp-flash、boringhex-top/ch347-hs-usb-bridge、i2cy/CH347-HIDAPI。随后只沿相关源码定位，没有进行第二次 repo/code 搜索。

## 固定来源与许可

| 来源 | 本次取得的版本/维护证据 | 使用边界 |
|---|---|---|
| 本地 `_research_Project_Cymple` | `git -C _research_Project_Cymple rev-parse HEAD` → `41362729fb5cc488c4fc0f41b6fd09057045203a`；`git ... status --short` 无输出 | 相机与输入格式参考；`esp源代码/LICENSE:1` 为 GPLv3，派生分发应保留许可、对应源码及修改说明 |
| WCHSoftGroup/ch347 | `gh api repos/WCHSoftGroup/ch347 --jq '{default_branch,pushed_at,license:.license.spdx_id,archived}'` → main，2026-06-11，license null，archived false | 官方 README 确认 CH347 是 USB HS、SPI Master、双 CS，仓库主要是 OpenOCD/FPGA工具，不能替代 SPI Android SDK；无明确顶层许可不自动复制其代码 |
| WCHSoftGroup/ch341par_linux | `gh api repos/WCHSoftGroup/ch341par_linux/commits/main --jq .sha` → `c8216f2fe39d763d3d71815fd071194d77063981`；元数据 pushed_at `2026-11-09T05:36:22Z`，license null | 官方维护的 SDK；本次阅读 README、驱动和公开头文件，不加载驱动，不运行下载代码，不复制其二进制库 |
| flashrom/flashrom | `gh api repos/flashrom/flashrom/commits/main --jq .sha` → `35c679c7ecd1db67649b950ee0b0b4f74a540ef1`；pushed_at `2026-11-10T08:44:12Z`，archived false | SPI 命令公开实现；`programmers/ch347_spi.c:2` 与 `include/ch347_spi.h:2` 明确 GPL-2.0-or-later；若移植代码到 APK，应处理 GPL 对应源码与许可，不能当作宽松许可片段 |
| YTEC-info/CH347-Softwares | main，pushed_at `2025-05-10T20:44:26Z`，license null | 第三方镜像中的旧版 WCH `ch347_lib.h` 用于核对旧 API；不得把镜像维护者等同 WCH，不直接导入未明确许可库 |
| i2cy/CH347-HIDAPI | 元数据 master，MIT，pushed_at `2025-12-21T15:55:50Z` | 本次仅检查元数据，未精读其实现和依赖，故不作为 HID 支持已完成或协议已确认的证据 |

源码通过 `gh api repos/<仓库>/contents/<路径> -H 'Accept: application/vnd.github.raw+json'` 只读到标准输出，未落盘下载或解压，未运行外部源码。需要行号的远程文本经本机 Python `-I -c` 从 stdin 编号；没有从下载目录启动解释器。联网操作会向 GitHub/WCH/Espressif 暴露请求地址和正常网络元数据，没有发送相机图像、密钥或私有代码。flashrom 所需 libusb/C 运行时不必引入 Android：Android 可直接使用系统 UsbDeviceConnection，但必须真实实现相同报文和错误处理。

## CH347T 模式与 USB 接口

官方 SDK [README](https://github.com/WCHSoftGroup/ch341par_linux/blob/c8216f2fe39d763d3d71815fd071194d77063981/README.md) 的 Chip Working Mode List 明确：

| CH347T 芯片工作模式 | 功能/接口 | 当前实现建议 |
|---|---|---|
| 模式 0 | UART × 2，厂商驱动 | 无本项目 SPI 主链路 |
| 模式 1 | SPI + I2C + UART + GPIO，Vendor 接口 | 首选 |
| 模式 2 | SPI + I2C + UART，HID 接口 | 保留协议缺口；不要强制 HID |
| 模式 3 | JTAG + UART + GPIO，Vendor 接口 | 无本项目 SPI 主链路 |

这里的**芯片工作模式**与 SPI CPOL/CPHA 的模式 0/1/2/3 是两个独立概念。芯片模式 1 完全可以配置 SPI mode 1。

官方驱动 [driver/ch34x_pis.c:98](https://github.com/WCHSoftGroup/ch341par_linux/blob/c8216f2fe39d763d3d71815fd071194d77063981/driver/ch34x_pis.c#L98) 明确 CH347T 模式 1 为 `VID=0x1A86 PID=0x55DB interface=0x02`；相邻模式 3 为 PID 55DD，不应当成 SPI 使用。该驱动 `:1706` 的 MODULE_LICENSE 为 GPL，但不能据此推定附带闭源用户库的授权。

flashrom [programmers/ch347_spi.c:17](https://github.com/flashrom/flashrom/blob/35c679c7ecd1db67649b950ee0b0b4f74a540ef1/programmers/ch347_spi.c#L17)、`:30`、`:32` 确认 T 芯片 interface 2、VID/PID 1A86:55DB，并明确 HID 尚未支持。端点见 [include/ch347_spi.h:22](https://github.com/flashrom/flashrom/blob/35c679c7ecd1db67649b950ee0b0b4f74a540ef1/include/ch347_spi.h#L22)：OUT `0x06`、IN `0x86`，传输函数为 libusb_bulk_transfer。Android 应枚举并验证实际 interface/endpoint descriptor、direction、type，不要只按接口数组下标或 VID 判断，不应 claim UART 接口。

**未确认项**：模式 2 的 PID、接口、HID report ID、report 长度、interrupt/control 报文规则；模式拨码电气/编号与具体模块拨码位置对应关系；实际板卡固件版本是否保持相同描述符。网上常见数值未在本次核验到一手证据，因此不填猜测值。WCH 官网 `https://www.wch-ic.com/downloads/CH347DS1_PDF.html` 本次 fetch 返回 200 但只有站点标题，没有资料正文，不能算读到数据手册。

## 可直接交给 USB 实现者的命令证据

以下行号均为固定版本 flashrom `35c679c7ecd1db67649b950ee0b0b4f74a540ef1`。

通用命令前缀：`u8 command + u16LE payload_length + payload`。这是公开实现中的格式，不是串口 TLV。`include/ch347_spi.h:9` 起定义 C0/C1/C2/C3/C4/CA。

| 命令 | 证据与精确格式 | 边界 |
|---|---|---|
| C0 SET_CFG | `programmers/ch347_spi.c:200`、`:234`：29 字节包，前缀 `C0 1A 00`，26 字节 payload；`:245` 写后读 ACK，`:262` 要求至少 4 字节、命令 C0、状态 byte3 为 0 | 当前示例默认 SPI mode 0，不可原样用于推荐的 ESP32 DMA mode 1，需显式设置 CPHA |
| C1 CS_CTRL | `:66`：13 字节包，`C1 0A 00`，offset3 是第一个 CS 控制字节，offset8 是第二个 CS 控制字节，其余清零 | `include/ch347_spi.h:16`：改变标志 0x80，assert 0x00，deassert 0x40，ignore 0。故主动拉低为 0x80，主动拉高为 0xC0。例：CS0 低/CS1 高为 `C1 0A 00 80 00 00 00 00 C0 00 00 00 00`；相反为 `C1 0A 00 C0 00 00 00 00 80 00 00 00 00`。这些例子是按已读布局推导的向量，尚非硬件通过向量 |
| C3 SPI_IN | `:120`：7 字节请求 `C3 04 00 <u32LE readcnt>`；后续 IN 循环读取 510 字节缓冲；每包是 command/u16LE length/data，`:153` 起检查长度并重组 | 一次 C3 可请求多个 USB 回复包，不等于只允许 507 字节 SPI 事务；本实现不核验每包 command，移植时应补上；不能将 USB 短包自动当作完整 JPEG |
| C4 SPI_OUT | `:85`：每次取最多 507 数据字节，`C4 <u16LE data_len> data`，写后读 4 字节回复 | 示例只检查 USB 错误，没有完整核验回复内容，移植应严格校验和超时恢复 |
| C2 OUT_IN | 仅 `include/ch347_spi.h:11` 确认命令号 | 本次没有取得对应全双工 payload/response 实现，不能猜测；若需要 C2 必须追加核验 |
| CA GET_CFG | `include/ch347_spi.h:14` 常量 | 本次没有完整调用/返回解析证据，不以它冒充固件版本或芯片状态读取 |

C0 绝对包偏移由源码 `:209` 起表格给出：3–4 direction=0；5–6 master=0x0104；7–8 data size=0（8bit）；9–10 CPOL=0 或 2；11–12 CPHA=0 或 1；13–14 software NSS=0x0200；15–16 prescaler=`index<<3`；17–18 first bit=0 为 MSB/0x80 为 LSB；19–20 CRC polynomial 默认7；21–22 读写间隔 us；23 只读时 MOSI 默认字节；24 CS 极性；25–28 保留。**推荐 SPI mode1 时 CPOL=0，CPHA=1，所以绝对 offset11=1。**其它参数需明确赋值、检查 ACK，失败关闭连接，不能静默继续。

CS 控制函数 `:66` 本身不读取回复；不要凭空等待 C1 ACK。`:180` 和 `:195` 演示 CS 保持期间先 C4 后 C3，但这是 flash 芯片访问流程，不能原样套在 ESP32 软件 Slave 上期待同一 CS 内 CPU 处理命令后立即产生新响应。ESP32 事务应按预排队响应、上一请求/下一事务响应语义设计。

### 官方 API 片选语义与包长区别

第三方镜像中旧 WCH 头 [Drivers/Linux/CH34XPAR_LINUX/demo/ch347/ch347_lib.h:8](https://github.com/YTEC-info/CH347-Softwares/blob/main/Drivers/Linux/CH34XPAR_LINUX/demo/ch347/ch347_lib.h#L8) 的 mSpiCfgS：iMode=SPI 0–3；iClock=0..7 对应 60、30、15、7.5、3.75、1.875 MHz、937.5、468.75 kHz；iByteOrder **0=LSB、1=MSB**。此高层值与 C0 SPI_FirstBit 的原始寄存器编码不同。`:15` 的 iChipSelect 要求 BIT7=1，低位 00=CS0，01=CS1，即高层典型值 0x80/0x81；不能把 0x81 当作 C1 控制字节。`:183` 起 SetChipSelect 的低/高字节分别是两个片选；头里用 CS1/CS2 名字，实物用 CS0/CS1，命名差异需明确映射。`:231` 起 CH347SPI_WriteRead 是全双工 API 声明，但并未公开底层 C2 实现。

当前官方头 [lib/x64/static/ch34x_lib.h:205](https://github.com/WCHSoftGroup/ch341par_linux/blob/c8216f2fe39d763d3d71815fd071194d77063981/lib/x64/static/ch34x_lib.h#L205) 包含 ChipMode、fwVer、MaxSPIFreq、MaxSCSChannel 等能力字段，`:221` 后有针对 CH347T 版本的私有参数。这说明不同固件能力需要确认，不应将某一网页频率当作所有版本保证。本次仅用其公开结构证据，没有执行库查询。

flashrom `include/ch347_spi.h:25` 注释明确：USB descriptor 的最大包大小为 512，但 vendor driver 看起来一次最多传 510，留 507 数据字节。**512 是 USB 包/端点证据，510/507 是该实现采用的协议分包上限，均不是 JPEG 上限，也不是官方证明的最大完整 SPI 事务长度。**C3 长度是 u32；实际最大可连续读取长度、双向缓存上限未由本次官方资料确定。旧头的“4096 bytes”在 `:263`、`:279` 属于 JTAG，不能拿来当 SPI 上限。

推荐先用固定、4 字节对齐的有界 SPI 槽，例如 256 字节，C3 请求一整个槽并按响应头重组；这是工程建议，尚未证明该长度/时序在实物上可靠。严格区分 JPEG 分片、ESP SPI 槽和 CH347 USB 响应分包。

## ESP32 SPI Slave 与相机约束

已读取 Espressif 官方 [ESP-IDF v4.4.8 SPI Slave Driver](https://docs.espressif.com/projects/esp-idf/en/v4.4.8/esp32/api-reference/peripherals/spi_slave.html)，适配现有 Arduino 2.0.17/IDF4 系缓存时优先按此版本实现；本机 Arduino 3.3.12 的 IDF5.5.5 头也作了核对。以下来自页面指定小节：

- GPIO Matrix and IO_MUX 表确认 SPI2/HSPI：SCK14、MOSI13、MISO12、CS15；SPI3 引脚与相机占用冲突。无 SD 卡时可以使用 SPI2，quadwp/quadhd=-1，不占用 GPIO16，不增加 READY/GPIO 分配。
- SCLK Frequency Requirements：ESP32 Slave 设计上限 10MHz，要求接近 50% duty；IO_MUX MISO 理想延迟 43.75ns、频率界限 <11.4MHz；GPIO matrix 68.75ns、<7.2MHz；负载、走线会进一步降低。CH347 支持某高速不代表 ESP32 或双板 MISO 总线可承受。初版建议 **3.75MHz、SPI mode1、MSB、8bit**，随后硬件误码测试才能提速；这不是测得吞吐。
- Restrictions and Known Issues：DMA RX 起始地址与长度要 4 字节对齐，主机长度也应为4的倍数；优先 SPI mode1/3。不要照抄 flashrom 默认 SPI mode0。使用 MALLOC_CAP_DMA 的内部 staging 缓冲，不能直接用 PSRAM camera_fb_t.buf 作 DMA SPI 缓冲。
- Transaction Data and Master/Slave Length Mismatches：length/trans_len 是 bit，完成后检查 trans_len；CS 与主机时钟决定真实事务长度。超时不能等同驱动已不再持有描述符。
- Driver Usage / Transaction Interval：使用 queue_trans 与 get_trans_result 成对管理，每个已排队事务最终回收；SPI ISR 在初始化调用所在核执行，不可长期饿死该核。回调是 ISR 上下文，不在其中编码 JPEG、复制整帧或阻塞。
- 官方建议主机在 Slave ready 后再发时钟。没有外接 READY 时可采用常驻预排队、带 magic/序号/CRC/状态的流水查询与有界重试，但**状态查询本身不能神奇解决首次事务或队列空窗**。必须接受无效/旧槽、超时并恢复，适当事务间隙，最终到货验证。不要将内存中的状态改变当成外设已装载完成。

本机头文件进一步证据：

- `<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esp32-libs/3.3.12/include/esp_driver_spi/include/driver/spi_slave.h:73` trans_len；`:76` RX 对齐；`:95` DMA-capable；`:149` ESP32 非字对齐最后一个 word 可能被 DMA 覆写；`:175` 后 get_trans_result 归还事务，`:180` 后强制回收说明。头中 queue_trans 注释有“queue_trans 归还所有权”的明显措辞问题，应以随后 get_trans_result 函数语义理解，不能在排队后修改数据。
- `<USER_HOME>/.platformio/packages/framework-arduinoespressif32/tools/sdk/esp32/include/hal/include/hal/spi_types.h:29` 为 SPI2_HOST，`:82` HSPI_HOST 别名。
- 相机与 SPI DMA 都需要资源；选择 DMA 通道/内存不足时必须检查 spi_slave_initialize 返回值。相机持有帧直到数据复制/传送安全结束后才 fb_return；全局有界帧数并显式丢旧帧，避免无限积压。

### 启动绑带修正

已读取 Espressif [esptool Boot Mode Selection](https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/boot-mode-selection.html) 的 GPIO0、GPIO2、Other Pins：

- GPIO15/MTDO 低会**静默 ROM 启动日志**，不能推出“必定启动失败”。旧资料 `casio_ai_backpack/ESP32-CAM_引脚资料.md:95` 附近说法错误，不应复制；本次不改原文件。
- GPIO12/MTDI 高可能令 VDD_SDIO 选到1.8V，使使用3.3V Flash的板无法正常启动；作为 MISO 时尤其检查复位期间总线外部上拉和其它 Slave 驱动，不仅检查固件运行时。
- GPIO2 低/悬空是进入串口下载模式的要求；GPIO0高的正常启动忽略 GPIO2，旧文档将其概括成所有正常启动要求不准确。
- GPIO0 低复位进入下载，高为 Flash 启动。本项目相机正常工作占 GPIO0，不用它作 READY。

未选中 MISO 三态、复位/掉电状态 MISO、两块板互相回灌、CS初始电平、3.3V逻辑、双板5V供电预算与USB线压降均未测。建议到货时逐板验证再共总线；若三态不可靠，需要硬件隔离，不可宣称靠协议已解决。GPIO16/PSRAM、GPIO4灯负载按任务边界避用，不从本图猜测 CH347 GPIO 可任意复用。

## Cymple 相机源码与真实可复用范围

- `_research_Project_Cymple/esp源代码/src/camCfg.h:7` 起：PWDN32、XCLK0、SCCB26/27、D7..D0=35/34/39/36/21/19/18/5、VSYNC25、HREF23、PCLK22。与任务给出的占用一致。
- `camCfg.h:24` XCLK20MHz；`:28` JPEG；`:29` 初始化VGA；`:31` quality7；`:32` 双帧缓冲；`:33` CAMERA_GRAB_LATEST。
- `_research_Project_Cymple/esp源代码/src/esp32cam.cpp:37` camera init，`:53` 自动曝光、`:57` 自动增益，`:68` 运行时改 QVGA、`:69` quality7。不得只看 camCfg 的 VGA 就声称最终传 VGA；也不能把自动曝光称为双目固定同步曝光。
- `esp32cam.cpp:79` 真实 fb_get；`:93`、`:99` fb_return；`:87` 以后无线缓冲不足的提前 return 路径没有 fb_return，可借鉴采集但不复制该资源泄漏。此处是静态阅读发现，未运行复现。
- `esp32cam.cpp:106` 后的 sendByUsb 是 `Serial.write` 封装；它不是原生 ESP USB camera，也不是 CH347 SPI。`:119` 后是 UDP 分片参考，不应保留为新固件 Wi-Fi 主链路。
- `esp源代码/platformio.ini:11` env esp32-cam、espressif32、Arduino、board esp32cam，未固定 platform 版本。`src/camCfg.h:4`、`src/esp32cam.cpp:6` 引用 config.h；`rg --files _research_Project_Cymple/esp源代码 -g 'config.h' -g '*config*'` 本次无输出。旧工程缺生成/私有配置，不能声称直接可构建；新项目独立提供左右眼配置和固定依赖即可绕开，不修改旧工程。

时间戳：已核对 `<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esp32-libs/3.3.12/include/espressif__esp32-camera/driver/include/esp_camera.h:171` 及旧 PlatformIO `esp_camera.h:169`，camera_fb_t.timestamp 注释为 **Timestamp since boot of the first DMA buffer of the frame**。它是每块 ESP 自己开机后的首 DMA buffer 时间，既非跨板共同基准也不是传感器曝光中点。应携带 eye、boot/session id、frame counter、该时间和语义标签。跨眼比较必须经 RTT/多次样本校准到 Quest 单调时钟并附误差界；未校准时只可按 Quest 接收时刻做降级配对，标记其包含轮询和链路延迟，禁止直接减两板 timestamp 声称曝光差。此处映射机制是实施建议，没有已测精度。

本次职责只检查固件，未核验 PC 解算输入/heartbeat 的全部协议；其它子任务需据 PC 源码核验，不能把本文件当作兼容性通过证据。

## 实际执行的工具链检查

| 精确命令 | 本次结果 |
|---|---|
| `command -v pio platformio idf.py python gh` | 仅发现 WindowsApps/python 与 GitHub CLI/gh；pio、platformio、idf.py 未在 PATH；不能据此断言整机没有SDK |
| `<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe version` | `arduino-cli Version: 1.5.1 Commit: 01f3d4f2b Date: 2026-06-05T10:22:12Z`，通过版本查询 |
| `<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe core list --config-file <TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml` | esp32:esp32 已装3.3.12、esp8266:esp8266 3.1.2，核心枚举通过 |
| `<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe board details -b esp32:esp32:esp32cam --config-file <TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml` | AI Thinker ESP32-CAM、FQBN esp32:esp32:esp32cam；可选择 FlashMode=dio、FlashFreq=40，默认 qio/80；通过板型查询，未构建 |
| `<TOOLS_DIR>/python/cpython-3.12.14-windows-x86_64-none/python.exe -I -m platformio --version` | `No module named platformio`，此 Python 无模块；失败，未安装依赖 |
| `rg -n 'version' <USER_HOME>/.platformio/platforms/espressif32/platform.json <USER_HOME>/.platformio/packages/framework-arduinoespressif32/package.json` | 缓存 platform6.9.0、framework3.20017.241212+sha.dcc1105b（Arduino2.0.17系）；缓存存在不代表CLI可运行 |
| `rg -n 'CONFIG_IDF_TARGET|ESP_IDF_VERSION_' <TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esp32-libs/3.3.12/include/esp_common/include/esp_idf_version.h` | 本次读取宏为 IDF5.5.5；不要混用旧 IDF4 SPI 结构扩展字段与新核心 |

可供固件实现者使用的构建入口：`<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe compile --fqbn esp32:esp32:esp32cam:FlashMode=dio,FlashFreq=40 --config-file <TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml --build-path <CACHE_DIR>/cymple_ch347_bridge/<left-or-right> <实际新建sketch目录>`。**这只是基于本次枚举确定的命令形式，未执行**；左右眼宏/路径必须按后续真实项目确定。DIO/40可作保守缺省，旧引脚文档声称所有板都不支持 QIO，本次没有证据作普遍结论。

本次未运行：ESP32固件编译、左右眼二进制检查、APK构建、单元测试、golden vectors、集成测试、USB枚举、SPI逻辑分析、相机输出、断插测试、实测延迟。原因是本子任务明确只做勘察、没有实现源码且无硬件，不能借用其它会话历史结果冒充当前通过。

## 缺口处理与回滚

1. 模式 1 已有可实现命令证据，可继续真实 USB 编码、严格响应解析、双CS公平轮询和无硬件录制回复回放；对不支持的模式 fail closed 并诊断。模式2支持需额外HID证据，当前不能声称实现。
2. C2全双工报文尚缺，不阻塞 C1+C3 预排队状态/数据槽读取；需要让固件状态机能够靠读槽推进，而不是依赖未经确认的全双工上行命令。若必须主机写命令，可基于 C4 单独事务并在后续 C3 获取响应，但需设计明确的事务排队和超时恢复。
3. 官方完整SPI最大事务长度未确认，保持小且有界的4字节对齐槽，不采用JTAG4096作为SPI限制。通过模拟测试报文边界，实物到货再测试片选持续时间和任意USB短包组合。
4. camera库本地可用，选择本机已安装的Arduino核心并固定版本，新项目独立补齐配置；资源回收、DMA、ISR、超时、启动strap靠源码检查和编译先验证，电气待测不会阻塞软件。
5. 本次只新增这份 Markdown；回滚仅删除 `cymple_ch347_bridge/docs/firmware_usb_evidence.md`（父目录非空时保留）。没有改动casio/Cymple旧工程，没有安装、commit、push或发布。
