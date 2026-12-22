# PC 适配器（标准库，GPL-3.0-or-later）

入口兼容 Python 3.10+；本机实际测试版本见执行结果。只写 `pc/**`，公共协议、fixture、既有安装和解包目录均只读。不载入 Cymple DLL、不解密模型、不启动 Cymple、不改防火墙。

```bash
python -I cymple_ch347_bridge/pc/run_tests.py
python -I -m unittest discover -s cymple_ch347_bridge/pc/tests -v
python -I cymple_ch347_bridge/pc/run.py receive --allow-source <QUEST_IP> --diagnostics cymple_ch347_bridge/pc/out/receive.jsonl
```

最后一条的 `<QUEST_IP>` 必须换成 Quest 的实际 IPv4。默认网络监听 `0.0.0.0:23310`，缺省来源只允许 `127.0.0.1`；`--allow-source` 可重复，配置后替代默认值。握手按完整 IPv4:port/session/nonce 匹配，CRC 和 nonce 不是密码学认证，不应暴露公网。网络 socket 与 heartbeat socket 独占绑定，端口占用退出2，不静默换端口。

Cymple 图像默认目标 `127.0.0.1:23303`。heartbeat 默认绑定 `0.0.0.0:23302`，仅接受 loopback 或用户显式声明的本机单播 IPv4；**本版本没有实现可靠的 Windows 全接口枚举**，启动及每5秒均记录 `LOCAL_ADDRESS_DISCOVERY_INCOMPLETE`。不会用 hostname DNS 冒充完整枚举。App 从网卡 IP 广播时需要追加 `--heartbeat-local-address <实际本机IPv4>`，此参数是操作者声明，日志中明确区分，接口地址移除后请停止并重新配置；运行中不会自动发现显式地址已被移除。不要填写远端/子网/广播地址。显式 `--heartbeat-allow-source` 允许远端时记录 `REMOTE_HEARTBEAT_ALLOWED`。heartbeat 过期5秒关闭图像出口；`--allow-no-heartbeat` 仅为诊断绕过，每对输出持续记录该状态。

```bash
python -I cymple_ch347_bridge/pc/run.py probe-cymple --fixture cymple_ch347_bridge/protocol_tests/vectors/tiny.jpg
python -I cymple_ch347_bridge/pc/run.py probe-cymple --observe-heartbeat-seconds 10 --heartbeat-local-address <PC_IP> --diagnostics cymple_ch347_bridge/pc/out/probe.jsonl
```

第一条默认 dry-run，不绑定端口、不发图；第二条只观察 heartbeat，不发图。只有显式 `--send --fixture <jpeg>` 才发送正常左右 JPEG，仍须有效 heartbeat 或显式绕过。不会向真实 App 注入畸形包。`sendto` 成功仅说明操作系统接受发送，不是 App 接收/解算成功。8×8 fixture 用于传输完整性，不保证模型有效解算。真正 App 验收需记录安装 DLL hash、heartbeat 来源、目标、左右画面与解算输出，本轮未进行。

无硬件流和回放：

```bash
python -I cymple_ch347_bridge/pc/run.py simulate --target 127.0.0.1:23310 --fixture cymple_ch347_bridge/protocol_tests/vectors/tiny.jpg --duration 5
python -I cymple_ch347_bridge/pc/run.py replay --target 127.0.0.1:23310 --input <capture.jsonl>
python -I cymple_ch347_bridge/pc/run.py vector-codec --vectors cymple_ch347_bridge/protocol_tests/vectors/golden-v1.json --out cymple_ch347_bridge/pc/out/vectors.json
```

`simulate` 走真实 UDP HELLO/ACCEPT/START/ACK，固定 seed1，支持 `--fault none|drop|duplicate|reorder|crc|old-session|one-eye|drop-ack`；小于一片的图像无法充分覆盖掉片/乱序。更完整的冲突、超时、旧boot、frame/packet/index回绕由单测虚拟时钟和直接网络核心输入覆盖，不能把这些 CLI profile 称为全部集成故障已完成。

回放格式每行 `{"delay_ms":0,"wire_hex":"..."}`，每行最多16384字符，datagram<=1200，延迟0..30000ms。默认创建新会话并只重发DATA（重写session/CRC），因此输入无需保存nonce；延迟期间保活。`--raw` 保留原包，用于明确本地故障测试，要求记录包含可匹配挑战握手；随机PC challenge通常使旧原始录制握手不能重建，普通回放应使用默认模式。原始故障包只能发到指定 receiver，不能作为 Cymple probe 输入。

进程集成接口：

```text
python -I pc/run.py receive --listen 127.0.0.1:0 --heartbeat-bind 127.0.0.1:0 --cymple-target 127.0.0.1:<oracle-port> --ready-file <ready.json> --diagnostics <events.jsonl> --duration 15 --allow-no-heartbeat
python -I pc/oracle.py --listen 127.0.0.1:0 --ready-file <oracle-ready.json> --output <oracle-result.json> --duration 15
```

从项目根使用实际 `pc/` 前缀。READY 文件包含实际分配的 `listen:[ip,port]`、receiver 的 `heartbeat_bind` 和pid。先启动oracle读端口，再启动receiver；Java发送端向receiver READY的网络端口走真实握手。默认receiver只允许loopback，适合本机Java子进程。oracle可加 `--heartbeat-target 127.0.0.1:<receiver-heartbeat-port>` 每200ms发送合法本机heartbeat；不加时测试可显式绕过门控。oracle结果 `frames:[{eye,index,bytes,sha256}], errors:[], model_inference:false`，接收有限重组并独立解析12字节头，不调用生产codec。oracle属于测试辅助，独立测试开发者仍需审查字段预期；本轮PC测试另外使用内联 struct 预期，而非将oracle自证为闭源App兼容。

固定预算默认网络idle500ms/绝对2000ms，重复/CRC坏/冲突不续命；每眼最多2个网络残帧、2个候选、64去重key、8退休boot。候选按同一Quest时基 `relay_first_us` 差30ms匹配，按PC本地完整接收时刻等待8000ms，满时拒新保旧。`--pair-window-ms`、`--pair-wait-ms`、`--net-idle-ms`、`--net-lifetime-ms`、`--spi-idle-ms`、`--spi-lifetime-ms`、`--healthy-slot-budget-ms` 可调；SPI配置是远端服务预算声明，不是PC控制SPI。配对等待不满足SPI寿命+网络寿命+1000ms或SPI预算不满足341槽间隔+1000ms时启动拒绝。v1没有参数协商，须与Android手动一致。`--strict-sync` 拒绝所有未映射帧。

仅同一眼同一boot的capture时间做回退校验；**不相减两块ESP时钟，不把Quest时间减PC时间**。所有输出为 `ARRIVAL_ONLY / UNKNOWN`。packet_seq可回绕，网络乱序不按seq拒绝。frame_id同boot禁止回绕，回绕须换boot。服务预算超限是软件目标诊断，非硬件实测。

验证运行不重生成公共fixture，无pip依赖。完整测试覆盖生产codec公共net/Cymple向量、源/nonce/会话与ACK丢失、旧boot/回绕、重复不续命、进度与绝对超时、65535帧缺片与完整覆盖、冲突/CRC/JPEG边界、8秒候选/队列满、heartbeat来源/超时、独占端口、真实UDP V2独立index回绕以及receiver/simulator/replay/oracle真实子进程。它不替代全局Java→Python集成、Windows实际广播和Cymple运行、USB/SPI/Quest测试。

回滚：停止receiver（Ctrl+C），删除本轮新增 `pc/**` 及该目录测试产物；没有commit/push/发布，没有修改安装/系统配置。
