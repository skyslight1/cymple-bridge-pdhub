# 自动 SPI / Wi-Fi 双模式候选固件

实现日期：2026-11-14。当前板内原可用SPI固件未刷写，不把候选编译视为实机通过。

## 行为

- 启动给SPI主机3秒探测窗口。
- 驱动报告完整2048位事务就刷新SPI活动；零长度/短事务不刷新。
- 3秒没有完整SPI事务，回退ESP32自身2.4GHz Wi-Fi。
- SPI重新完成一槽后优先切回SPI，并停止Wi-Fi；不依赖接线存在检测，不保证立即无缝恢复第一帧。
- Wi-Fi用原Cymple UDP V2：心跳23302，类型0/4、4字节、len0或4；来源作为图像目的IP，图像23303，12字节LE包头，最多1388载荷（总UDP包≤1400B防分片），uint8帧序号，每眼flag0/1，5秒心跳过期不发图。
- JPEG仍QVGA灰度（完整对齐原版 Cymple 传感器参数与调用顺序：`GAINCEILING_2X`、`lenc=0`、先 `brightness=2` 后 `special_effect=2` 等，默认 quality 7，可在 Web 控制台通过 `POST /camera` 实时调节画质、亮度、自动/手动曝光及增益上限并一键恢复原版默认，所有参数均存入 NVS）。SPI和网络不同时推帧，只有一个camera任务初始化相机。

## ESP-NOW v2.0 直连 → ESP32-S3 Super Mini → Quest 中继模式

- **互斥优先机制**：
  1. SPI 主机仍是最高优先级（3 秒超时窗口）。
  2. 超时切到无线时，左右眼优先进入 `ESPNOW_PROBE`（固定信道 1 监听 2.5 秒），检测到 S3 接收棒信标后立即进入 **100% 纯净 `ESPNOW_DIRECT`**：关闭 Wi-Fi STA/WebServer/mDNS 后台开销，使用 ESP-NOW v2.0（每片 ≤1404B，含 `"CEN2"` + 12B Cymple V2 头 + ≤1388B JPEG）与高速 PHY（`HT20 MCS4_SGI`，不支持时退 `11G 24M`）点对点直发给 S3，同时继续复用 `GPIO2` / ESP-NOW 双眼同步和右眼 2ms 错峰。
  3. 未插 S3（超时 2.5 秒）或 S3 断开（4 秒无信标）自动无缝回退到原 `WIFI_UDP` + 网页控制台 + Web OTA。
- **接收端**：
  - `firmware/dongle_s3/`：ESP32-S3 Super Mini 固件（`USBMode=default,CDCOnBoot=cdc` TinyUSB OTG），48 槽静态 SRAM 环形队列加 `"CYU2"`/`"CYS2"` 校验帧推给主机，每 200ms 广播 `DongleBeacon`。
  - `android/`：Quest APK 新增 `EspNowUsbTransport` + `EspNowUsbFramer` + `CympleUdpRelay`（默认开启 ESP-NOW S3 模式，可切回 CH347 SPI），直接监听 PC UDP 23302 心跳并通过 Quest 5GHz Wi-Fi 发往 PC 23303。
  - `pc/s3_usb_to_cymple.py`：可选 PC 本地串口联调脚本。

## 低延迟与抗卡顿调度

- **双核解耦**：Core 0 专注 Wi-Fi 驱动、lwIP 与相机 DMA 中断；`cameraTask` 移至 Core 1（优先级 2）专心取图、UDP 发包与同步；Web 控制台与 ArduinoOTA 拆至独立低优先级 `mgmtTask`（Core 1 优先级 1），浏览器轮询 `/status.json` 或 `/logs` 不再阻塞推流。
- **原生 UDP 套接字与自适应节流**：绕过 `WiFiUDP` 每次 `malloc/free` 与额外拷贝，直接使用 lwIP 非阻塞套接字发送；遇 `ENOMEM`/`EAGAIN` 最多退避重试 4 次并设 24ms 单帧截止期，片间动态 `120~800 µs` 节流。
- **双眼错峰不撞包**：左/右眼通过 `GPIO2`（或 ESP-NOW 每 4 帧广播）锁在同一曝光时刻；已锁相时右眼发图前错峰 `2ms`，避免两路 2.4GHz 大包同时轰炸空口。
- **电源与串口兜底**：通过 Wi-Fi 事件回调强制 `WIFI_PS_NONE` 关闭 Modem-Sleep；`frameSync` 的 I2C 写 VTS 与 ESP-NOW 广播延后至发图完成之后；串口日志先检查 TX 缓冲余量防阻塞。

## 首次无线配置

无线回退且没有网络配置，或STA连接15秒未成功，会建立Cymple-Setup-<eye>-<suffix>本地配网热点。连接该热点后访问 http://192.168.4.1 ，填写2.4GHz SSID/密码。仅保存在板内NVS，不打印/回显密码；成功连STA后关闭热点。无默认密码的配置热点仅在可信环境配置，不传公网。已有原固件EEPROM不自动迁移，也不提取用户凭据；首次需重新配网。配置热点没有DNS强制跳转，需手工打开上述地址。ESP32不支持5GHz STA，Quest仍可通过同双频路由5GHz连接PC。

## DMA与切换

SPI任务始终保持可被主机探测；回退期间保留已归驱动的DMA descriptor，不强行释放/重置。current framebuffer等所有在途槽归还后才释放；无线由camera任务取其它可用缓冲发图并归还。恢复SPI时会先读出旧排队槽，可能经历残帧丢弃/重组恢复，不能声称曝光同步或零丢帧。切换中UDP帧可能被中断，原协议接收端应丢弃残帧。

## 无线 OTA 与调试控制台

- 分区方案已切换为 `min_spiffs`（4MB Flash 双 OTA 槽，每槽 `1,966,080` 字节 / 约 1.875MB）。**首次升级必须通过串口按 0 地址刷入 `merged.bin`** 以更新分区表；之后无线 OTA 仅上传应用固件 `left.ino.bin` 或 `right.ino.bin`（切勿上传 `merged.bin`）。
- 处于 Wi-Fi 回退模式（未接 SPI 或 3 秒无完整 SPI 事务）时，HTTP 80 端口在配网热点（`192.168.4.1`）及 STA 局域网下均保持可用：
  - 访问 `http://cymple-left.local/`（左眼）、`http://cymple-right.local/`（右眼）或设备实际 IPv4，可查看实时状态、4KB 环形运行日志（`/logs`）、单帧抓图预览（`/snapshot.jpg`）、相机画质/亮度/曝光/增益上限在线调节与恢复默认（`/camera`）、Wi-Fi 配网、远程重启（`/reboot`）及 Web OTA 上传（`/ota`）。
  - STA 连网后同时启用 ArduinoOTA（UDP/TCP 3232 端口，hostname `cymple-left` / `cymple-right`），可使用 Arduino IDE 或 `espota.py` 无线更新。
- OTA 升级期间会自动锁定保持 Wi-Fi，阻止中途切回 SPI 并暂停常规推图循环。该无线 OTA 与控制台路径为新增代码，尚未实机上电验证。

## 双眼时间同步（方案 B 优先 / 方案 A 自动回退）

- **接线（可选，方案 B）**：将左眼与右眼的 `GPIO2` 之间串联一颗 `330Ω~1kΩ` 保护电阻相连（两板需共地 `GND`）。串口刷机时断开 `GPIO2`（无线 OTA 不受影响）。
- **左眼（Master，`eye=0`）**：通过 `esp_timer` 在预测 VSYNC 时刻向 `GPIO2` 输出 `20 µs` 高脉冲；在 Wi-Fi STA 已连接且非 OTA 时每 4 帧广播一次 16 字节 ESP-NOW `SyncBeacon`。
- **右眼（Slave，`eye=1`）**：
  1. 500ms 内收到 `GPIO2` 硬件上升沿脉冲 → 优先使用 **WIRE（方案 B）**；
  2. 未连线或 500ms 无硬件脉冲，但 1000ms 内收到左眼 ESP-NOW 节拍包 → 自动回退 **ESPNOW（方案 A）**；
  3. 均无信号 → **NONE**，恢复基准 VTS 独立运行。
- **VTS 锁相**：支持 `OV3660`（关 Night Mode `0x3A00` bit2，动态微调 `0x380E/0x380F`）与 `OV2640`（`0x146/0x147` 调整 dummy lines）。左右眼需使用同型号传感器以保证基准帧周期一致；当前仅在左眼单板验证过发送与寄存器初始化，双板锁相收敛待右眼联调验证。

## 文件与产物

源码：firmware/common/{transport_policy.hpp,wireless_fallback.hpp,debug_log.hpp,sync_policy.hpp,frame_sync.hpp,bridge.hpp}。左右正式候选：firmware/out/release/{left,right}/，首次串口刷写使用对应 `merged.bin`，后续无线 OTA 仅使用 `left.ino.bin` / `right.ino.bin`（`min_spiffs`，4MB/DIO40MHz）。自测：firmware/out/codec-selftest/。原SPI-only构建已备份至<CACHE_DIR>/cymple-firmware-archives/spi-before-dual-1794650890163545600/。

## 验证边界

编译期dualTransportSelftest对3秒边界、零位事务、恢复活动及真实12字节Cymple头作静态断言，原DMA所有权11项模型回归通过。编译日志hardware_tests/dual-build.log及dual-selftest-build.log。运行时配网、真实Wi-Fi图像、SPI拔插/恢复、长时间DMA保留压力尚未实机验证；原27fps不能移用于新增Wi-Fi与切换后的候选。

刷写须先核对manifest/备份并进入GPIO0低下载模式，完成后移除GPIO0跳线复位。本轮不自动复位/刷写当前设备，避免未经验证替换可用链路。回滚使用上述原merged固件（对应eye），NVS配置在刷入完整merged后可能丢失；原Flash备份另外在<CACHE_DIR>/cymple-hardware-backups/。
