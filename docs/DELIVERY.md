# 交付清单与验证状态

日期：2026-11-14。**world.run 最终软件门禁通过；软件交付完成，设备链及真实 Cymple 解算未验收。** 任务给定 world.run 完整验收 exit=0、stderr为空、stdout结尾 `ALL_SOFTWARE PASS results=11`。现存 `tools/out/all-software.json` 的11项均为PASS/exit0，与给定日志一致。本次交付收尾只读取报告、核对产物大小/SHA256及CLI帮助，不重复完整测试或构建，不修改业务源码，不将外部运行记作本轮亲自运行。开发板未到货，全部硬件项目保持 NOT_RUN。

## 文件与入口

|组件|实际源码/入口|交付产物/记录|
|---|---|---|
|固件|`firmware/common/{bridge,startup_cleanup,spi_slots,golden_selftest}.hpp`；`firmware/{left/left.ino,right/right.ino,build.py}`|`firmware/out/{release,codec-selftest}/{left,right}/`；四份manifest与24个产物|
|Android|`android/core/`、`android/app/`、`android/AndroidManifest.xml`；`android/{build,run_tests,simulate,vector_cli}.py`|`android/out/cymple-ch347-bridge-debug.apk`，临时debug测试签名，非公开发布包|
|PC|`pc/cymple_bridge/{cli,codec,receiver,cymple}.py`、`pc/{run,run_tests}.py`|Python标准库直接运行，无pip安装；receive/simulate/replay/probe-cymple/vector-codec|
|统一门禁|`tools/verify.py`|[all-software.json](../tools/out/all-software.json)，11个编排条目|
|跨语言与集成|`protocol_tests/{run,virtual_models,cross_language,integration,test_integration_gate}.py`|[cross-language.json](../protocol_tests/out/cross-language.json)、[integration.json](../protocol_tests/out/integration.json)|
|机器清单|本轮直接读取文件生成，不执行下载脚本|[out/DELIVERY_MANIFEST.json](../out/DELIVERY_MANIFEST.json)：产物、报告、源码身份，构建配置、原验证命令及执行归属|

源码包含真实camera采集、DMA SPI Slave、Android USB Host和PC UDP收发路径；源码存在和编译成功不证明设备运行。此前generation修复和故障断言加强已进入当前world.run：JVM为30断言；集成入口执行9个门禁反向测试；旧模型无条件PASS已改NOT_RUN。本轮仅归档这些结果，不再变更业务源码。

## 当前安装候选的确定性身份

下表为本轮用Python pathlib/stat/hashlib重新读取现有文件计算，非重建；APK哈希与任务给定world.run一致。四份固件manifest内24个产物的大小和SHA256均逐一匹配。清单另收录ELF/map/bootloader/partitions、自测构建与报告身份，不含debug key，也不读取或复制凭据。

|相对项目路径|字节数|SHA256|
|---|---:|---|
|`android/out/cymple-ch347-bridge-debug.apk`|70096|`853013b7353a2df8b9b804fe513239667d9f521d609d06149e08e33afbd18851`|
|`firmware/out/release/left/left.ino.merged.bin`|4194304|`732387f87175721e4c438d563b9335c63cd4bc29d37dcba1f2eb513e39ae2bdd`|
|`firmware/out/release/right/right.ino.merged.bin`|4194304|`806d3c1ad3d23374992e3bb1c67ec6018b0dfe760b63170371c4fdf1740742ce`|
|`firmware/out/release/left/left.ino.bin`|383904|`d2be7f843d8adedaeb2a355006c4fac640cce1ae1864ac2edaab8a3fe09eaf6f`|
|`firmware/out/release/right/right.ino.bin`|383920|`e86129fecd1e084ece86f4e7686117c37ee2103b39f1c5588a6dab7ff905902e`|
|`protocol_tests/vectors/tiny.jpg`|635|`3c4512d45d226b82af95eefd40f96a49872f205242da37040488beb8a8e7c5a6`|

正式构建配置：Arduino ESP32 core3.3.12 / IDF5.5.5，FQBN `esp32:esp32:esp32cam:FlashMode=dio,FlashFreq=40`，4MB；左eye0、右eye1。SPI2 Slave mode1，SCK14/MOSI13/MISO12/CS15，256字节、queue depth2；JPEG QVGA、quality7、fb_count2、LATEST、XCLK20MHz。Android min26/target34，SDK build-tools34.0.0，标准SDK离线javac/aapt2/D8/zipalign/apksigner构建。包名 `org.cymple.ch347bridge`，入口MainActivity，USB Host，debuggable。原编译argv及固件源码哈希见各manifest；现存旧build目录也被原构建脚本纳入source_sha256，不能把它们当作全部受测源码或可重现构建证明。机器清单另保存当前业务源文件身份；工作区无Git提交身份，不承诺二进制可重现。

## world.run 的11项实际结果

完整命令（任务给定已执行，本轮NOT_RUN）：

```bash
PYTHONIOENCODING=utf-8 python -I cymple_ch347_bridge/tools/verify.py --suite all-software
```

以下均为**读取world.run报告确认的PASS**，不是本轮重新运行。原命令、exit与output_tail保存在 `tools/out/all-software.json` 和机器清单；路径相对 `<WORKSPACE_ROOT>`，完整构建方法见 [BUILD](BUILD.md)。11项是编排条目数，不是11种独立覆盖，PC两个入口运行同一28项。

|#|报告name|world.run结果与实际范围|
|---:|---|---|
|1|protocol-reference-and-models|PASS exit0；14 tests = 6参考 + 8虚拟模型；81 packet vectors、9 C3 stream vectors；fault_matrix只检查标签集合，不是conflict注入|
|2|pc-unittest-entry|PASS exit0；28 tests，含会话、重组冲突/超时、配对、去重、heartbeat与socket/进程测试|
|3|pc-unittest-discovery|PASS exit0；同一28 tests的discovery入口，不能额外计28种覆盖|
|4|android-jvm|PASS exit0；CoreTests 30 assertions，含受控旧generation线程恢复；不是Android系统服务/Quest实测|
|5|android-apk-build-offline|PASS exit0；javac/aapt2/D8/zipalign/apksigner；当前APK哈希如上；Java8过时/API警告保留，不是编译失败|
|6|android-aapt2-badging|PASS exit0；org.cymple.ch347bridge、min26/target34、MainActivity、USB Host；不代表已安装|
|7|android-apksigner-verify|PASS exit0；Verifies，v2=true/v3=true、1 signer；本轮未重新签名或运行签名校验|
|8|cross-language-golden|PASS exit0；Java87、PC31向量；固件两眼codec-selftest交叉编译、每眼20个public fixture compile asserts；设备执行NOT_RUN|
|9|firmware-ownership-model|PASS exit0；11项Python所有权模型；不是真实IDF heap/DMA故障注入|
|10|firmware-release-both-eyes|PASS exit0；左右release交叉编译；程序383753/383765字节，globals34308；与应用bin文件大小概念不同；设备执行NOT_RUN|
|11|java-python-cymple-fault-integration|PASS exit0；10个报告条目，其中9个PASS、conflict/timeout条目NOT_RUN；详情如下|

软件集成：Java模拟USB源 → 真实Python receiver进程 → 独立Cymple V2 oracle进程。两眼各334帧（共668），fixture身份一致；Java汇总688 assembled / 679 sent / queue_drops9，不可写成无丢帧或吞吐/延迟测量。该链显式allow-no-heartbeat，不能替代真实App heartbeat门控验收。

七种PC进程故障：drop10/duplicate20/reorder20/crc10/old-session10/one-eye0/drop-ack20个有效输出，均与预期帧集合匹配；全部JPEG身份、眼别、源帧和oracle唯一性经过入口断言。duplicate检查FRAME_DUPLICATE，CRC检查CRC，old-session检查SESSION_REJECTED，drop-ack检查ACK_RETRY；one-eye须收到10个健康左眼帧且零配对。reorder使用三分片合法JPEG，18次反序发送，不能再将单包shuffle作为乱序证据。9项门禁反向测试检查全丢帧、错误JPEG、重复源/oracle输出、缺拒绝证据、旧会话偶数帧泄漏、单分片伪乱序及one-eye活性。conflict/timeout本集成入口**NOT_RUN**，外部覆盖来自PC receiver单元测试；虚拟模型标签表不算注入证据。

## 安装、PC启动与回滚路径

所有设备命令均为**到货后待执行**，本轮不枚举设备、不安装、不刷机。以下从 `<WORKSPACE_ROOT>` Git Bash执行，串口/IP/序列号必须替换。完整断电接线、MISO隔离、strap、电源、备份、签名检查和严格ACK策略见 [INSTALL_ZH](INSTALL_ZH.md)。

```bash
# 仅在按INSTALL完成该板原Flash备份、确认4MB/DIO/40MHz后；右眼用right路径和对应串口
<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esptool_py/5.3.1/esptool.exe --chip esp32 --port COM7 --baud 115200 write-flash --flash-mode dio --flash-freq 40m --flash-size 4MB 0x0 cymple_ch347_bridge/firmware/out/release/left/left.ino.merged.bin
<TOOLS_DIR>/ADB/adb.exe -s QUEST_SERIAL install -r cymple_ch347_bridge/android/out/cymple-ch347-bridge-debug.apk
<TOOLS_DIR>/ADB/adb.exe -s QUEST_SERIAL shell am start -n org.cymple.ch347bridge/.MainActivity
```

merged写0；单独应用bin不是完整镜像，不能写0。selftest镜像不作为正式安装默认。Quest配置PC地址23310、使用自身5GHz网络，ESP不使用Wi-Fi。默认严格ACK拒绝未经硬件确认profile，受控实验必须显式接受ACK_BOUNDARY_EXPERIMENTAL，不能把该保护当作已实机可用。

PC先由操作者合法启动现成Cymple，关闭冲突发送源；probe退出后再开receiver，避免同时占23302。示例PC=<PC_IP>、Quest=<QUEST_IP>：

```bash
python -I cymple_ch347_bridge/pc/run.py probe-cymple --observe-heartbeat-seconds 10 --heartbeat-local-address <PC_IP> --diagnostics cymple_ch347_bridge/pc/out/probe.jsonl
python -I cymple_ch347_bridge/pc/run.py receive --listen 0.0.0.0:23310 --allow-source <QUEST_IP> --heartbeat-local-address <PC_IP> --cymple-target 127.0.0.1:23303 --heartbeat-bind 0.0.0.0:23302 --diagnostics cymple_ch347_bridge/pc/out/receive.jsonl
```

本轮只执行两个子命令的 `--help` 确认参数，不执行上面真实探测。JPEG出口23303；22999是解算输出，不能发JPEG。缺heartbeat默认门控，不将allow-no-heartbeat加入日常安装命令。PC无可靠Windows全接口枚举，显式本机地址变化后必须停止重配，见下一节。

回滚见 [ROLLBACK](ROLLBACK.md)：Quest停止服务/必要时force-stop、PC Ctrl+C、另存诊断/manifest，再卸载测试包；逐板断开CH347后仅恢复已经验证属于该板的原全Flash备份到0。无原备份不承诺还原未知固件，不常规erase-flash。模块断电恢复原拨码；不删除旧工程、Cymple、SDK或凭据。本次收尾回滚范围仅README、docs/DELIVERY.md和新增out/DELIVERY_MANIFEST.json；本轮没有安装、刷机、改debug key、commit/push或发布。

## 未覆盖与明确降级

1. **全部硬件NOT_RUN**：未刷机、未采集OV2640 JPEG、未执行ESP自测、未安装Quest APK、未连接CH347/双板；USB/SPI电气、吞吐、实测延迟、5GHz运行均未验。[HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md)空表保持待填。
2. **SPI长度盲区**：仅检测驱动报告不等于2048；物理超长CS可能饱和回报2048，不能保证完整检测。2048时钟、mode1、2ms间隔、预排队空窗、FIFO/DMA/ISR并发、camera双buffer压力、真实启动分配/初始化失败回收均待设备与逻辑分析。无主机读取时DRAINING可有限持有在途buffer，不强行free/reinit。
3. **MISO/strap/供电**：未选中、复位、掉电MISO三态、共总线缓冲OE、GPIO12启动电平、双板5V峰值/压降/回灌及Quest USB负载未验。GPIO15低通常只静默ROM日志，不能认定必定启动失败；不用GPIO16/4、不增加READY或臆造CH347 GPIO。模块拨码编号/ON方向未核实。
4. **CH347与ACK实验**：只支持芯片模式1bulk（1A86:55DB、interface ID2、OUT06/IN86）；SPI mode1独立、3.75MHz起步。命令参考固定flashrom版本，不宣称拿到WCH完整官方命令规范。模式2HID、C2/C4/CA完整支持未实现，v1不依赖。C0累计4..29字节、100ms静默/1000ms截止仍实验；严格模式默认拒绝。分段ACK、迟到污染、OUT短写/IN短读、UsbRequest超时待实物；不能保证任意迟到extra无歧义，UI不提供quiet/deadline调节。
5. **Android系统与App后台NOT_RUN**：权限私有receiver/PendingIntent、descriptor快照稳定性、无关设备拔出、真实断插、通知拒绝/前台connectedDevice启动、休眠/后台/VR共存、Wi-Fi5GHz/网络切换均未实机。generation回归是JVM受控交错，不等于Android服务线程全覆盖。重插/网络改变需用户显式重新开始，不保证后台永生或自动恢复。
6. **Windows接口发现降级**：没有可靠全接口自动枚举或运行中显式地址移除检测；操作者提供heartbeat-local-address，日志LOCAL_ADDRESS_DISCOVERY_INCOMPLETE，地址变更必须停流重配。真实网卡广播/来源门控待probe，模型接口移除不是Windows网卡验证。
7. **真实Cymple/App解算NOT_RUN**：未启动<CYMPLE_INSTALL_DIR>、未运行真实heartbeat观察/图像注入/左右显示/解算输出；V2静态兼容和oracle不能替代App。app_compatibility仍NOT_VERIFIED。8×8 tiny.jpg只传输fixture，不保证模型有效解算；竞争源和约5秒地址门控精确行为未知。
8. **故障覆盖边界**：七种进程故障及9项反向断言为软件模拟；conflict/timeout只在PC单元测试等外部入口覆盖，本集成条目NOT_RUN。无跨端硬件故障注入，不把标签集合当冲突模型执行。
9. **同步降级**：v1无校准时钟映射；ARRIVAL_ONLY/UNKNOWN、mapping_id0、未知误差。同一Quest时基首有效片到达时间配对，默认30ms窗口/8000ms完成等待；禁止两ESP capture_us相减或Quest减PC绝对时钟。严格同步拒绝未映射帧；不声称曝光同步或延迟保证。
10. **分发/安全边界**：仅本地debug测试产物；完整SDK SBOM、原NOTICE、对应源码/重新链接材料及安装信息尚未归档审计，不声称公开二进制发布许可审核完成。不捆绑闭源Cymple DLL、模型、解密材料、WCH库或凭据。图像只发配置PC；CRC/nonce非加密或身份认证，仅可信局域网。未commit/push/发布。

## 本轮复核的执行归属

实际执行了限量 `deja --framed search --json 'cymple_ch347_bridge DELIVERY' --limit 1`（exit0，收尾只显示metadata，不打印会话或密钥）；Python -I读取当前各JSON报告、四份固件manifest与24项artifact核对、APK和正式merged大小/hash；检查六项本地参考路径均存在；`python -I cymple_ch347_bridge/pc/run.py receive --help` 与 `probe-cymple --help` exit0。world.run完整测试、编译、签名命令均来自给定日志与读取报告，本轮NOT_RUN；未重新安装依赖或采用远程代码。复用项目现有文档与报告结构，未新引入工具。机器清单保存原命令及执行归属，后续重建须重新计算身份，不能混用旧快照。
