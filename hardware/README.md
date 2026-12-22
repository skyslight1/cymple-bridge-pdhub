# Hardware — CympleFaceTracking + SmolSlime PD Hub `v0.4 RC1`

本目录包含 **仅适配 Meta Quest 2**（`5V/3A = 15W`）的四层紧凑整合板工程与生产文件：

- [`easyeda_v04_RC1/`](easyeda_v04_RC1/)：EasyEDA Pro `4.1.128` 完整工程（`.eprj3`、原理图 `P1.esch2`、4 层 PCB `PCB1.epcb2`）
- [`fab/Gerber_RC1.zip`](fab/Gerber_RC1.zip)：打样 Gerber 压缩包（`186,174 bytes`，`SHA256: bcde26a6f9c8426e33781aa3018da5636f7916fd3a7be87eeb63ca5e57005d80`）
- [`fab/RC1_37_SMD_BOM.csv`](fab/RC1_37_SMD_BOM.csv) / [`fab/RC1_37_SMD_CPL.csv`](fab/RC1_37_SMD_CPL.csv)：纯 SMD 37 颗贴片 BOM / 坐标文件
- [`fab/RC1_41_Mixed_BOM.csv`](fab/RC1_41_Mixed_BOM.csv) / [`fab/RC1_41_Mixed_CPL.csv`](fab/RC1_41_Mixed_CPL.csv)：含插件混合 41 颗 BOM / 坐标文件
- [`fab/cymple_pdhub_v04_bom_lcsc.csv`](fab/cymple_pdhub_v04_bom_lcsc.csv)：立创编号汇总表（含可选排针）

完整电路架构、引脚映射、安装方向、PCB 线宽与审查闭环记录见 [`../docs/HARDWARE_DESIGN_v04.md`](../docs/HARDWARE_DESIGN_v04.md)。

## 下单与装机必读提醒
- **尚未打样实测**（`DRC 0/0/0`），请按 `RC1` 对待。
- 嘉立创 SMT 时请务必将 **`M2`（`C9900236824`）标为 DNP（不贴）**，并核实 **`C357962`（`D2/D3/D4` `SMBJ5.0CA`）** 当前料号与库存。
- 外置 `13×10 mm` PD 诱骗器跳线请设为 **`12V` 或 `15V`**（严禁 9V 或 28–48V）。
- `CR3520` 须为 **固定 `5V` 版**，底部贴 Kapton 高温胶带；`ESP32-S3 Super Mini` 与 `ProMicro nRF52840` 请焊接 **≤ 2.5 mm 矮排针**。
- 板载 `FUSB302BMPX` `PR_SWAP` 与 `nRF52840` SPI 从机转发固件尚未合入 `firmware/dongle_s3/`，当前为硬件先行版。
