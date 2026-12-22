# 三端协议契约 v1（冻结基线）

日期：2026-11-12。本文的 MUST/必须是**新项目设计决定**，不是 CH347 官方保证或硬件实测。实现不得各自改布局；变更须协议负责人更新本文、版本与公共向量，再由三端共同升级。拓扑来自本轮任务：ESP32-CAM 左右眼 SPI Slave → CH347T 双CS SPI Master/USB Device → Quest Android USB Host → Quest 自己的5GHz Wi-Fi → Windows适配器 → 已安装Cymple。ESP不用Wi-Fi；Quest不推理。

## 独立评审修订记录（2026-11-12）

本次只改本文与IMPLEMENTATION_PLAN，不写业务程序。首版下文“本轮实际读取/计算”保留为首版历史，不能视作本次重跑。本次实际读取当前两份文档与本机`<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esp32-libs/3.3.12/include/esp_driver_spi/include/driver/spi_slave.h:151`–`:180`：排队后驱动持有buffer，完成必须get_trans_result归还。任务给出的独立评审为其他新增事实来源，特别是heartbeat广播反汇编与flashrom ACK局限，本次未再次执行该反汇编或联网获取。修订固定超时/配对预算、短事务排空、heartbeat默认、ACK实验边界和授权代次；wire偏移及golden不变。本次算术实跑输出342槽、首末下界868231.4666666667us、10ms目标服务预算3410ms、SPI寿命5000ms与配对等待8000ms；这是设计预算检查，不是延迟测试。详细命令/NOT_RUN见IMPLEMENTATION_PLAN“独立评审整改与本次修订验证”。

## 证据及已解决矛盾

- 本轮实际读取 `docs/firmware_usb_evidence.md:58`、`:60`、`:68`–`:89`，其中固定版本 flashrom `35c679c7ecd1db67649b950ee0b0b4f74a540ef1/programmers/ch347_spi.c:66,120,200` 给出C1/C3/C0。另本轮通过 `gh api repos/flashrom/flashrom/contents/programmers/ch347_spi.c?ref=35c679c7ecd1db67649b950ee0b0b4f74a540ef1 -H 'Accept: application/vnd.github.raw+json'` 实际读到完整源码及GPL-2.0-or-later标识。USB布局来自该公开实现；官方驱动身份与API边界见证据文档，不把第三方wire实现称为WCH完整官方协议。
- `docs/firmware_usb_evidence.md:95`–`:108` 的Espressif证据约束：SPI2 14/13/12/15、内部DMA staging、4字节对齐、queue/get成对回收、无READY存在空窗。本文采用预排队读推进，不假设CPU同事务响应。
- GPIO15低只静默ROM日志；GPIO12启动高电平有风险；GPIO16不分配，GPIO4不用。依据 `docs/firmware_usb_evidence.md:112`–`:119`，不沿用旧引脚文档的启动错误结论。
- Cymple布局/heartbeat来自 `docs/pc_toolchain_evidence.md:43`–`:76` 对当前DLL的静态分析；本轮又用 `rg -n 'fb_get|fb_return|uiLength|uiDataLen|uiFlag|uiIndex|uiTotal|uiOffset' _research_Project_Cymple/esp源代码/src/esp32cam.cpp` 交叉读到 `:129,131,133,134` 发送字段。原头注释与实际代码冲突时以接收器严格检查和发送代码为准。
- 相机时间为本板开机后首DMA buffer时刻，非曝光中点，依据 `docs/firmware_usb_evidence.md:130`。v1明确降级到Quest到达时间配对，误差未知；不提供虚假的同步精度。
- 两证据文档对Arduino core的不同结论源于是否传配置文件。本轮 `<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe core list --config-file <TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml` 实际列出esp32 3.3.12。固定使用此配置，不把默认core list的空结果视为整机缺核心。

## 基础编码与CRC

所有多字节整数均为无符号 little-endian；禁止直接序列化有填充的C结构。时间单位统一微秒，`u64`，不使用Unix时间。Magic是逐字节ASCII。所有保留字段/填充必须零，接收端检查零。未知版本、type、flag bit拒绝并计数。`eye=0`左/CS0，`eye=1`右/CS1，控制包eye=255。

CRC统一CRC-32/ISO-HDLC：反射多项式0xEDB88320，init=0xFFFFFFFF，逐位LSB first，xorout=0xFFFFFFFF；等价Python `zlib.crc32(data)&0xffffffff`，Java `java.util.zip.CRC32`。结果在wire上u32LE。`123456789`→0xCBF43926；空串→0。无需新增CRC依赖。CRC仅检测传输错误，不是鉴权；默认仅可信本地网，接收端按配置源IP及会话限制，不暴露公网。

完整JPEG长1..65535字节，超过则固件整帧丢弃并计数，不截断。SOI FF D8 / EOI FF D9必须存在；CRC向量中的ASCII payload仅用于codec测试，不可当真实JPEG输入Cymple。JPEG CRC覆盖恰好JPEG全部字节，无头无填充。

## ESP → Quest 固定SPI槽

SPI配置冻结为SPI mode1（CPOL0、CPHA1）、MSB、8bit、3.75MHz起步；SCK14/MOSI13/MISO12/CS15。每次CS低到高间恰好2048时钟/256字节，无可变SPI事务。任何非256字节`trans_len`均为损坏事务，不能推进有效帧偏移。每槽64字节头、192字节payload区；payload有效长度0..192，其余补零。无主机命令字节，C3读期间MOSI默认0。ESP忽略RX内容。没有C2、C4、READY的v1依赖。

| offset | size | 名称/规则 |
|---:|---:|---|
|0|4|`CSB1`|
|4|1|version=1|
|5|1|kind：1 STATUS，2 DATA|
|6|1|eye|
|7|1|flags：bit0 FIRST，bit1 LAST；其它零。STATUS必须0|
|8|2|header_len=64|
|10|2|payload_len；STATUS=0，DATA=1..192|
|12|4|slot_seq，启动后每构建一个新槽递增；重复物理读可见同序号|
|16|8|boot_id：每次ESP启动生成非零随机64位，不来自MAC或时间戳|
|24|4|frame_id：启动后从1递增；STATUS=0|
|28|4|jpeg_total；STATUS=0|
|32|4|JPEG offset；STATUS=0|
|36|4|fragment_index=offset/192；STATUS=0|
|40|8|capture_us：camera_fb_t.timestamp转微秒；STATUS=0|
|48|4|jpeg_crc32；STATUS=0|
|52|4|dropped_frames，累计丢帧计数模2^32|
|56|2|status：0 OK/IDLE，1 CAMERA_INIT_ERROR，2 CAPTURE_ERROR，3 OVERSIZE，4 DMA_ERROR；DATA必须0|
|58|2|reserved=0|
|60|4|slot_crc32：覆盖byte[0,60)拼接byte[64,256)，跳过CRC字段，包含全部192字节payload/零填充|
|64|192|有效payload后零填充|

DATA须满足offset%192=0，fragment_index一致；除最后片外payload_len=192；offset+payload_len<=total；FIRST等价offset==0，LAST等价offset+payload_len==total。每片重复完整帧元数据，重组不依赖先收到某个“元数据包”。STATUS也必须有magic、boot、seq和正确CRC。frame_id将回绕时主动建立新boot_id并清空流水线，不在同boot重用frame_id；slot_seq可模2^32回绕，比较用半空间规则，不允许积压跨2^31。

### 预排队状态机、空窗和framebuffer所有权

1. camera任务初始化JPEG/QVGA/quality7、自动曝光/增益；初版`fb_count=2`，`CAMERA_GRAB_LATEST`（证据 `firmware_usb_evidence.md:123`–`:126`）。`fb_get`非空后任务获得唯一framebuffer所有权。验证长度/JPEG，算一次全帧CRC，写入单槽“latest待发帧”邮箱；新帧替换邮箱旧帧时必须fb_return旧帧。一个正在发的帧不可中途被新帧替换。
2. SPI工作任务从邮箱移入current，最多持有current+latest两帧；camera驱动内资源总量还受fb_count约束。最多2个256字节TX内部DMA staging、2个RX staging和2个独立descriptor，全部零初始化。禁止把PSRAM framebuffer指针直接交SPI DMA。
3. 固件分别维护`reserved_offset`（已复制并成功queue的下一片位置）和`committed_offset`（本帧连续完整完成的前缀）。每个descriptor在queue前固定记录frame/boot/offset/len/是否LAST；queue成功才推进reserved，queue失败不推进。可用两个descriptor预排队，不能要求第二槽等第一槽完成才决定offset。queue后descriptor及TX/RX staging归驱动；ISR只通知，只有get_trans_result成功归还的该descriptor可修改。超时不归还所有权。仅trans_len=2048且处于连续前缀的完成推进committed；reserved不能冒充已发送成功。
4. v1固定保守释放：current framebuffer保留至本帧所有descriptor成功回收，且已无该帧未复制部分，才fb_return一次；取消上一版“LAST复制后可提前return”的可选路径。正常LAST回收并且committed==total才完成本帧。无帧/相机错误持续排队STATUS，已排队STATUS不能改写为新DATA。
5. 任一短/长事务完成即标记该帧POISONED、drops只加一次，停止为该帧构建新槽，禁止回退reserved重发。其它已经排队的该帧槽不可更改/取消假定成功，允许主机继续读出它们并逐一get_trans_result排空；这些完成不再推进该帧committed。已回收的空位可排STATUS，但必须保持驱动FIFO顺序；未回收descriptor仍归驱动。该帧所有在途descriptor归还后才return framebuffer、丢弃未复制尾部、切下一个frame_id。若主机不再读而不能排空，停留DRAINING并有限持有资源，不能因超时强行free/reinit。软件不声明已证明安全取消驱动事务；硬件重启属于显式恢复路径。帧号不重用，后续FIRST恢复Android；没有ACK、重传或与旧帧拼接。
6. CRC坏、丢槽、旧槽由Android去重或超时丢帧；SPI完整2048时钟并不能证明主机收到了正确数据。主机断开后停止采集/清邮箱可释放未排队帧，但current及descriptor仍按上述排空规则持有。frame_id/boot轮换也必须等所有旧descriptor回收，不能跨boot回写在途槽。
7. 主机在每次deassert结束后，**至少2ms**才再次assert同一CS；这是可配置软件起点`minCsGapUs=2000`，非从机ready保证。另一眼工作可以覆盖此间隔。第一次连接先等50ms再读，错误指数退避10/20/40/80/160/250ms（每眼独立）。ESP排队空窗可能返回全零、旧槽或CRC错，必须容错。到货须测queue实际装载/时钟关系；无READY不能从软件证明永不漏读。状态由上一轮完成后准备，不能把STATUS理解成同事务对主机命令的即时回复。

## CH347T USB会话及双CS

仅支持模式1 `VID=1A86 PID=55DB`，实际descriptor须存在interface ID2与bulk OUT06/IN86，检查direction/type，按ID枚举不按数组下标。模式2/HID、55DD JTAG、描述符不符均清晰报不支持，不claim串口接口。USB权限由Android UsbManager请求；单线程拥有connection和整个命令流，禁止两个眼线程交织USB响应。

CH347包前缀`command u8 + payload_len u16LE`。以下来自公开flashrom实现；本项目移植/派生按GPL-3.0-or-later整体分发、保留上游GPL-2.0-or-later声明与对应源码，详见实施计划。

C0配置29字节，精确默认向量：

```text
c0 1a 00 00 00 04 01 00 00 00 00 01 00 00 02 20 00 00 00 07 00 00 00 00 00 00 00 00 00
```

offset11=CPHA1，offset15=4<<3，offset23=MOSI default0，其它字段依证据表。先两CS高，再C0。ACK边界没有足够公开证据：固定flashrom源码只作一次最多29字节读取并检查至少4字节、byte0=C0、byte3=0，不能推导任意延迟回显的终止符。v1采用以下**有界静默排空实验策略**，不是官方能力保证：配置期间禁止发送C3；从C0 OUT完成起`configDeadlineMs=1000`内累计1..29字节，首4字节收齐才检查C0/status；每次收到字节重置`configQuietMs=100`静默计时。首4字节未齐、累计>29、错误status、detach或非预期读错误均失败关闭；累计4..29后连续100ms无数据才认定配置结束，所有extra仅保存诊断并丢弃。deadline前未取得完整静默窗口失败。配置读调用的timeout必须限于剩余quiet/deadline；配置阶段已累计>=4后正常“无数据超时”只用于推进静默计时，不等同断开；detach/控制器I/O错误由代次/设备状态区分并立即失败，无法区分时保守关闭而非宣称成功。4字节ACK、29字节一次ACK、分段ACK（最后字节至静默100ms）均成功；最后片晚于静默窗口不在保证范围。length字段不猜测含义。

只有此实验profile允许启动读槽，UI/日志标`ACK_BOUNDARY_EXPERIMENTAL`并显示累计长度/片时间/quiet/deadline，可配置quiet=100..500ms、deadline=1000..5000ms（deadline>quiet）。静默完成后迟到extra若污染首个C3，即命令不符/长度错，立即关闭、记录`LATE_CONFIG_BYTES`，不扫描字节找magic、不自动当合法C3、不无限重试；连续2次配置污染进入ERROR等待用户诊断/改参数。若迟到extra恰好伪装成合法C3，CRC/帧头是下一层防线，但不宣称可证明无歧义；严谨模式`requireVerifiedAckProfile=true`时拒绝未实机确认的profile，仅允许导出诊断/模拟，不能宣称已支持该模块。后续硬件回放证据可固定具体profile，不改变C0字节布局。

C1 13字节，不等不存在的ACK：

```text
两CS高: c1 0a 00 c0 00 00 00 00 c0 00 00 00 00
左低右高: c1 0a 00 80 00 00 00 00 c0 00 00 00 00
左高右低: c1 0a 00 c0 00 00 00 00 80 00 00 00 00
C3读256: c3 04 00 00 01 00 00
```

一次槽读取：C1选择一眼且另一眼高 → C3请求256 → 读取并解析C3 USB回复直到累计恰好256 SPI字节 → finally C1两高。每个C3回复为`c3 + u16LE n + n数据`，n=1..507，累计不得超请求；分包不是SPI事务结束。解析器须支持USB API短读及多个命令包的流拼接，保留未完成3字节头/数据；本次256槽通常不需507片。最大协议回复缓存510字节/包、累计256字节，帧仍可跨许多槽。遇命令不符、零进度、超长、超时、负返回或USB断开：本次槽无效，尽力两CS高，关闭connection并清空解析器，重新申请/claim/config，不在未知响应边界上继续。单次USB调用timeout=1000ms，退出服务须关闭connection解除阻塞；这不是帧延迟承诺。

C4只确认写入与4字节回复存在，回复含义未充分证实；C2只有命令号。因此v1不发C2/C4/CA。无须为时钟同步引入未核验写命令。510/507为公开实现分包，非官方SPI完整事务上限；固定256为项目选择，待硬件验证。

调度每次最多一槽，循环left→right；两眼健康时每轮各一次，禁止一眼整帧读完才切眼。掉线/损坏眼独立退避，另一眼继续。2ms同CS间隔必须遵守；忙眼不连续抢占另一眼可运行轮次。每眼记录last poll、slot/CRC错误、fps、字节、boot变化。USB重新连接/服务重启创建新bridge_session，清残帧/网络队列，不沿用旧会话。

### Android授权、连接代次与取消

这是必须实现并用纯Java事件模型测试的生命周期契约，非已经验证的APK行为。状态固定`STOPPED → ENUMERATING → WAIT_PERMISSION → OPENING → CONFIGURING → STREAMING`，另有`DENIED/ERROR/DETACHED`。单一控制执行器串行处理状态；USB阻塞I/O另用单一拥有者线程。控制器维护递增`connection_generation`，并为每次requestPermission生成不可复用request token及选择设备快照（deviceName/id、VID/PID、interface/endpoint摘要，不能仅按VID识别）。所有权限回调、打开结果、I/O结果、重试定时器携带generation，旧代次结果丢弃；旧打开结果若带connection必须close，不进入新session。

用户在可见Activity点击开始时创建新代次并枚举；attach仅更新候选，不在后台无提示自动启动前台服务。若hasPermission为真可进入OPENING，否则进入WAIT_PERMISSION并发一次权限请求。建议使用本应用独有action、setPackage限定本包的显式目标PendingIntent广播，独立requestCode及token；Android31+若USB系统需填充device/grant extras则使用明确FLAG_MUTABLE，不使用隐式可变PendingIntent；最终flags必须以SDK34实际编译和API行为核验。权限接收器只在等待期间注册，采用API33+显式receiver export flags（权限私有回调优先RECEIVER_NOT_EXPORTED），minSdk分支旧重载；attach/detach用独立系统广播接收器，不将私有权限action与导出组件混用。此处尚未读到本机SDK sources（本轮路径检查为False），receiver是否接到具体USB系统回调需设备/官方API验证；若NOT_EXPORTED路径在目标系统不工作，不悄悄放宽导出，显示`PERMISSION_CALLBACK_PROFILE_UNVERIFIED`，经来源校验设计和证据后再改profile。

收到授权回调须同时匹配仍处WAIT_PERMISSION、当前generation/token/设备快照，重新枚举确认仍连接、再次hasPermission且重新核验descriptor才OPENING；广播声称granted不能替代hasPermission。拒绝进入DENIED，不定时弹窗重试；用户明确重试才新代次。撤权/打开null/claim失败/SecurityException进入ERROR，关闭并清会话，显示原因，不循环请求。授权期间detach、停止、换设备立即使旧代次失效；同deviceName重插也必须新代次，晚到旧grant不能复活服务。

停止/detach/取消操作首先原子递增generation、设置stop标志并使网络session无效，再取消该代次PendingIntent/注销私有receiver/定时器，close旧connection解除I/O（返回时间无实机保证），释放已由应用持有的队列、wake lock及通知，幂等执行。不要等待阻塞I/O返回才失效代次；不能以关闭旧connection取消新代次。旧线程最终返回只做归属资源清理，不发布帧或安排重连。用户停止进入STOPPED，detach进入DETACHED；重插需用户启动/显式仍有效的前台恢复策略，默认提示重新开始。连续配置失败按ACK规则停ERROR。

前台服务只由可见Activity启动；在允许的时限内startForeground并声明connectedDevice，随后才能长时USB工作。通知权限拒绝不能伪造授权或静默后台运行；显示系统版本允许的前台服务状态/退出入口，保留Activity停止控制。系统拒绝后台启动或服务类型/权限条件失败时进入ERROR并停止USB/网络，UI显示具体异常并要求回到Activity重试，不自动隐藏重试。Activity离开但服务已合法启动时继续；通知停止与Activity停止走同一代次失效路径。PendingIntent、receiver flags、foreground connectedDevice条件须后续实际SDK34编译、Manifest检查及纯Java竞争测试；编译只验证API/声明，不等于Quest运行通过。

## Quest → PC UDP v1

默认PC UDP监听`0.0.0.0:23310`，Quest配置PC IPv4/hostname与端口，禁止自动广播。解析hostname选择IPv4；网络变化/目标修改关闭socket并新建bridge_session。每个datagram<=1200字节（96字节头+最多1104 payload），避免典型1500 MTU的IP分片；v1固定`payload_limit=1104`，VPN/更小MTU环境需降低底层路径限制或后续升版协商，当前不悄悄发送不兼容片长。UDP不提供可靠性；整帧坏/缺失丢弃，无重传和无限缓存。USB读仍256独立，不把网络MTU套到SPI。

|offset|size|名称|
|---:|---:|---|
|0|4|`CBN1`|
|4|1|version=1|
|5|1|type：1 HELLO、2 ACCEPT、3 DATA、4 KEEPALIVE、5 START、6 ACK、7 BYE|
|6|2|flags=0|
|8|2|header_len=96|
|10|2|payload_len；datagram长度必须=96+payload_len|
|12|1|eye；控制255|
|13|1|timestamp_kind：DATA=1（ESP首DMA本地时钟），控制0|
|14|2|reserved=0|
|16|8|bridge_session非零，Quest进程/USB重连/网络重连生成随机64位|
|24|8|boot_id；DATA非零，控制0|
|32|4|frame_id；DATA非零，控制0|
|36|4|jpeg_total；DATA 1..65535，控制0|
|40|4|offset；DATA按本会话payload_limit分片，控制0|
|44|4|jpeg_crc32；控制0|
|48|8|capture_us；控制0|
|56|8|relay_complete_us：Quest该帧SPI重组完成时elapsedRealtimeNanos/1000；控制0|
|64|8|relay_first_us：Quest收到该帧首个有效SPI片时同一时钟；控制0|
|72|4|sync_uncertainty_us；v1 DATA固定0xFFFFFFFF（未知），控制0|
|76|4|mapping_id；v1=0（无曝光/时钟映射）|
|80|4|packet_seq；会话每包递增模2^32，用于诊断，不因网络乱序自动拒绝合法分片|
|84|4|reserved=0|
|88|4|reserved=0|
|92|4|packet_crc32覆盖byte[0,92)+byte[96,datagram_len)，不含本字段|
|96|variable|DATA为JPEG片；控制固定16字节nonce对|

DATA同一帧除offset、payload_len、packet_seq、packet_crc之外全部字段相同；首片offset=0，末片可短，其余payload_len=payload_limit。relay_first<=relay_complete；PC不得把该时钟与自己单调时钟直接相减。时间回退/同frame元数据冲突丢整帧并计数。

### 会话建立与重连

控制payload为`client_nonce u64LE + server_nonce u64LE`，非零随机nonce。HELLO server_nonce=0；PC为源IP:port/session/client_nonce生成随机server_nonce并发ACCEPT；Quest发START回显两nonce，PC在匹配pending后建立会话发ACK，Quest收到ACK才发DATA。HELLO/START每250ms重试，最多8次；pending有效2秒，重试同HELLO在有效期内返回原challenge。PC最多4个pending，满时拒绝新建。会话存活时同一客户端重试START返回ACK；旧HELLO/START不能重置残帧或抢占活会话。

双方每1秒KEEPALIVE回显nonce，任一有效会话包更新last_seen；3秒无包关闭会话并清重组/配对缓存。PC一次只允许1个活会话；新session在旧会话超时或本地显式disconnect后才接纳，防延迟HELLO覆盖当前流。ACK丢失时START重试；DATA早于ACK/非活session/源地址不符丢弃。BYE仅活session/nonce匹配才关闭。nonce机制用于隔离迟到旧包，不等同密码学身份认证。

Quest发送队列每眼最多2个完整JPEG，总共<=4*65535字节；入队满丢最旧**未开始发送**帧，正在分片发送帧不中途替换。UDP逐片交错左右可用队列，禁止无界生产；socket背压/异常丢该帧，重建会话。USB与网络工作线程分离，网络慢不能阻塞SPI的另一眼公平轮询。

## 重组与配对

Android每眼最多1个进行中SPI帧（<=65535），收到新FIRST切换旧残帧；只在已知frame的非首片可继续，未知非首片丢弃。完整key=`eye,boot,frame`。新的boot只能由CRC/语义均有效的STATUS或FIRST宣告，且eye必须匹配物理CS；首次连接同样如此。Android将完整帧转发后，PC仅在该眼无boot或DATA offset=0时允许未退休boot替换当前boot；乱序先到的未知boot非首片丢弃，等待首片或下一帧恢复。PC key增加`bridge_session`，每眼最多2个网络残帧；满时淘汰最旧。全帧CRC和JPEG边界通过才输出；长度检查先于分配。相同offset同内容重复片忽略，冲突重复或任何重叠不一致丢整帧。PC可乱序收片，以片位图判断覆盖，不以累计长度替代完整覆盖。已完成/过期frame维护每眼最近64个key的有界去重记录；boot变更清该眼旧重组/去重/配对缓存，旧boot包拒绝到会话结束或明确新FIRST切换，记录最近8个retired boot避免回跳。

### 进度超时与绝对寿命（替代旧“残帧500ms”）

所有超时由接收端本机单调钟计时，deadline相等即过期；绝不由远端capture_us计时。SPI默认`spiIdleMs=500`（距最后一个**新覆盖且头/CRC/帧元数据均有效**的DATA片），`spiLifetimeMs=5000`（距该帧首个有效FIRST）。两者任一到期即丢帧，分别记`SPI_IDLE_TIMEOUT`/`SPI_LIFETIME_TIMEOUT`；新有效片只刷新idle，FIRST重复、相同片重复、STATUS、CRC坏片、旧session/boot和冲突片均不刷新，冲突片直接丢帧。网络同理`netIdleMs=500`、`netLifetimeMs=2000`，自首次接受该帧片开始，乱序新覆盖片可刷新idle；记独立原因。重连/boot切换立即清空，不等超时。

预算是**可配置软件服务目标而非硬件保证**：342槽最大帧，3.75MHz单槽时钟546.133us，仅同CS 2ms gap的首末完成下界868.231ms。健康双眼调度目标每眼相邻有效槽完成间距<=`healthySlotBudgetMs=10`，故最大首末预算341*10=3410ms，SPI lifetime5000ms留1590ms余量。10ms包含双眼USB/调度的设计预算，尚未实测；若观测超过预算仍可继续有进度接收至5秒，但标`SERVICE_BUDGET_EXCEEDED`，不承诺所有合法长度必达。允许设置spiIdle=500..2000ms、spiLifetime=5000..30000ms、healthySlotBudget=10..80ms，必须满足spiLifetime >= 341*healthySlotBudget+1000ms；PC配对预算须同步设置。设置不匹配拒绝严格成对模式并显示参数不一致；v1无参数协商，不默默假定远端跟随。慢设备到达5秒上限丢帧是明确实验限制，可调预算或在配置中降低最大JPEG，不修改wire长度范围。网络寿命独立，不把ESP→Quest耗时再算进PC网络残帧寿命。

### 到达时间候选与完成等待

v1配对候选以同一Quest时基`relay_first_us`差<=`pairWindowMs=30`定义（可配置1..250ms），不得以完整帧完成时间差排除候选。PC仅收到完整JPEG后知道此字段，无SPI进度信令；因此每个完成帧从其**PC本地重组完成时刻**保留`pairWaitMs=8000`，供尚在SPI采集的另一眼完成。默认等待=spiLifetime5000+netLifetime2000+1000ms网络/排队余量，设置必须满足此下限；不再采用50ms。额外停顿/丢包可能仍超过预算，计`PAIR_WAIT_TIMEOUT`，不声称有交付保证。等待期间队列满时拒绝新到完整帧，保留每眼最早两个候选直到配对或到期，计`PAIR_QUEUE_FULL`，禁止用后到短帧不断淘汰正在等待长伴帧的旧帧；每眼仍最多2帧，长等待不扩大内存。

每到完整帧，先匹配现有对眼候选，选择abs(relay_first差)最小者，平局取relay_first更早再frame_id更小者；匹配后双方只用一次，未匹配且队列有位才入队。重复/坏片不延长pairWait，后到更近候选不追溯已提交帧。左右100槽/150槽、relay_first相同且完成差>50ms必须在8秒预算内配成一对。输出`ARRIVAL_ONLY, uncertainty=UNKNOWN`；PC不得把Quest时间与本地绝对钟比较。到达差包含轮询/队列/传输/曝光等差异，不是曝光差或误差界。严格同步模式拒绝所有未映射帧。v1不实现校准；未来校准须升版并定义漂移与RTT误差，不直接比较两ESP capture_us。

## Cymple兼容出口

只有成对且验证完成的JPEG进入出口；可配置诊断模式允许单眼，但默认保持成对提交，左右UDP发包不意味着App原子接收或推理同步。Cymple没有session/CRC/时间字段，全部新链路检查在出口前完成并在JSONL诊断保留。每眼独立8bit index从0起，模256；每完整输出帧递增一次。默认发送`127.0.0.1:23303`，每片payload<=1188，报文<=1200，最后片可短。

Cymple V2精确头12字节：offset0 u16=5，2 u16=8+payload_len，4 u16=JPEG offset，6 u16=jpeg_total，8 u16=payload_len，10 u8 eye，11 u8 index，12起payload。不新增字段。heartbeat默认绑定改为`0.0.0.0:23302`，以接收发往本机网卡广播地址的包；发送图像仍固定配置的loopback目标，不从heartbeat自动改目标。此改动依据`docs/pc_toolchain_evidence.md:72`的网卡枚举/广播证据，以及本轮任务提供的独立评审（DLL VA 0x18005d461、0x18005d5a4、0x18005d5bc），后者本轮未再次反汇编，不冒充本轮实测。

接收恰好4字节，u16 type=0或4、u16 len=0或4。默认来源策略`local-only`：仅接受loopback或**已枚举确认属于本机接口的单播IPv4地址**，不把子网内任意IP视为本机，不信任广播地址作为来源。接口集合启动时及每5秒刷新，地址移除立即失效；标准库无法可靠枚举全部Windows接口时，显示`LOCAL_ADDRESS_DISCOVERY_INCOMPLETE`，仍允许loopback，要求用户显式`--heartbeat-local-address <本机IPv4>`补充并在probe记录来源；不以hostname解析结果宣称已完整发现接口。PC开发者可用受审查的Windows系统接口枚举（例如ctypes调系统IP Helper）并给测试，或降级此显式配置，不引入未审查依赖。`--heartbeat-bind 127.0.0.1:23302`保留作限定单播的可选诊断配置，不能作为未核验App路径的默认值。远端allowlist须显式配置、日志标`REMOTE_HEARTBEAT_ALLOWED`，不默认放行局域网。

当前App heartbeat `00 00 00 00`、历史`00 00 04 00`均兼容；无需回包。诊断输出bind、每个来源、接受/拒绝原因、本机接口发现完整度、last accepted heartbeat age和出口是否受门控；`probe-cymple --observe-heartbeat-seconds 10`仅监听/记录来源，不发图，不代表已解算。无heartbeat默认不转发，可显式`--allow-no-heartbeat`诊断绕过且持续标记。timeout默认5秒是项目策略而非App周期证据；端口占用必须报错，不静默换端口，不自动更改防火墙。实际Windows广播接收/本机来源策略及Cymple运行仍需受控probe验证。

已静态确认当前App4.20.0 DLL SHA256 `1576117c501641dd35fdfc1885dbe41a2ff302458383396b24d476887aa4ddd3`的接收布局；约5秒来源门控、worker到推理链和loopback实际可用性未运行确认（`docs/pc_toolchain_evidence.md:68,82,148`）。22999是解算输出，不发JPEG。禁止把UDP sendto成功或模拟接收器通过称为真实Cymple兼容通过。

## Golden vectors（独立实现的共同预期）

本轮实际用 `python -I -c` 的 `struct.pack_into` 与 `zlib.crc32` 算出以下字节；命令输出包含`JPEGCRC 0xcbf43926`、`SPI_CRC 51 19 41 72`、`NET_CRC ae 73 4f 4a`。只验证布局/CRC计算，尚未运行三端实现。后续协议测试负责人创建`protocol_tests/vectors/golden-v1.json`作为不可各端自生成预期的fixture；三端必须encode等于fixture、decode回同字段，再交叉测试。变更fixture须协议负责人批准。

SPI DATA向量：payload ASCII `123456789`，slot_seq7、eye0、FIRST、boot0x0102030405060708、frame42、total9、offset0、frag0、capture1000000、drops5。注意此向量FIRST=1而LAST未置位是**CRC/布局基准而语义故障样本**；codec可读字段，但严格接收器必须拒绝FLAGS_MISMATCH。选择保留这个故障向量来防止“CRC正确就接受”；正常语义向量必须把flags改为3并重算CRC，不能沿用旧CRC。

```text
43 53 42 31 01 02 00 01 40 00 09 00 07 00 00 00
08 07 06 05 04 03 02 01 2a 00 00 00 09 00 00 00
00 00 00 00 00 00 00 00 40 42 0f 00 00 00 00 00
26 39 f4 cb 05 00 00 00 00 00 00 00 51 19 41 72
```

后续byte64..72=`31 32 33 34 35 36 37 38 39`，byte73..255全零，共256字节。正常字段语义向量只将byte7改为`03`、byte60..63改为`d7 40 d0 2c`，其余完全相同；本轮另用Python zlib实际计算输出`VALID_SPI_CRC d7 40 d0 2c`。真实JPEG语义层仍须拒绝这两个ASCII样本；分离CRC/字段/JPEG三种验证。

网络DATA向量：同payload/boot/frame，session0x1112131415161718，eye0、timestamp_kind1、relay_complete2000000、relay_first1900000、unknown uncertainty、packet_seq3，其余零。96字节头：

```text
43 42 4e 31 01 03 00 00 60 00 09 00 00 01 00 00
18 17 16 15 14 13 12 11 08 07 06 05 04 03 02 01
2a 00 00 00 09 00 00 00 00 00 00 00 26 39 f4 cb
40 42 0f 00 00 00 00 00 80 84 1e 00 00 00 00 00
e0 fd 1c 00 00 00 00 00 ff ff ff ff 00 00 00 00
03 00 00 00 00 00 00 00 00 00 00 00 ae 73 4f 4a
```

后接9字节ASCII，共105字节。Cymple codec向量（index42）完整21字节：

```text
05 00 11 00 00 00 09 00 09 00 00 2a 31 32 33 34 35 36 37 38 39
```

fixture还必须包含：正常SPI FIRST|LAST（另算CRC）、空STATUS、192/193/65535边界、CRC check string、C0/C1/C3向量、C3拆成1字节短读/多包、真实微型JPEG两眼、nonce握手、启动变更、frame/index回绕、CRC破坏/非零padding/非法长度/错eye/重复冲突/超时旧session。ASCII向量不得送真实App；真实JPEGfixture应由本地可审查生成过程产生并记录来源与hash。后续验收命令与文件所有权见IMPLEMENTATION_PLAN.md。
