# Cymple PC 输入与本机工具链证据

核查日期：2026-11-12。本任务仅勘察并写本文档；其他工程、安装目录和历史分析目录均只读。没有编写业务代码、安装依赖、启动 Cymple、刷机或进行硬件测试。下述静态分析使用现有 `pefile 2024.8.26` 与 `capstone 5.0.7`，通过 `python -I -c ...` 读取 PE 文件；没有加载或执行目标 DLL。

## 结论与实现边界

本机确实已有 Cymple 逆向产物，位于 `<LOCAL_RE_DIR>/`，安装程序位于 `<CYMPLE_INSTALL_DIR>/`。历史工作主要复原了 CYMMDL02 模型容器，并有 UDP 收帧模块和旧抓帧结果。本次进一步直接检查当前 DLL，已经得到 PC 接收器对 JPEG V2 的严格字段验证、左右眼分派和实际 heartbeat 字节证据。不能再以“公开 GitHub 没有 PC 源码”推断本机没有可核验输入。

推荐 PC 适配器在完成新链路自己的 CRC、会话校验、时钟映射和配对后，将每眼 JPEG 封装为 Cymple V2，发送至 `127.0.0.1:23303`；适配器模拟相机一侧的 `23302` heartbeat 接收端。两眼允许共用源 IP：当前 DLL 按 payload 的 flag 选择左右通道。Loopback 真正被 App 接收并进入解算，仍需后续经审查的兼容探测，本文不宣称已通过。Quest 与 ESP 的固定 USB/SPI 拓扑沿用任务要求。

## 历史定位和资料存在性

本次依次运行：

- `deja recall "Cymple 解包"`：命中本次主会话及此前研究，没有直接给出旧解包路径。
- `deja recall "Cymple 反编译"`、`deja recall "Cymple unpack"`：均明确报告无精确匹配，返回的相关性结果不当作已定位证据。
- 有界扫描 `<WORKSPACE_ROOT>`、`<TOOLS_DIR>`、`<DOWNLOADS_DIR>`、用户 Downloads/Desktop，跳过 node_modules/.git/obj/bin/Library/缓存，匹配 Cymple 文件名，定位到 `<WORKSPACE_ROOT>/杂项/cymple-eye-capture`。
- `deja recall "cymple-eye-capture"`：命中 2026-11-08 的模型逆向和收帧工程历史；关键 session 为 `sess_dwf-dwfrun-6febe172-fb86-4adc-9e33-5090cae66b56-actor_1_1`，旧入口会话 `sess_8ab8806f-caa6-45f4-916a-655b476a5ee6` 亦由 `deja recall "cympleface.dll"` 找到。
- `deja recall "Cymple pc_toolchain_evidence"` 在写入前再次执行，未发现改变本任务边界的历史决定。

历史 JSON 搜索曾因输出编码/JSON 格式无法解析；没有据其做否定结论，后续改为普通有界 recall 和文件定位。曾尝试的 `<TOOLS_DIR>/python/python.exe` 不存在，最终使用 PATH 的 `python -I`，实际解释器为 `<USER_HOME>/AppData/Local/Python/pythoncore-3.14-64/python.exe`。

本次 `test -f` 联合检查输出 `All five supplied local material files exist`，覆盖 `_web_ch347t/page.html`、`_web_ch347t/page-text.txt`、`_web_ch347t_pincheck/module.png`、`_web_ch347t_pincheck/labels.png`、`casio_ai_backpack/ESP32-CAM_引脚资料.md`；`ls _research_Project_Cymple` 同时确认该研究目录存在。网页与模块图片只作任务资料存在性确认，不作为 WCH 命令依据。

## 版本和二进制身份

`<CYMPLE_INSTALL_DIR>/version.ini:2` 声明 `App=4.20.0`，`:3` 声明 `Vrcft=1.5.2`（本工具 Read 显示从 0 开始的行号，本文引用按通常从 1 开始计）。本次通过 Python hashlib 读取并输出：

| 文件 | 字节数 | SHA256 |
|---|---:|---|
| `<CYMPLE_INSTALL_DIR>/appCymple.exe` | 18,660,352 | `6ed919e56685237d25d2a51416ee185b9abee75c29e342d2422868dc367178ce` |
| `<CYMPLE_INSTALL_DIR>/cympleface.dll` | 1,487,872 | `1576117c501641dd35fdfc1885dbe41a2ff302458383396b24d476887aa4ddd3` |
| `<CYMPLE_INSTALL_DIR>/cymplepipeline.dll` | 39,424 | `670991719aa509f875be6c35d52e9debcb783fbcc93efee83bbc52ee83c03928` |
| `<CYMPLE_INSTALL_DIR>/imageprovider.dll` | 12,800 | `2b35fa49df3b4a766d975bd5c83b85cd60c8af67a2fbc3d061b7ce07a0c88a1a` |

本次逐字节比较历史 `re/cympleface.dll` 与安装 DLL，输出 `SAME_DLL True`，历史副本 hash 同为 `157611...ddd3`，因此旧模型分析可明确归属当前相同 DLL 字节，不能据此宣称旧分析的所有结论都已重新运行验证。

## 当前 PC 接收器：直接静态核验

目标 `cympleface.dll` 的 ImageBase 为 `0x180000000`。本次用 pefile 的导入表和 `.pdata` 函数范围配合 capstone 反汇编，以下 VA 均绑定上述 SHA256。最初整节线性反汇编漏过部分函数，随后改为按每条 exception-directory 函数范围分别解码，找到真正接收路径；不得仅凭第一次搜索缺失断言没有接收器。

| 证据位置（VA） | 本次读取到的机器码语义 | 可下的结论 |
|---|---|---|
| `0x1800068f6` 至 `0x18000690e` | `mov edx,6; mov r8d,0x5b07; ... call bind@QUdpSocket` | 绑定端口 23303；Qt 特殊地址枚举具体语义未另查 Qt 源码，勿把枚举值直接当作经官方核验的地址名 |
| `0x18005be10`，所属函数 `0x18005bca0` | 调用 `readDatagram`，长度 >=4 后在 `0x18005be56` 调用 `0x18005c390` | 实际 UDP 报文进入下述接收解析 |
| `0x18005c3e8` 至 `0x18005c3f4` | 读取 `u16[+2]`，加 4，与 datagram 字节数严格相等比较 | TLV length 是不含 4 字节 TLV 的长度 |
| `0x18005c517` 至 `0x18005c532` | type=1 或 type=5 跳到 `0x18005cabd` | 支持旧图像和 V2 两种分派；本适配器只需发 V2 |
| `0x18005af65` 至 `0x18005afa1`，函数 `0x18005aee0` | type 必须为 5；报文 >=12；读取 +8 为 u16，要求该值+12 等于报文长度；读取 +4/+6/+10/+11 | V2 payload 长度、offset、total、flag 和 frame index 的布局已由 PC 本身确认 |
| `0x18005afdc` 至 `0x18005affa` | flag<5；dlen 非零；total-1 <=0xfffe；offset<=total；dlen<=total-offset | 可接受 total 1..65535，严格边界条件；新适配器应更早验证并拒绝溢出 |
| `0x18005cad3` 至 `0x18005cb14` | flag 0→通道0，1→通道1，2→通道2，3/4→通道3 | 双眼由 flag 区分，不能靠发送源 IP 区分 |
| `0x18005cb2d` | V2 在入图像处理前调用 `0x1800676f0`，参数含通道和源地址 | 存在来源地址管理/选择门控 |
| `0x18005cb47` | 调用 `0x18005b470`，参数含 flag、解析后的片段结构和源地址 | 收帧进入每设备缓冲处理函数，不能把该函数本身称为神经网络解算 |

当前接收器确认的 little-endian V2 wire layout：

| 字节偏移 | 类型 | 值/含义 |
|---:|---|---|
| 0 | u16 LE | 5 |
| 2 | u16 LE | `8 + fragment_payload_length` |
| 4 | u16 LE | JPEG 片段 offset |
| 6 | u16 LE | 完整 JPEG 长度（1..65535） |
| 8 | u16 LE | 当前纯 payload 长度 |
| 10 | u8 | 0=左，1=右；本工程不发送其他值 |
| 11 | u8 | 每眼 frame index，uint8 回绕 |
| 12 | bytes | JPEG payload |

公开固件提供交叉核验：`_research_Project_Cymple/esp源代码/src/esp32cam.cpp:128` 至 `:135` 设置 type、`uiLength=12+copyLen-4`、flag、total、index、offset、`uiDataLen=copyLen` 并发送 12+copyLen 字节。`wlanMsg.h:38` 的“uiDataLen 含头”注释与实际 PC 和发送代码不符，不能照抄。该头没有 CRC、session、曝光时间戳或双眼同步标记；桥接链路的新字段必须在转成 Cymple 包前验证并保留到本地诊断，不擅自扩展 Cymple 头。

源地址门控函数 `0x1800676f0` 后续区间 `0x180067722..0x180067855` 按通道维护地址和最近时间，出现 `0x1388`（5000）时间比较及 QHostAddress 比较/赋值调用；静态可确认存在约 5 秒的地址保留/切换逻辑，精确抢占策略未完整还原。实际部署应关闭原无线相机流等同 flag 竞争输入，或者等待旧地址超时后再探测。不能承诺任意热切换都马上生效。

## heartbeat：区分当前 App、公开固件和历史工具

当前 DLL 的 `0x18005d410` 构造 heartbeat：`0x18005d440` 将 QByteArray resize 到 4，`0x18005d45b` 向其 data 写入 DWORD 0；`0x18005d5bc`、`0x18005d5e6`、`0x18005d6b2` 均以 `r9d=0x5b06` 调用 writeDatagram。可直接确认当前广播/枚举地址 heartbeat 为 **`00 00 00 00` → UDP 23302**。

公开固件 `wlanMsg.h:5` 至 `:11` 定义 heartbeat type 0、unicast heartbeat type 4、V2 type 5；`wlanMsg.cpp:23` 至 `:28` 对 0/4 更新计时器并记录发送源 IP；`:103` 至 `:105` 把图像发给最近 heartbeat 的 IP:23303。它没有在此分支校验 heartbeat length，因此历史工具用 `00 00 04 00` 也可工作。历史 `tools/cymple_udp.py:22` 至 `:24` 与 `capture_frames.py:19` 至 `:20` 的 heartbeat 为 `<HH>(0,4)`，不能据此覆盖当前 App 实际生成的 `<HH>(0,0)`。

适配器建议：只在自己的 23302 socket 上接收来自 loopback/配置允许主机的 4 字节 type 0/4；兼容 length 0 和历史 length 4，不从 heartbeat 获得推理结果。App 向 23302 发包的确切周期本次未运行验证。公开旧工具的 0.3 秒是该工具自身设置（`tools/cymple_udp.py:117`），不是当前 App 周期证据。

## 解算入口与既有解包内容的限度

`<LOCAL_RE_DIR>/notes.md:3` 至 `:5` 明确记录目标 DLL 和副本；`:113` 至 `:127` 记录历史模型解密、ONNX 检查与产物。历史 model2 为 `input FLOAT[1,3,96,96]`，输出 landmark 16 项与 blendshape 3 项；model0 为 `input FLOAT[1,3,64,64]`、输出 8 项。这些是历史分析记录，本次没有再次执行解密脚本或 ONNX checker。模型容器的密钥/派生材料与本桥接任务无关，不复制到本工程。

本次 PE 导入表直接确认 `cympleface.dll` 依赖 turbojpeg、OpenCV、onnxruntime。实际 JPEG 解码调用为函数 `0x18001e820` 内 `0x18001e8a2→tj3DecompressHeader`、`0x18001e9e9→tj3Decompress8`。已确认 UDP→字段解析→通道/地址门控→每设备接收缓冲路径；**从该缓冲经 worker 到 JPEG 解码再到 ONNX Run 的完整调用链尚未逐层还原**，因此不把符号依赖等同本次实际推理验证。足够可靠的接入接口是上述现有 UDP JPEG 输入，而不是直接调用未公开的 C++ ABI。

`cymplepipeline.dll` 导出 addItems/enter/leave/snapshot 等计数接口，`imageprovider.dll` 导出 requestImage/requestPixmap；单凭其名字不能称为图像解算。公开 VRCFT 模块 `_research_CympleFaceTracking/CympleFaceApi.cs:140` 至 `:157` 解析的是固定长度 blendshape 浮点结果；`<CYMPLE_INSTALL_DIR>/version.ini:3` 标为 VRCFT 1.5.2。UDP 22999 的 VRCFT 输出不能接收 JPEG，也不承担 PC 相机图像解算。

历史收帧模块可借鉴结构，但不能原封不动当新项目稳定接收器：`tools/cymple_udp.py:181` 在 unpack 前缺少长度检查，`:63` 至 `:71` 和 `:88` 至 `:91` 的 0.5 秒残片策略也不是 session 隔离。其模块文档、历史 `frames/summary.json:2` 至 `:15` 记载旧左右帧完成数 256/258；本次只读取该文件，不将旧硬件抓帧算作当前硬件测试。复用应保留 bounded buffer、重复/重叠检测、index 回绕隔离和新链路 session 验证。

## GitHub 复用检索和许可证

本次运行 `gh search repos 'CH347 android' --limit 5 --json fullName,url,description`，输出 `[]`；仅换一次更宽查询 `gh search repos 'ch347' --limit 6 --json fullName,url,description`，命中 WCHSoftGroup/ch347、YTEC-info/CH347-Softwares、i2cy/CH347-HIDAPI 等。没有据零结果断言没有 Android 实现。

官方树 `gh api repos/WCHSoftGroup/ch347/contents` 显示 OpenOCD/FPGA 等目录；这次没有从该树获得 Android USB SPI 官方实现。另读 `i2cy/CH347-HIDAPI` README、requirements、`ch347api/__spi.py` 关键配置代码。API 返回 commit `be30eef5aa1881d476bb63bdebfdff957655e183`，updated_at `2026-11-08T10:12:07Z`、许可证 MIT，依赖 Python>=3.7/hidapi。README 明确仅支持标准 HID 模式，并声明协议从官方演示程序抓包推断；`__spi.py:94` 至 `:114` 提供两个 CS polarity，`:147`、`:164` 提供两 CS enable 方法。该项目可借鉴配置语义，但它不是 WCH 官方 wire protocol，也不是 Android bulk 模式驱动，不足以强制本项目用 HID。没有安装或执行它，没有外发图像。

本地 `_research_Project_Cymple/LICENSE:1` 至 `:2` 为 GPLv3 文本。若复制固件实现需按其许可证处理；本任务仅引用协议证据。历史自写收帧项目未见单独许可证，本次不复制其源码进入新项目。当前 PC 闭源二进制仍由本机安装提供，不能把既有模型逆向产物误标为公开许可的新解算库。

## 本机工具链实查

以下均为本次实际命令输出，不是沿用历史成功记录。

| 命令/检查 | 当前输出与判断 |
|---|---|
| `python -I -c "import sys;print(sys.executable);print(sys.version)"` | Python 3.14.7，MSC v.1944，64 位；可作纯标准库 PC 接收器和 unittest 工具链 |
| `java -version`；`javac -version` | Oracle Java/Javac 21.0.10，可用 |
| `<TOOLS_DIR>/gradle-8.7/bin/gradle --version` | Gradle 8.7，内置 Kotlin 1.9.22，JVM 21.0.10，可运行；这只是版本检查，不是 APK 构建成功 |
| `JAVA_HOME='<TOOLS_DIR>/jdk-25' ...gradle --version` | 失败：invalid JAVA_HOME。目录实际只有 `jdk-25.0.5+8-jre`，无 javac，不可把该父目录设成 JDK |
| `<TOOLS_DIR>/ADB/adb version` | 1.0.41 / 37.0.1-15733141，可用；未连接/枚举 Quest |
| `<TOOLS_DIR>/android-sdk/build-tools/34.0.0/aapt2.exe version` | 2.19-10229193，可用 |
| `<TOOLS_DIR>/android-sdk/build-tools/34.0.0/d8.bat --version` | D8 8.2.2-dev，可用 |
| `<TOOLS_DIR>/android-sdk/build-tools/34.0.0/apksigner.bat version` | 0.9，可用；未动任何签名凭据 |
| Python pathlib 检查 SDK | `<TOOLS_DIR>/android-sdk/platforms/android-34/android.jar`、build-tools 34.0.0、cmdline-tools/latest/sdkmanager.bat 均存在；`ndk/*` 为空 |
| `command -v ...` / shutil.which | PATH 无 gradle/sdkmanager/kotlinc/cl/clang/gcc/g++/cmake/ninja；Gradle/SDK 可用绝对路径；不等于 Java 编译器缺失 |
| `javap ...` | PATH 不存在；另猜测 `/c/Program Files/Java/jdk-21/bin/javap.exe` 失败；Oracle javapath_target 的 javac 所在目录也无 javap。没有完成 USB API 的 javap 检查 |
| `dotnet --info` | Host 9.0.7，仅 runtimes；`No SDKs were found`，不能以现有安装重建 C# 项目 |
| `<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe version`；`... core list` | CLI 1.5.1；`No platforms installed`；不能据 CLI 存在声称 Arduino core 可编译 |
| `python -I -m platformio --version` | PlatformIO Core 6.2.0，可用 |
| `python -I -m platformio platform show espressif32` | 命令因 GBK 无法输出 bullet 而报 UnicodeEncodeError；不是编译失败，不记作成功检查 |
| Python 直接读取 platform.json / framework package.json | espressif32 6.9.0；framework-arduinoespressif32 `3.20017.241212+sha.dcc1105b`；均为已有缓存 |
| 通过 Python subprocess 调用 `~/.platformio/packages/toolchain-xtensa-esp32/bin/xtensa-esp32-elf-g++.exe --version` | 8.4.0，crosstool-NG esp-2021r2-patch5，可用 |
| Python importlib 查找 | platformio/pefile/capstone/PIL/numpy 存在，pytest 不存在；unittest 无额外依赖 |

Gradle 默认 `~/.gradle/caches/modules-2/files-2.1/com.android.tools.build/gradle/*` 和 Kotlin compiler 模块缓存未找到；Gradle 自身 `lib/kotlin-compiler-embeddable-1.9.22.jar` 存在，但不能据此声称 Android Gradle Plugin 已缓存或独立 kotlinc 已安装。`<TOOLS_DIR>/vs-buildtools` 仅见 installer，无 MSVC cl；D 盘 SDK 没有 NDK。纯 Java APK 和纯 Python PC 接收器可优先避开新增 native 依赖。

### 可交给实现者的命令

以下为按已确认工具位置给出的执行方式，**项目构建和测试本次未运行**：本子任务授权仅勘察，业务项目当时尚无实现，不能编造任务名或测试数。

```bash
# 使用可用 Java 21，不要设置错误的 <TOOLS_DIR>/jdk-25 JAVA_HOME。
# Android 工程创建后，ANDROID_HOME 指向现有 D 盘 SDK；实际 -p 路径依最终工程布局。
ANDROID_HOME='<TOOLS_DIR>/android-sdk' <TOOLS_DIR>/gradle-8.7/bin/gradle -p cymple_ch347_bridge/android --offline assembleDebug
ANDROID_HOME='<TOOLS_DIR>/android-sdk' <TOOLS_DIR>/gradle-8.7/bin/gradle -p cymple_ch347_bridge/android --offline testDebugUnitTest
# 只有项目确实采用 Gradle Android plugin 时才有上述 tasks；依赖缺失时按真实错误报告。
# Java 手动打包可调用 javac、aapt2、d8、zipalign、apksigner 的现有绝对路径，
# 但未有实际 Manifest/classes 时不杜撰完整产物命令。

# PC 推荐标准库，测试布局由实现者固定后执行：
python -I -m unittest discover -s cymple_ch347_bridge/pc/tests -v

# 固件工程提供 platformio.ini 且 env 名确定以后执行：
python -I -X utf8 -m platformio run --project-dir cymple_ch347_bridge/firmware -e left
python -I -X utf8 -m platformio run --project-dir cymple_ch347_bridge/firmware -e right
```

上述 `android`、`firmware`、`pc/tests`、left/right 是建议给实现者的统一布局，不是本次确认已存在的构建入口。SDK/缓存新增应放 D 盘；没有安装未经审查依赖。NDK 不阻塞纯 Java USB Host API，.NET SDK 不阻塞 Python PC 方案；官方 CH347 mode/endpoint/command 证据由并行 USB 专项处理，不能从本勘察的 HID 项目推导。

## 无硬件兼容探测方案与剩余缺口

本次只写证据，不实现探测代码。后续 PC 子智能体可用已核验布局生成小 JPEG 的 V2 帧，分别 flag0/flag1，先单片，再小分片；应显式启用本机测试模式，绑定本地 23302，接收/记录 type0/4 heartbeat，向本机 23303 发包，不广播到现有设备。兼容探测须同时检查 App 中左右图像更新、现有解算结果变化和退出后的端口释放；仅有 sendto 成功不能算 Cymple 兼容通过。错误 TLV length、dlen、total、同 flag 竞争源和 index 回绕都可在独立接收模拟器中测，不向真实 App 大量注入畸形包。

没有启动未审查二进制，故 loopback、多眼同源 IP 的实际 App 行为、当前 heartbeat 周期、完整推理链运行、Quest USB 主机实际枚举/恢复、双 CS 物理行为均未验证。它们不阻塞模拟器、编解码、APK 编译和测试的开发；应保留“静态确认 / 模拟通过 / App 兼容通过 / 硬件通过”四类状态。

新链路对不同 ESP 本地 timestamp 必须做各自到中继/PC 的映射和不确定度标记，或者明确降级为到达时间配对；本次确认的 Cymple V2 没有任何能证明曝光同步或共同时基的字段。

回滚：本子任务仅新增此文档，删除本文即可；未修改引用工程、Cymple 安装、用户配置、凭据、系统防火墙或依赖。
