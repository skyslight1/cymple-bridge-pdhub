# ESP32 双眼固件使用说明

固件实际调用本机 Arduino core 3.3.12 / IDF 5.5.5 自带 `esp_camera` 和 `spi_slave`，不使用 Wi-Fi、SD、READY、GPIO16 或 CH347 GPIO。左眼/CS0 为 eye=0，右眼/CS1 为 eye=1。日志 UART 为 115200。构建不执行刷机。

从 `<WORKSPACE_ROOT>` 运行：

```bash
python -I cymple_ch347_bridge/firmware/build.py --eye all
python -I cymple_ch347_bridge/firmware/build.py --eye all --codec-selftest
python -I cymple_ch347_bridge/firmware/tests/ownership_model.py
```

`build.py` 固定显式配置 `<TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml`，要求已安装核心严格等于 3.3.12，FQBN 为 `esp32:esp32:esp32cam:FlashMode=dio,FlashFreq=40`。不下载或安装依赖。工作目录为本工程 firmware，编译缓存位于 <CACHE_DIR>/cymple_ch347_bridge/firmware/，不是下载目录。输出 `out/release/{left,right}/` 与 `out/codec-selftest/{left,right}/`，含 application、bootloader、partitions、merged bin、elf、map 和 manifest.json。manifest 记录实际 argv、眼号、引脚、源文件与产物 SHA256；构建过程另存 build.log。不得把 merged bin 与应用 bin 的刷写偏移混用；到货后按 esptool/Arduino 官方工具流程使用。

`--codec-selftest` 有两层编译门槛：common/golden_selftest.hpp 固定公共正常 ASCII 向量的64字节头、payload、零填充，并 static_assert CRC 与真实共用 Progress 状态机；build.py 只读公共 golden-v1.json，将其中语义合法的20个 SPI 包转成独立预期的 constexpr byte assertions，覆盖全部256字节。公开 fixture hash 记录在 manifest。未修改公共 fixture。编译成功是编译器求值检查，不表示 ESP 运行过自测，也不是 host C++ 执行。设备启动时仅在自测版打印 CODEC_SELFTEST；当前无设备，未执行。固件是发送器，没有伪造无关网络/CH347 解码器；非法接收向量由 Android/PC/独立参考测试负责。

`ownership_model.py` 是标准库 Python 独立生命周期模型，11项测试（保留原8项，新增3项启动回收测试）覆盖双 descriptor 预排、首短次槽仍归驱动、超时不归还、LAST 复制不释放、queue失败不推进、多个错误只计一次、1..65535边界/随机故障、frame回绕排空、邮箱恰好一次归还，以及长度报告饱和盲区。它不模拟电气或真实驱动。真实 C++ Progress 的相同关键状态转换另由 constexpr static_assert 验证。未安装 host C++ 编译器，不能将 Xtensa ELF 当 Windows 可执行程序。

相机配置参考本地 Project_Cymple commit 41362729fb5cc488c4fc0f41b6fd09057045203a 的 src/camCfg.h 与 esp32cam.cpp（GPLv3），本项目代码 SPDX GPL-3.0-or-later。相机引脚、20MHz XCLK、JPEG QVGA、quality7、fb_count2、GRAB_LATEST、自动曝光/增益均实际设置。新增采集任务修复旧发送路径可能漏归还 framebuffer 的问题；每帧 CRC 在移交邮箱前算一次。状态码为 CAMERA_INIT_ERROR/CAPTURE_ERROR/OVERSIZE/DMA_ERROR。相机初始化失败仍可由独立 SPI 任务持续输出 STATUS；SPI 初始化本身失败时只能串口报告，不能声称仍有有效 SPI 状态。没有 PSRAM 时明确报错。

SPI2 固定14 SCK/13 MOSI/12 MISO/15 CS，mode1，256字节槽。两个内部 MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA TX/RX staging 与两个独立 descriptor。只有 queue 成功才 reserved 前移，get_result 取回相应 descriptor 后才能改写；完整连续回收才 committed 前移。短事务标 POISONED、一次 drops、停止该帧复制，次槽保持原内容直至 get_result 排空，随后 framebuffer 一次归还。无主机时不强制 cancel/free/reinit；3秒无完成暂停新的采集并清邮箱，仍保留 current/在途资源，日志显示 DRAINING。超时只是等待。frame_id 耗尽时停新排队，所有旧 descriptor（含STATUS）归还后才换随机 boot；slot_seq 自然 uint32 回绕。

相机驱动总缓冲只有2个。当 current 与 latest 占满且驱动没有可取帧时，camera任务先归还未被 SPI 取走的 latest，再调用 fb_get，避免持有两个缓冲阻塞生产。邮箱替换/取走/暂停清理经短临界区交换指针，fb_return 在临界区外完成。正在传输的 current 不可被生产者替换。

长度能力边界已向总控报告并获得确认：对驱动报告 `trans_len!=2048` 的完成进行 POISONED/安全排空；部分硬件对超过 descriptor.length 的实际时钟可能只报告2048，因此固定缓冲不能保证检测所有物理超长 CS 事务。测试明确演示报告4096可检出、饱和2048不能判定。主机只能请求恰好256 SPI字节；CRC不是额外时钟探测器。不得声称软件证明了所有长事务可检出。

以下全部待硬件，当前未刷机、未测试相机实图、未运行ESP自测、未测延迟：单板及双板5V供电/3.3V逻辑、未选中/复位/掉电MISO三态、GPIO12启动绑带、CS初始高、SPI mode1波形、每次CS低期间恰好2048时钟、驱动实际长度报告/异常恢复、2ms同眼间隔与50ms初始等待是否足够、无READY装载空窗、DMA资源与相机并发、断插后排空。GPIO15低主要静默ROM日志，不沿用“必定无法启动”；GPIO12启动高存在VDD_SDIO风险。首次验收逐板确认后再共MISO。没有共同曝光时钟，capture_us仅透传本板首DMA时刻，不比较两板本地时钟，不声称曝光同步。

SPI 启动失败清理：任一 staging 分配失败（含已分配其余 buffer 或地址不对齐）和 `spi_slave_initialize` 返回错误时，先调用共用 `releaseStartupStaging` 释放全部已分配的内部 DMA buffer、将 TX/RX 指针置空，并清除 SPI 任务通知句柄，再删除任务。该清理函数先扫描所有 descriptor 的 owned 标志，有任何驱动所有权则拒绝全部释放，不会先释放一半。仅用于初始化成功前的退出；初始化失败未取得 SPI host 所有权，不调用 `spi_slave_free` 去释放可能属于其它组件的 host，也不改变正常在途排空规则。新增主机模型覆盖四个分配位置逐一失败、全部分配后 init 失败、重复清理幂等及 driver-owned 拒绝释放；真实共用 C++ 清理函数另由自测构建的 constexpr 断言检查相同情况。这些检查不等同真实 heap/IDF 故障注入；本轮无设备，启动失败实际回收仍待到货验证。

回滚仅删除本项目 firmware 目录及其专用 <CACHE_DIR>/cymple_ch347_bridge/firmware 缓存；不触及旧工程、工具链或公共向量。源码未commit/push/发布，构建不触及用户凭据。
