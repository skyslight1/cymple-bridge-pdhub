# 中文安装、接线和诊断

这些是设备到货后的操作步骤，本次未执行任何备份读闪存、刷机、adb安装、设备枚举或真实Cymple探测。软件最终验收待总控；先完成 [BUILD](BUILD.md) 软件门禁，再逐项填 [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md)。所有示例 IP/串口/序列号都必须替换为实值。

## 1. 准备与断电接线

准备两块 AI-Thinker ESP32-CAM+OV2640、CH347T双CS模块、Quest USB Host连接、3.3V逻辑USB-UART、合适的双板5V电源、万用表/示波器/逻辑分析仪。无SD卡。相机固定占GPIO0/5/18/19/21/22/23/25/26/27/32/34/35/36/39；不使用GPIO16（PSRAM风险）、GPIO4（灯负载），不增加READY或臆造CH347 GPIO。

|CH347实物标记|左 ESP32-CAM|右 ESP32-CAM|说明|
|---|---|---|---|
|SCK|GPIO14|GPIO14|SPI2共时钟|
|MO|GPIO13|GPIO13|Master Out → Slave MOSI；按实际模块标记/手册核对|
|MI|GPIO12，经隔离评估|GPIO12，经隔离评估|Slave MISO → Master In；未验证三态前不直接并接两路输出|
|CS0|GPIO15|不接|左眼，固件eye0|
|CS1|不接|GPIO15|右眼，固件eye1|
|GND|GND|GND|共地；电源回路按实测设计|

**共 MISO、绑带、供电全部未验。** 先只接一块板，检查未选中、复位及掉电时MISO是否高阻，再接第二块。不能只检查运行中CS高：复位期间GPIO12被外部拉高可能将VDD_SDIO选为1.8V，导致3.3V Flash不能启动。若不能证明所有状态无争用/回灌，需每路带三态OE的硬件缓冲或隔离，OE由对应片选并结合电源/复位状态安全控制，实测后才能共总线；本项目没有已经验证的缓冲器型号、电路或上电时序，不把“加缓冲”当作已解决。

ESP32板用稳定5V供电，SPI/UART保持3.3V逻辑，禁止把5V信号接GPIO；不假定CH347 3.3V脚、Quest USB或USB-UART能承担双相机负载。核对电源额定、双板峰值、线缆压降、地弹跳、USB反向供电与电源并接。短线起步，未通过单板验收前不加第二板。

GPIO15拉低通常静默ROM启动日志，**不是“必定无法启动”**；应用Serial日志与ROM日志不同。GPIO0低复位为串口下载，高为正常Flash启动，相机正常使用GPIO0。下载时GPIO2需低/悬空；正常启动不要套用下载限制。依据 `docs/firmware_usb_evidence.md:112-130` 所引 Espressif官方文档。旧casio说明只读且有已知错误，不直接照搬。

CH347T断电后按**实物手册/拨码丝印**选芯片模式1；本轮没有核验拨码编号/ON方向，不能给出通用拨码组合。重新上电后必须看到 VID1A86/PID55DB、interface ID2、bulk OUT06/IN86；不符则停止。芯片模式1与SPI mode1独立：本项目SPI为CPOL0/CPHA1、MSB、3.75MHz起步、CS低恰好2048时钟、同一CS释放后至少2ms。模式2 HID/JTAG/串口不支持，不安装串口库冒充SPI驱动。

## 2. 备份与刷入左右固件（仅到货后）

1. 每块板单独贴左/右标签，记录原固件/Flash容量/串口和供电。断开CH347与另一块板，USB-UART TX→U0R(GPIO3)、RX←U0T(GPIO1)、共地，使用3.3V逻辑。相机板5V电源另按实测供应，不并接两个电源输出。
2. GPIO0接GND，复位/重新上电进入下载模式。先备份，确认文件存在且保存SHA256后再刷；备份含板内配置，应只保存在本地。以下COM7仅示例，先用实际工具识别容量，不直接假设所有板4MB；示例备份长度0x400000仅适用于确认4MB的板，其它容量必须改成实际完整字节数。本轮运行read-flash帮助确认SIZE要求整数，不使用未经帮助确认的ALL别名。

```bash
<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esptool_py/5.3.1/esptool.exe --chip esp32 --port COM7 flash-id
<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esptool_py/5.3.1/esptool.exe --chip esp32 --port COM7 read-flash 0 0x400000 <CACHE_DIR>/left-before-bridge.bin
```

3. 当前构建配置为4MB/DIO/40MHz；若实际容量或硬件不符，停止并交固件负责人调整，勿硬刷。核对该眼 `firmware/out/release/<eye>/manifest.json` 的 eye_id、源码和产物hash。优先用同目录完整merged镜像，**应用 `.ino.bin` 不能写到0地址**。本机实际release的 `flash_args` 为bootloader0x1000、partitions0x8000、boot_app0 0xe000、应用0x10000（`<CACHE_DIR>/cymple_ch347_bridge/firmware/release/left/flash_args:1-5`）；merged写到0包含这些内容，勿混用另一眼/另一构建的分区。

```bash
<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esptool_py/5.3.1/esptool.exe --chip esp32 --port COM7 --baud 115200 write-flash --flash-mode dio --flash-freq 40m --flash-size 4MB 0x0 cymple_ch347_bridge/firmware/out/release/left/left.ino.merged.bin
```

右板将串口改为右板实际串口，路径改 `firmware/out/release/right/right.ino.merged.bin`。以上 esptool5.3.1命令为待执行步骤，本轮未运行其设备操作，实际到货先用 `--help` / 子命令 `--help`确认工具支持。不要执行erase-flash作为常规安装步骤。

4. 断电，移除GPIO0-GND下载跳线，再上电。115200串口应输出 `CSB1 eye=0/1 ... mode1 SLOT=256 ... ARRIVAL_ONLY UNKNOWN`；观察 CAMERA_INIT_ERROR、DMA_ERROR、DRAINING等。先确认单板正常再接SPI。只出现启动串口不代表JPEG/DMA/SPI已通过。自测镜像仅用于有记录的设备测试，编译期static_assert不等于串口出现CODEC_SELFTEST PASS。

## 3. 安装 APK 与 Quest 设置（仅到货后）

在Quest系统允许的开发者/调试流程完成后，将Quest接PC并只授权自己的PC；本项目不替用户启用开发者账户或更改系统策略。

```bash
<TOOLS_DIR>/ADB/adb.exe devices
<TOOLS_DIR>/ADB/adb.exe -s QUEST_SERIAL install -r cymple_ch347_bridge/android/out/cymple-ch347-bridge-debug.apk
<TOOLS_DIR>/ADB/adb.exe -s QUEST_SERIAL shell am start -n org.cymple.ch347bridge/.MainActivity
```

安装前按BUILD验证签名；debug APK不能发布。如果签名不匹配，不要覆盖用户证书；先导出诊断和记录地址，按ROLLBACK卸载测试包后重装。安装成功也不代表Quest运行通过。

Quest连接自身5GHz Wi-Fi，并确认可达PC；PC可有线连接同一局域网，不要求PC也是Wi-Fi。UI频段信息可能因权限/系统限制显示未知，不能据未知声称5GHz已连接。禁止改成ESP Wi-Fi主链路或Quest USB网络共享。

打开「Cymple CH347 Bridge」，填写PC实际IPv4或可解析到IPv4的hostname及23310端口。先选择「模拟USB相机」验证网络；实际相机时取消模拟。默认「严格ACK模式」开启，拒绝未经硬件验证profile，这是预期行为。到货需要受控实验时，记录模块身份/ACK时序后显式关闭严格模式，再点击「开始 / 显式重新连接」并批准该CH347 USB授权。此动作接受 `ACK_BOUNDARY_EXPERIMENTAL`：C0累计4..29字节、100ms静默、1000ms截止，不能证明任意迟到ACK安全。当前UI没有quiet/deadline调节项，不假称可在界面改参数。

Android33+先处理通知权限；拒绝时当前实现不启动服务，先启用通知再点开始。合法启动的connectedDevice前台服务在Activity离开后尝试继续；有通知「停止」和Activity「停止并释放USB/网络」。系统仍可终止服务，Quest USB权限回调、休眠、与VR应用共存均待验。拔插或网络改变后默认回到页面显式开始，重新建立session；不要期待无提示后台自动恢复。

## 4. 启动 PC 与受控 Cymple 验证

先记录PC本机IPv4与Quest IPv4。在现有Cymple正常环境，由操作者自行启动App；本轮文档任务未执行App。关闭同flag的原无线相机/其它发送源，必要时等待旧源约5秒地址门控过期（精确策略未运行确认）。先只观察heartbeat，不发图；probe与receiver不要同时占用23302。

```bash
python -I cymple_ch347_bridge/pc/run.py probe-cymple --observe-heartbeat-seconds 10 --heartbeat-local-address <PC_IP> --diagnostics cymple_ch347_bridge/pc/out/probe.jsonl
```

将 `<PC_IP>` 替换为**PC实际本机单播IPv4**。退出probe后：

```bash
python -I cymple_ch347_bridge/pc/run.py receive --listen 0.0.0.0:23310 --allow-source <QUEST_IP> --heartbeat-local-address <PC_IP> --cymple-target 127.0.0.1:23303 --heartbeat-bind 0.0.0.0:23302 --diagnostics cymple_ch347_bridge/pc/out/receive.jsonl
```

`<QUEST_IP>` 替换Quest实际IPv4；配置 `--allow-source` 后替代默认loopback，可重复添加明确来源。本版本未自动完整枚举Windows本机接口，记录 `LOCAL_ADDRESS_DISCOVERY_INCOMPLETE`；显式地址移除/网卡切换后停止并重配，不会自动撤销旧显式地址。不要填子网、广播或远端地址冒充本机。网络不通先查来源白名单、AP客户端隔离、路由和现有Windows防火墙；程序不自动修改防火墙。需要规则时另按系统管理流程只放行可信局域网UDP23310及必要本机heartbeat，勿开放公网。

缺heartbeat默认不向App转发；`--allow-no-heartbeat`仅用于记录明确的诊断绕过，不是默认安装选项。JPEG发23303；22999为解算输出，不能发JPEG。可用 `probe-cymple --send --fixture <合法JPEG> --observe-heartbeat-seconds 10 ...` 显式受控送左右图，但8×8 tiny.jpg仅测试传输，不能证明眼部模型解算。App验收需真实合适眼图、左右画面更新和解算输出同时留证，UDP sendto成功/独立oracle通过不算App通过。

## 5. 诊断与停止

|现象/事件|先检查什么|
|---|---|
|NO_CH347T_MODE1_DEVICE / NO_SUPPORTED_CH347T_MODE1_DEVICE|供电/Host连接/实际芯片模式/VID PID接口端点；不切未证实HID|
|WAIT_PERMISSION长期不变|Quest授权窗口、实际hasPermission与设备快照；导出 `PERMISSION_CALLBACK_PROFILE_UNVERIFIED`，不盲目放宽receiver导出|
|严格ACK拒绝 / USB_CONFIG_ERROR / LATE_CONFIG_BYTES / CONFIG_POLLUTION_ERROR|保存ACK分片/累计长度/时间，核对实物profile；连续污染停ERROR，不无限点击重试或扫描magic|
|CAMERA_INIT_ERROR / CAPTURE_ERROR / OVERSIZE|PSRAM、相机排线/板型/供电、JPEG长度；固件超65535整帧丢弃|
|DMA_ERROR / POISONED / DRAINING|真实CS时钟数与波形、预排队空窗；无主机读取可能有限持有在途buffer，不能强行释放driver-owned内存|
|SPI CRC/slot错误或仅一眼工作|CS映射、该眼状态、2ms gap、三态/线长；先恢复单板验证|
|HANDSHAKE_TIMEOUT / 无DATA|PC监听、Quest源白名单、IPv4与端口、网络变化；旧会话需超时或停止清理|
|无CYMPLE_FRAME_SENT|完整JPEG/配对/heartbeat门控；看PAIR_WAIT_TIMEOUT和FRAME_COMPLETE trace|
|已发送但App不显示|记录DLL身份、heartbeat来源、源地址竞争和App通道；不可把sendto当显示成功|

Activity「导出诊断」走系统文件选择器，保存最多300条内存日志；PC JSONL含源key、时戳、CRC、Cymple flag/index关联，诊断文件每次启动同路径会覆盖，应先另存。不要在日志复制用户密钥或旧模型解密材料。同步始终 `ARRIVAL_ONLY / UNKNOWN`，不跨ESP相减capture_us、不将Quest时钟减PC绝对钟。

停止时先点Quest停止，确认通知/USB/网络释放，再Ctrl+C结束PC receiver，最后断开模块和板卡电源。后续卸载、恢复固件见ROLLBACK。
