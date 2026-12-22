# 公共 fixture 与独立 oracle（第一阶段）

来源契约为 `../docs/PROTOCOL.md`；目录所有权见 `../docs/IMPLEMENTATION_PLAN.md`。这些测试不导入 PC、Android 或 firmware 实现。新增自有测试源码按 GPL-3.0-or-later 分发。

运行：

```bash
python -I cymple_ch347_bridge/protocol_tests/run.py --suite all
python -I cymple_ch347_bridge/tools/verify.py --suite protocol
```

`all` 当前指**本目录全部参考测试**，不是三端验收。`tools/verify.py --suite integration|all-software` 明确以退出码 2 报未实现；不会借参考测试通过声称集成通过。第一阶段尚未交付跨语言、时钟故障、重组/生命周期、DMA状态机集成测试。后续工作按实施计划继续。

## fixture 格式

`vectors/golden-v1.json` 是已冻结的实际 wire 字节，测试运行不重生成。顶层 `schema="cymple-bridge-golden-v1"`、`protocol_version=1`、`source`、`image`、`crc_vectors`、`packets`、`c3_streams`。所有整数为非负 JSON 整数，64 位无损读取（Java 使用 long 位模式，不能经过浮点数）。hex 为小写、无空格。各端不能生成自己的预期替代本文件。

`packets[]` 每项：

- `id`：稳定标识；`codec`：`spi|net|cymple|command`。
- `wire_hex`：完整包（包括 CRC/填充），是 encode 的唯一共同字节预期。
- `header_hex`、`payload_hex`：便于审阅，存在于可读取完整头的包；SPI payload 不含 padding。
- `expected_crc32`：wire 里携带的 u32 CRC 值，不保证该错误样本 CRC 正确。
- `expected_error`：null 表示字段严格校验应成功，否则为独立 oracle 的稳定拒绝原因。应用可以用自己的错误日志名，但 vector CLI 必须映射为此共同标签；不能仅报告拒绝而不校验原因。
- `jpeg_error`：字段正常的 ASCII 样本应在完整图像校验阶段失败；不影响 codec encode/decode。SPI 历史错 flags 样本必须 `FLAGS_MISMATCH`，正常 flags=3 仍为非 JPEG。
- `image_id`、`frame_group`：真实 JPEG 分片分组；每种 codec、每眼独立完整组。按 offset 拼接应精确等于 tiny.jpg，不依赖共用重组实现。

`crc_vectors[]`：`id/input_hex/expected`。CRC oracle 采用逐位多项式，生成器采用 zlib，避免复用同一 CRC 实现。

`c3_streams[]`：`id/chunks_hex/expected_hex/expected_error`；每项 chunks 按顺序作为 USB read 返回给同一 parser，最后必须 finish（不足不能当成功）。包含逐字节短读、同一次 read 多包、错误 command、零进度、超长、累计溢出、截断和额外字节。仅验证 C3 固定槽流；不声称实测 USB。

包边界覆盖 SPI 1/192/193/65535，UDP 1/1104/1105/65535 的首/末片、0/65536 非法总长、CRC/flags/填充/STATUS/eye/时间顺序/控制 nonce、C0/C1/C3 精确请求。边界片用确定字节而非 JPEG；只有 `image_id=tiny` 可作为完整 JPEG。最大帧边界片不等于已测试 342 槽的生命周期，后者留待下一阶段。

## 真实 JPEG 来源

`vectors/tiny.jpg` 是本项目原创 8×8 RGB 棋盘，像素 `(48+20*((x+y)%2),64,80)`，由 `build_fixtures.py` 中可审查的 Pillow 调用保存为 baseline JPEG（quality70、subsampling0、optimizeFalse、progressiveFalse）。没有下载图像或私人相机数据。生成时 Pillow 版本及 byte length/CRC/SHA256 保存在 JSON 的 image 字段。

固定字节数 **635**，SHA256 **3c4512d45d226b82af95eefd40f96a49872f205242da37040488beb8a8e7c5a6**。两眼复用相同像素用于验证路由与完整性，不代表真实相机测试。小图仅用于解码/传输，不保证真实 Cymple 模型可从 8×8 得到有效解算。

`build_fixtures.py` 是来源说明与人工维护工具，使用已经存在的 Pillow，不是测试前置步骤。运行会重写公共 fixture，须协议负责人审查；换编码器版本可能改变 JPEG，禁止为迁就失败测试自行重生成。正常运行测试只需 Python 标准库，不需要 Pillow。

## 其它端 vector CLI 约定

维持实施计划入口：

```text
python -I android/vector_cli.py --vectors <golden-v1.json> --out <output.json>
python -I pc/run.py vector-codec --vectors <golden-v1.json> --out <output.json>
```

每端必须实际调用自己的 codec。输出 UTF-8 JSON：

```json
{
  "schema": "cymple-bridge-vector-result-v1",
  "implementation": "pc-python",
  "results": [
    {"id":"spi_ascii_valid_fields", "error":null, "encoded_hex":"完整重编码字节", "fields":{"eye":0,"boot_id":72623859790382856,"frame_id":42,"payload_hex":"313233343536373839"}}
  ],
  "unsupported": []
}
```

`results` 对支持的每个包输出且仅输出一次，成功 `encoded_hex` 必须来自该端解析后的字段重新编码并等于 fixture；失败 `error` 对应 expected_error，`encoded_hex=null, fields=null`。`fields` 的 wire 字段命名以 `reference_codec.py` 的 SPI_FIELDS、NET_FIELDS 与 decode_cymple 返回值为准，CRC 字段也要返回；magic 为 ASCII 字符串，payload 为无 padding hex。command 成功字段为 command 数字和 payload_hex，encoded_hex 用真实命令构造器生成。全局不支持的 codec/case 必须加入 `unsupported` 并非零退出；不能跳过后返回通过。Java至少支持 SPI/net/command/C3 streams，PC至少支持 net/cymple；跨端测试会按端的实际职责选择，暂不要求 PC 实现 SPI 驱动。C3 流测试可在结果中复用 `id/error/encoded_hex/fields`，成功 encoded_hex 为重组的256字节、fields为空对象。协议级非法 JPEG 由 jpeg_error 单独检查，不能把 codec 成功等同图像通过。

后续跨语言 runner 会选择职责向量，并检查缺项、重复项、失败原因、重编码字节与字段。第一阶段仅公布此接口，**未执行任何其它端 vector CLI**。固件按计划提供静态 fixture 自测编译，是否在 host 执行 C++ 需另报，不以编译冒充运行。

回滚只删除本次新增 `protocol_tests/`、`tools/verify.py`；不修改其它端、证据文档或旧工程。
