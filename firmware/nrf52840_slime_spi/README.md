# nRF52840 ProMicro SPI 桥接固件（PD Hub v0.4）

## 两种使用方式

### 1. 立即可用：PlatformIO 联调固件（本目录 `src/main.cpp`）
使用已缓存的 `nordicnrf52` + Arduino 框架，直接驱动 **PD Hub v0.4 实板引脚**（`NRF_SPIM2`，4 MHz，Mode 0，EasyDMA）：
- `SCK = P0.02` (`002`)
- `MOSI = P1.15` (`115`)
- `MISO = P1.13` (`113`)
- `CS = P1.11` (`111`)
- `J_PAIR = P0.06` (`006`，低电平有效，内部上拉)

编译命令：
```powershell
cd firmware/nrf52840_slime_spi
pio run
```
串口命令（115200，**`DTR=True`**）：
- `t`：开关 **10 点 × 100 Hz 合成全追测试流**（用于在刷真实 SmolSlime ESB 前，完整端到端打通 `nRF52840 → SPI → ESP32-S3 → USB → Quest APK / PC Relay → SlimeVR Server UDP 6969`！）
- `p` / `x`：进入 / 退出配对状态
- `s`：打印收发帧计数与状态

### 2. 量产接入：上游 `SlimeVR-Tracker-nRF-Receiver`（Zephyr / nRF Connect SDK）
本目录 `./zephyr_smolslime_overlay/` 提供可直接合入上游 Zephyr 接收端工程的 overlay 与 C 驱动：
1. 将 `promicro_nrf52840_pdhub.overlay` 通过 `-DDTC_OVERLAY_FILE=...` 挂入工程；
2. 将 `slime_spi_sink.c` / `slime_spi_sink.h` 加入 `CMakeLists.txt`；
3. 在接收端 ESB 解包回调里调用 `pdhub_spi_sink_push(...)`，并在 2 ms 周期工作队列里调用 `pdhub_spi_sink_flush_if_due()`；
4. 在主循环轮询 `pdhub_spi_sink_pop_cmd(...)` 响应 Quest / PC 下发的 `CYQ2` / `CYQ0` 配对指令；
5. **建议 ESB 信道避让**：在 `SlimeVR-Tracker-nRF-Receiver` 中将 ESB 信道锁定/偏置到 **2460–2480 MHz** 高段，避开眼追 ESP-NOW **信道 1（2402–2422 MHz）**！

> **线协议一致性**：两种固件与 `ESP32-S3 dongle_s3.ino` 共用同一份 `128 B` 定长 DMA 帧定义（`CSL1` 上行 + `CSC1` 下行，见 `../common/slime_spi_protocol.hpp`）。
