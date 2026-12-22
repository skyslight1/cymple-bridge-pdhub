# 完整实施与验收计划

冻结日期：2026-11-12。本文与`PROTOCOL.md`为本轮指定交付。本轮职责是协议与工程分工，**本轮未实现业务程序、未编译APK/固件、未运行三端测试**。下列程序、脚本、测试入口是后续子智能体必须实际创建并执行的工作约定，不是现有文件清单或通过声明。总控只编排，所有应用代码由工作流子智能体编写（任务明确要求）。开发板未到，不刷机、不声称实测延迟。整个软件任务不能以本文存在即视为完成。

## 依据、复用和当前状态

本轮完整读取`docs/firmware_usb_evidence.md`与`docs/pc_toolchain_evidence.md`。关键依据：前者`:58`–`:89`（模式1身份、C0/C1/C3及包长）、`:95`–`:108`（DMA/Slave队列）、`:112`–`:130`（strap/相机/时间）；后者`:43`–`:76`（Cymple严格V2、heartbeat）、`:82`（完整推理链未证实）、`:100`–`:144`（工具）。行号按本轮Read工具显示，工具出现0基行号时以附近原文为准。

本轮使用deja-history技能，经`deja recall "Cymple CH347 SPI" --limit 2`取得两个历史条目，终端中文存在乱码；仅作为定位索引，不据其扩大结论。既有工具采用已安装gh、Python标准库、ArduinoCLI、JDK、Android SDK，不导入新插件。实际执行`gh search repos CH347 --limit 3 --json fullName,description,url`命中WCHSoftGroup/ch347、AIOT-CAT/xvcd-ch347、YTEC-info/CH347-Softwares；随后`gh api repos/flashrom/flashrom/contents/programmers/ch347_spi.c?ref=35c679c7ecd1db67649b950ee0b0b4f74a540ef1 -H 'Accept: application/vnd.github.raw+json'`读到源码和SPDX GPL-2.0-or-later。未下载执行外部代码或安装依赖。

采用范围：camera用本机Arduino核心自带驱动，通过公开API调用；CH347模式1wire参考上述固定版本flashrom，Android用系统UsbDeviceConnection重新落地，不引入libusb/串口库。Cymple仅使用已核验UDP输入，不复制闭源DLL/模型/逆向密钥，不捆绑现有安装。若复制/移植GPL代码，项目新增代码统一GPL-3.0-or-later，许可证负责人保留上游SPDX、作者及对应源码说明；此选择兼容证据中的GPLv3与GPL-2.0-or-later，不把未知许可SDK库引入APK。依赖版本、来源、许可、是否联网/外发记录到THIRD_PARTY_NOTICES；测试相机图片默认不外发，运行中只发配置PC。

## 目录所有权（并行开发不得越界）

|负责人/子任务|独占写入目录或文件|交付内容|
|---|---|---|
|协议与工程负责人（本角色）|`docs/PROTOCOL.md`、`docs/IMPLEMENTATION_PLAN.md`|公共契约、变更审查；其它开发者读不改|
|固件开发者|`firmware/**`|左右sketch、共享camera/DMA/SPI实现、左右构建脚本与固件单测/自测|
|Android开发者|`android/**`|纯Java应用、核心库、Manifest/UI/service、USB驱动、模拟源、构建/主机JVM测试|
|PC开发者|`pc/**`|Python标准库适配器、CLI、重组/配对、Cymple出口/heartbeat、回放、PC单测|
|协议与集成测试开发者|`protocol_tests/**`、`tools/**`|公共golden fixtures、独立参考codec、故障注入、跨端/端到端测试与汇总命令|
|文档/集成开发者|`README.md`、`LICENSE`、`THIRD_PARTY_NOTICES.md`、`docs/BUILD.md`、`docs/INSTALL_ZH.md`、`docs/HARDWARE_ACCEPTANCE.md`、`docs/ROLLBACK.md`|中文可重复操作文档、许可/产物清单及硬件验收表|
|证据原作者|`docs/firmware_usb_evidence.md`、`docs/pc_toolchain_evidence.md`|保留原始勘察，不由实现者覆盖；增量结论写自己目录测试日志|

旧工程、`_research*`、`casio_ai_backpack`、`<CYMPLE_INSTALL_DIR>`、历史逆向目录均只读。构建/模拟日志和产物只在各目录`build/`、`out/`或`<CACHE_DIR>/cymple_ch347_bridge/`，不将下载源码作为脚本工作目录。新下载/解压各用D盘新空目录；读取下载资料Python用`-I`，脚本放自有工程tools而非下载目录。不得commit/push/发布，不修改防火墙/凭据/系统工具。回滚仅删除本项目新增文件和测试输出；不删除既有缓存或其它工程。

## 共同接口与固定入口

wire全部以PROTOCOL为准：256字节SPI槽、96字节UDP头、12字节Cymple头；全部LE；帧<=65535；初版不依赖C2/C4、HID、READY。公共fixture由测试开发者维护，各端不能自己生成“预期结果”再测试自己。

- 固件`firmware/common/`包含camera、spi_slots、crc32、配置；`firmware/left/left.ino`与`firmware/right/right.ino`只是眼配置薄入口（可共享源，禁止两份逻辑分叉）。提供`firmware/build.py --eye left|right|all`，内部调用本机ArduinoCLI，固定核心3.3.12、DIO/40MHz、D盘build路径，输出独立left/right bin与版本/eye清单。脚本若核心版本不符明确失败，不自动刷机。测试构建可选`--codec-selftest`，只编译自测不声称运行。
- Android package固定`org.cymple.ch347bridge`。公共Java核心与Android API分离：`SpiSlotCodec`、`Ch347Packets`、`UsbReplyAssembler`、`EyeScheduler`、`SpiFrameAssembler`、`NetworkCodec`、`BridgeSession`、`BoundedFrameQueue`。`Frame`含eye/boot/frame/jpeg/captureUs/relayFirstUs/relayCompleteUs/uncertainty，不把capture替换为到达时间。`UsbTransport`只抽象read/write/close，真实实现必须调用UsbDeviceConnection，模拟实现只在显式Simulation模式。`android/build.py --debug --offline`输出`android/out/cymple-ch347-bridge-debug.apk`；`android/run_tests.py`跑全部纯Java核心测试，失败非零；`android/vector_cli.py --vectors <path> --out <path>`编译/运行Java codec入口用于跨语言检查。
- PC包固定`pc/cymple_bridge/`（独立于站点包，无pip依赖）。`pc/run.py`是`python -I`可运行的入口，自行把**可信的工程pc目录**加入sys.path；不能依赖Python默认cwd导入行为。子命令`receive`、`simulate`、`replay`、`probe-cymple`、`vector-codec`。`receive --listen 0.0.0.0:23310 --cymple-target 127.0.0.1:23303 --heartbeat-bind 0.0.0.0:23302 --diagnostics <jsonl>`，缺省不自动发送广播。`simulate --target 127.0.0.1:23310 --fixture <jpeg> --duration 5`走完整握手而非绕过接收层。`probe-cymple`默认dry-run，`--send`显式发送正常JPEG，不向真实App注入畸形包。`pc/run_tests.py`用unittest discovery跑整个pc/tests并处理-I import path。
- 测试统一入口`tools/verify.py --suite protocol|pc|android|integration|all-software`；真实缺少入口/工具必须FAIL或NOT_RUN，不能变成空测试成功。`protocol_tests/run.py --suite all`运行全部参考codec、golden、边界及故障；`protocol_tests/cross_language.py --vectors protocol_tests/vectors/golden-v1.json --android-java --pc-python --firmware-build-check`验证Java/Python编码解码、固件fixture静态自测编译，明确最后项只编译不是执行固件。`protocol_tests/integration.py --duration-seconds 5 --fault-profile all --output <json>`完整模拟网络链路。

上述具体类可内部拆分，CLI参数与产物名为交付接口；若实现者发现工具限制必须修改入口，应先报告负责人更新契约，不能留下文档不可执行命令。所有跨目录调用只读公共fixture/构建产物，不修改另一人的源。

## 固件工作包（必须完成真实相机与DMA）

F1：独立固定camera引脚、JPEG/QVGA/quality7/自动曝光；左右eye编译常量，禁用Wi-Fi业务及SD；每次fb_get所有路径fb_return一次，init/capture错误输出合法STATUS。frame/boot生成与超长拒绝、首DMA时间语义都实际编码。

F2：SPI2原生14/13/12/15、mode1、内部MALLOC_CAP_DMA staging、4字节对齐、256字节定长、queue_depth2、trans_len位单位检查；实现descriptor所有权与get_trans_result成对归还，ISR只通知。必须实现独立reserved/committed游标及descriptor固定frame/offset记录，queue成功才推进reserved、完整回收才推进连续committed。短/长事务整帧POISONED，停止构建该帧新片，安全排空所有在途descriptor后才return current framebuffer；取消LAST复制后提前return选项。不得回退覆盖仍归驱动的槽或超时强制free，无主机读取时允许有限持有DRAINING。禁止SPI DMA读PSRAM，错误状态/排空状态可诊断。依据本轮读取`<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esp32-libs/3.3.12/include/esp_driver_spi/include/driver/spi_slave.h:151`–`:180`，queue持有及get_result最终归还是硬约束。

F3：latest邮箱及current有限帧状态机，正常/无帧/错误都持续预排队；无READY的旧槽/空窗容错与复位日志；帧长、序号、CRC、status/drops全部编码。按PROTOCOL只读推进，不能等主机给同事务命令。实现者必须用队列状态断言/自测证明“回收前不改buffer”，不能靠编译通过代替所有权检查。

F4：左右均实际编译；生成bin、map、版本/eye/引脚/IDF信息。自测包含CRC、槽序列、失败释放、大小边界。没有硬件时固件执行状态NOT_RUN；可用交叉编译selftest与Java/Python执行向量替代部分codec验证，不能说ESP跑过测试。

## Android工作包（必须交可安装APK）

A1：采用现有Java21/Android34工具，minSdk26、targetSdk34基线。纯Java无需NDK/kotlinc/.NET，USB host feature、INTERNET、FOREGROUND_SERVICE、FOREGROUND_SERVICE_CONNECTED_DEVICE、通知权限及必要唤醒权限按系统要求声明。前台服务类型connectedDevice，用户在可见Activity授权USB并启动服务，持久通知有停止动作。Android版本的通知/前台服务限制必须对照本地SDK/Manifest构建错误核验，Quest特定系统行为到货待测。

A2：真实UsbManager枚举/权限/attach/detach，验证mode1 descriptor并claim interface2；单线程串行C0/C1/C3，健壮处理short read/OUT短写、分包、超时和finally CS高；mode2与未知descriptor明确提示“不支持，切芯片模式1”。按PROTOCOL实现connection_generation、唯一request token、设备快照、串行状态机，停止/detach先失效代次再close，晚到授权/I/O不得复活连接。权限拒绝不自动再弹，授权后重查hasPermission/枚举/descriptor；target34 PendingIntent显式包/可变性、私有与系统receiver分离和注册flags必须实际编译/核验，尚未实机验证的profile明确提示。C0配置实现100ms静默/1000ms总截止、最多29字节的实验排空，分段ACK与迟到extra有唯一成功/失败预期；严格模式拒绝未验证profile，连续污染停ERROR，不能猜length或扫描同步。所有原始descriptor/配置时序诊断不得包含密钥。

A3：左右单槽交错调度、独立退避、2ms同CS间隔、bounded重组和队列、USB读和Wi-Fi发送不同线程；全帧CRC/JPEG检查后走网络握手/分片。UDP目标IP/hostname/port、连接/停止、模拟模式、导出诊断、帧率/丢帧/CRC/队列/会话/同步UNKNOWN状态都有实际界面。禁止仅做“日志Activity”冒充USB应用。Prefs持久保存目标；改目标/网络变化换session。

A4：无推理库；服务保持Activity离开后的工作能力，短时partial wake lock有停止释放，不承诺后台永生，不强制锁定某5GHz AP。显示当前网络和5GHz频段信息（权限不足显示未知），用户确保Quest连5GHz；Wi-Fi与USB并存策略、通知/电池限制写中文文档。不要用Quest USB tether替代本机Wi-Fi转发。

A5：同一调度器接模拟`UsbTransport`，回放C3分包、错序、延迟、断开/重插、camera错误；JVM测试覆盖公平性和bounded队列。产出APK后用aapt2 dump与apksigner verify校验包/权限/签名，安装及Quest真实USB/后台共存均NOT_RUN，直到设备可用。

构建策略：优先现有Gradle8.7，离线探测AGP缓存，失败如实记录。没有AGP时用现有javac+aapt2 compile/link+android.jar+d8+zipalign+apksigner实现`android/build.py`，不得依赖未安装Gradle任务或自动联网安装。签名不得碰用户私钥；若用户debug keystore已有可用且不需凭据才复用；否则默认产出unsigned APK并报告签名门槛，通过授权的临时项目专用debug签名流程后才能标记可安装，不能把unsigned写成安装成功。系统级安装/动用户凭据/不可信代码执行仍禁止；常规已审查构建依赖按任务授权可用，新增下载放D盘。

## PC工作包（必须交真实Cymple出口）

P1：标准库UDP会话挑战/保活/重连、源地址限制、严格96字节头/CRC/长度验证、会话及boot隔离、去重/乱序/重叠冲突拒绝、片位图与内存/过期上限；每眼队列最多2，绝不无界缓存。不把CRC当鉴权。

P2：首DMA本地时钟只透传；按PROTOCOL以relay_first定义30ms候选，完整帧本地完成起默认等待8秒（SPI5秒+网络2秒+1秒余量），候选队列满拒绝新帧，不用50ms或完成时差丢弃合法长伴帧。分别实现SPI idle500ms/lifetime5000ms、网络idle500ms/lifetime2000ms的参数接口/诊断；新覆盖合法片才刷新idle，重复/坏片不刷新，绝对寿命永不刷新。Java负责SPI计时、PC负责网络与配对；双方启动显示预算且严格成对配置校验一致，v1无协商。UNKNOWN标记、每帧一次、严格同步拒绝未映射帧不变。诊断含timeout具体原因、服务10ms预算超限、到达配对差（非曝光差），不比较ESP本地时钟。

P3：Cymple V2准确12字节头、<=1200报文、flag0/1、独立uint8 index、<=65535 JPEG，出口127.0.0.1:23303。heartbeat默认改为0.0.0.0:23302，local-only来源仅loopback及已确认本机单播地址，避免漏收App网卡广播；启动/5秒刷新本机接口枚举。无法可靠枚举时明确不完整，提供`--heartbeat-local-address <IPv4>`，不默认放行整个子网。`--heartbeat-bind 127.0.0.1:23302`仅可选单播诊断，`--allow-no-heartbeat`显式绕过且持续提示。实现`probe-cymple --observe-heartbeat-seconds 10`记录来源/接受拒绝/门控，不发图。真正兼容探测必须记录DLL hash、heartbeat来源/本地目标、左右画面与解算输出；端口占用报错，不自动改防火墙，不能换22999或拿sendto成功当兼容通过。

P4：无硬件模拟源与文件回放，固定随机seed故障注入：掉片/重复/乱序/CRC错/冲突重叠/旧session/旧boot/帧号回绕/丢ACK/超时/单眼卡死/目标变化/队列背压。可用本地许可清晰的微型JPEGfixture，不下载不明图像解码执行脚本。fixture生成如需PIL仅用已存在库，运行应用保持标准库。正常与故障场景都验证内存上限/恢复及无错误帧进入Cymple模拟接收端。

## 公共测试与集成工作包

T1：按PROTOCOL精确向量创建JSONfixture（header hex、payload、expectedCRC、expectedError、来源）。独立Python参考codec不能只调用被测PC codec生成预期；Java/固件共享fixture字节，不共享同一实现。包括CRC正确而flags错、非JPEG ASCII向量，区分字段通过与图像语义拒绝。

T2：SPI模拟器生成预排队槽，允许读到旧槽/全零/短事务，不能同事务解析命令。必测queue_depth2、首槽短传而次槽仍驱动持有：reserved已前移、committed不前移，POISONED排空无覆盖、无提前fb_return、不重发旧帧。虚拟时钟3.75MHz+2ms gap传满65535字节，验证有进度跨500ms仍可完成、无进度500ms到期、重复/坏片不续命、5秒绝对上限；boot切换与slot_seq回绕各有预期。左右100/150槽relay_first相同、完成差>50ms须在8秒内配对，超过等待才丢；队列满须拒新保旧。

USB必测C0 ACK4/29字节与分段片（最后片后100ms静默成功）、不足4/超过29/1000ms无静默失败、静默后迟到extra污染C3失败并清parser；不测试成“任意延迟均支持”。C1/C3 OUT短写、IN逐字节/多包、错误命令、负返回、取消/detach均fail closed；C1不等ACK。每个回放明确generation与是否允许再次请求。权限生命周期必测拒绝、撤销、重插、旧token晚到、detach与grant竞争、停止与I/O返回竞争、Activity离开、前台启动失败、通知拒绝；纯Java验证状态规则，Manifest/aapt2实际编译验证声明，Quest运行仍NOT_RUN。heartbeat模拟含本机接口单播来源的广播路径、远端拒绝、接口移除、发现不完整/显式配置及端口占用；真实App另probe。

T3：跨语言Java encode→Python decode和反向；firmware编译携带同golden静态fixture/CRC自测，若无host C++ compiler，不能声称C++执行通过。全套协议/PC/JVM tests必须实际执行，不只抽一文件；报告命令、退出码、测试数与NOT_RUN。

T4：无硬件端到端：真实Java核心USB模拟源→真实Java网络封装→本机真实Python receiver→Cymple兼容UDP模拟器，至少两眼各5个完整真实JPEG，端到端hash相同、配对/flags正确。另纯Python故障集成覆盖全部fault profile；两者分开报告，纯Pythonloopback不能代替Java参与。APKUI/USB硬件不在模拟通过范围。`integration.py`须启动上述真实子进程并等待清理，端口只用loopback测试分配端口，不占用真实App23303。

T5：汇总构建版本、产物路径/hash、完整命令/stdout关键输出、异常、未验证表。每个子任务把结果写各自`out/`后返回工作流，不能改共同证据文档伪造通过。

## 验收命令计划（均尚未执行）

以下在`<WORKSPACE_ROOT>` Git Bash执行。未来文件未生成前运行只会失败，不能计为测试；实现者必须实际创建入口后逐条执行、修复并回报。

```bash
# 固件：实际调用已确认核心，不刷机
python -I cymple_ch347_bridge/firmware/build.py --eye all
# 对应ArduinoCLI实际编译基础命令（左右分别执行；build.py必须记录实际argv）
<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe compile --fqbn esp32:esp32:esp32cam:FlashMode=dio,FlashFreq=40 --config-file <TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml --build-path <CACHE_DIR>/cymple_ch347_bridge/left cymple_ch347_bridge/firmware/left
<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe compile --fqbn esp32:esp32:esp32cam:FlashMode=dio,FlashFreq=40 --config-file <TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml --build-path <CACHE_DIR>/cymple_ch347_bridge/right cymple_ch347_bridge/firmware/right
python -I cymple_ch347_bridge/firmware/build.py --eye all --codec-selftest

# Android：入口需支持AGP缺失时标准SDK手动构建并给出真实失败
python -I cymple_ch347_bridge/android/build.py --debug --offline
python -I cymple_ch347_bridge/android/run_tests.py
<TOOLS_DIR>/android-sdk/build-tools/34.0.0/aapt2.exe dump badging cymple_ch347_bridge/android/out/cymple-ch347-bridge-debug.apk
<TOOLS_DIR>/android-sdk/build-tools/34.0.0/apksigner.bat verify --verbose cymple_ch347_bridge/android/out/cymple-ch347-bridge-debug.apk

# PC全套：包装入口必须内部unittest discover，不能只跑示例
python -I cymple_ch347_bridge/pc/run_tests.py
# 直接discovery也必须通过；如-I导致import错误修包/入口，不取消隔离
python -I -m unittest discover -s cymple_ch347_bridge/pc/tests -v

# 协议、跨语言、全部无硬件集成
python -I cymple_ch347_bridge/protocol_tests/run.py --suite all
python -I cymple_ch347_bridge/protocol_tests/cross_language.py --vectors cymple_ch347_bridge/protocol_tests/vectors/golden-v1.json --android-java --pc-python --firmware-build-check
python -I cymple_ch347_bridge/protocol_tests/integration.py --duration-seconds 5 --fault-profile all --output cymple_ch347_bridge/protocol_tests/out/integration.json
python -I cymple_ch347_bridge/tools/verify.py --suite all-software

# 受控Cymple兼容探测：先dry-run检查，实际App观察另行登记
python -I cymple_ch347_bridge/pc/run.py probe-cymple --fixture cymple_ch347_bridge/protocol_tests/vectors/tiny.jpg
# 仅在App正常启动、无竞争来源且明确本地测试时加--send；不能以发包成功当兼容通过
```

安装/刷机命令仅写入后续中文安装文档供设备到货使用；本轮不执行adb install、esptool upload。文档须写GPIO0下载与正常启动、恢复原固件/卸载APK/停服务/释放23302端口、USB模式1设置须据实际模块手册核对，不猜拨码位置。

## 本轮实际检查与当前最强验证（首版历史记录，非本次修订重新执行）

|本轮精确命令|实际输出/状态|
|---|---|
|`rg --files cymple_ch347_bridge`|当时仅两份证据文档；两目标文件原先不存在，未覆盖业务修改|
|`python -I -c`对任务六个资料路径逐个`Path.exists()`|六项均True，包括_research_Project_Cymple与两张图片；仅存在性，本轮未看图/测电气|
|`python -I -c`输出sys.version、find_spec('platformio')、Android jar及目标存在性|Python3.14.7，platformio True，ANDROID_JAR True，两目标False；模块存在不是PIO构建通过|
|`<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe core list --config-file <TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml`|esp32:esp32 3.3.12、esp8266 3.1.2；通过核心枚举|
|`javac -version`|javac21.0.10；通过版本查询|
|`rg -n 'fb_get\|fb_return\|uiLength\|uiDataLen\|uiFlag\|uiIndex\|uiTotal\|uiOffset' _research_Project_Cymple/esp源代码/src/esp32cam.cpp`|实际shell使用正则或表达式，命中79/93/99及110..134；仅静态读取camera与UDP字段|
|`rg --files <USER_HOME>/.zcode/commands -g '*deja*' -g '*android*' -g '*build*'`|找到deja.md；未找到可直接复用的Android构建command，未声称完整用户目录审计|
|`python -I -c`使用struct.pack_into/zlib构造SPI/网络/Cymple/C0向量|输出JPEGCRC 0xcbf43926、SPI CRC 51 19 41 72、NET CRC ae 73 4f 4a；另命令正常flags=3输出d7 40 d0 2c；是参考向量运算，不是三端测试|

最终另实际执行了以下布局算术检查（不是业务测试）：

```bash
python -I -c "import struct,zlib; assert struct.calcsize('<4sBBBBHHIQIIIIQIIHH')==60; assert struct.calcsize('<4sBBHHHBBHQQIIIIQQQIIIIII')==96; assert struct.calcsize('<HHHHHBB')==12; assert zlib.crc32(b'123456789')==0xcbf43926; assert (65535+191)//192==342; assert (65535+1103)//1104==60"
```

本轮实际运行的该命令还包含Path.stat输出与PASS文字，断言全部通过，输出`PASS layout sizes: SPI pre-CRC=60, UDP header=96, Cymple=12; CRC check=CBF43926; max fragments SPI=342 UDP=60`。Path.stat确认两指定文件均已创建（当时PROTOCOL 19795 bytes、IMPLEMENTATION_PLAN 20683 bytes，后续文档修订会改变大小）。收尾`deja recall "Cymple PROTOCOL IMPLEMENTATION_PLAN" --limit 1`仅匹配当前任务，没有新增历史决定。

当前能做的最强软件验证是：实际左右交叉编译、Java核心主机执行、标准SDK APK编译/签名检查、Python完整测试及Java→Python→Cymple模拟器集成；需要后续实现才能跑。此处不重复借用证据文档的历史工具成功。当缺AGP，走已审查标准SDK；缺host C++，固件仅交叉编译+静态fixture检查并标C++运行NOT_RUN；缺签名/凭据授权，明确unsigned产物不算可安装APK；缺Quest/双板，USB/SPI电气和后台行为NOT_RUN。测试不得因缺硬件整个跳过软件实现。

## 独立评审整改与本次修订验证

本节为2026-11-12后续修订；此前“本轮”命令表是首版任务历史，不代表本次再次运行。收到任务提供的独立评审后，实际读取当前两份契约/计划及本机spi_slave.h:140–:217；本次只修改这两份Markdown，不写业务程序。开始`rg --files cymple_ch347_bridge`仍仅四份文档，故固件/APK/PC/JVM/golden实现与集成入口不存在，所有这些构建/测试本次均NOT_RUN，不能运行不存在的入口而假装通过。`deja recall "Cymple PROTOCOL timeout heartbeat" --limit 1`返回历史heartbeat条目，仅作索引。

|评审项|冻结修订|后续责任与验收|
|---|---|---|
|P1超时歧义|SPI idle500ms与绝对5000ms分开，合法新覆盖片才续idle；网络500/2000ms；10ms服务预算与超预算诊断|Android+PC实现，测试开发者虚拟钟342槽及重复/坏片不续命|
|P1长短帧配对|relay_first候选，PC完整接收后8秒有界等待，队列满拒新保旧|PC实现；测试100/150槽、同首片、完成差>50ms|
|P1预排队短传|reserved/committed分离、descriptor固定引用，整帧POISONED安全排空，无提前return/回退覆盖|固件实现；测试队列深2首短传与次槽归驱动|
|P1 heartbeat路径|默认0.0.0.0:23302，local-only本机来源，接口发现不完整时显式配置，观察模式|PC实现/Windows接口证据；App实际probe待验|
|P2 C0 ACK|100ms静默+1000ms截止有界排空；实验profile/严格拒绝模式、迟到污染停ERROR|Android实现，测试4/29/分段及迟到边界；实机证据仍缺|
|P2权限取消|generation/token/设备快照状态机、旧回调失效、拒绝不循环请求、前台失败可见|Android实现；纯Java事件竞争+SDK34构建，设备行为待验|

本次实际执行如下命令（算术/静态检查，非业务测试）：

```bash
python -I -c "import math,struct,zlib; n=math.ceil(65535/192); print('slots',n,'lower_bound_us',(n-1)*(2000+2048/3.75),'service_budget_ms',(n-1)*10,'spi_lifetime_ms',5000,'pair_wait_ms',5000+2000+1000); assert (n-1)*10+1000<=5000; assert struct.calcsize('<4sBBBBHHIQIIIIQIIHH')==60; assert struct.calcsize('<4sBBHHHBBHQQIIIIQQQIIIIII')==96; print('layout',60,96,12,'CRC',hex(zlib.crc32(b'123456789'))); from pathlib import Path; print('sdk_sources',Path('<TOOLS_DIR>/android-sdk/sources/android-34/android/hardware/usb/UsbManager.java').exists())"
```

输出`slots 342 lower_bound_us 868231.4666666667 service_budget_ms 3410 spi_lifetime_ms 5000 pair_wait_ms 8000`、`layout 60 96 12 CRC 0xcbf43926`、`sdk_sources False`。另实际执行`python -I -c "import struct; assert struct.calcsize('<HHHHHBB')==12; long_delta_ms=(150-100)*10; assert long_delta_ms>50; assert long_delta_ms<8000; print('PASS Cymple_header=12; unequal_frame_completion_delta_ms=',long_delta_ms,'pair_wait_ms=8000 (budget arithmetic only)')"`，输出`PASS Cymple_header=12; unequal_frame_completion_delta_ms= 500 pair_wait_ms=8000 (budget arithmetic only)`。这是大小/预算算术，非长短帧实际配对测试。SPI及UDP布局assert通过；12是打印的已冻结Cymple常量，本次此命令未assert其calcsize，不扩大通过范围。预算不是实测，10ms服务目标不是CH347保证。SDK sources路径不存在，不等于android.jar不存在；PendingIntent/receiver API尚未本次编译验证。任务提供的评审DLL广播反汇编及flashrom再次读取属于**评审证据**，本次未重做，不标当前通过。

以上修改不改变wire版本/偏移/CRC/golden字节，仅收紧状态语义及默认策略。后续命令仍执行前文全套入口；另新增`python -I cymple_ch347_bridge/pc/run.py probe-cymple --observe-heartbeat-seconds 10`只观察真实heartbeat（本次未运行，入口尚不存在）。跨语言/集成中长等待用虚拟时钟确定性推进，不把5秒实时时长误当能覆盖8秒超时；集成--duration-seconds 5是流生成时长，之后必须允许最多pairWait+netLifetime+1秒的有界收尾与进程清理。

## 到货门槛及最终完成定义

文档开发者必须给出逐项空白验收表：单板先验→共MISO后验；CS0/CS1映射、未选中/复位/掉电MISO三态、GPIO12 strap、GPIO15日志区别、5V供电/3.3V逻辑/压降回灌、USB实际descriptor/mode、256字节完整CS波形、mode1时序/2ms gap/无READY空窗、双眼相机JPEG、断插恢复、Quest Wi-Fi5GHz及后台共存。禁止把未到货项目勾通过；可调整SPI频率/间隔而不改wire，提速须误码记录。

真正软件交付必须具备：左右bin+真实camera/SPI代码；可安装APK+真实bulk驱动/UI/service；PC可运行适配器+真实Cymple协议；模拟源/回放/故障注入；公共golden与完整测试日志；中文安装/接线/到货/回滚文档。真实App左右画面及解算运行验证未完成时，结论只能是“静态协议兼容、模拟通过，App运行待验”。即使App可运行，也不声称硬件吞吐/曝光同步/实测延迟。所有不支持项必须在UI、CLI和结果中可见，而不能以stub/TODO冒充完成。
