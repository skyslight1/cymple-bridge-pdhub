# 开源发布前检查清单

在把本仓库推送到公开 Git 平台（如 GitHub）之前，请逐项确认以下内容：

## 1. 隐私与敏感信息（已完成全库脱敏扫描）
- [x] **无硬编码 Wi-Fi 凭据**：已扫描全部源码与文档，未包含个人路由器 SSID 或密码。
- [x] **无个人商城跟踪参数与私表链接**：未包含任何商城跟踪参数、优惠券/结算页 URL 或个人元器件库存表格链接。
- [x] **已剔除临时密钥与本地抓取记录**：未拷贝 `debug-test.keystore`、`pc/out/`、`hardware_tests/`（含本机驱动与抓拍图片）、`tools/out/`、`.zcode/config.json`。
- [x] **已完成历史文档与源码路径脱敏**：已将全部开发机用户名、盘符路径（`<USER_HOME>` / `<REPO_ROOT>` / `<WORKSPACE_ROOT>` / `<CACHE_DIR>` / `<TOOLS_DIR>`）及示例内网 IP（`<PC_IP>` / `<QUEST_IP>`，保留 ESP32 标准热点默认 `192.168.4.1`）替换完毕；`MainActivity.java` 默认 IP 输入框已清空。
- [x] **保留合法上游版权署名**：`Ch347Packets.java` 与 `archive/esp-optimized-patch/` 中的上游开源作者署名（GPL 要求）已按原样保留。

## 2. 可移植性（已完成环境变量改造）
- [x] `enclosure/build_enclosure_v04.py`：已改为相对于脚本自身目录输出，可直接复现。
- [x] `firmware/build.py`：已改为读取 `ARDUINO_CLI` / `ARDUINO_CLI_CONFIG` / `FIRMWARE_BUILD_CACHE`（默认查找 `PATH` 中的 `arduino-cli` 与相对缓存目录 `.build_cache`）。
- [x] `android/_build.py` & `android/build.py`：已改为读取 `ANDROID_HOME` / `ANDROID_SDK_ROOT` / `JAVA_HOME`，无本机硬编码路径。
- [x] `tools/verify.py` & `tools/install_ch347_official_driver.ps1`：已改为读取环境变量或显式命令行参数。

## 3. 许可证与合规（发布二进制前必查）
- [x] 根目录已附 `LICENSE`（GPL-3.0）与 `THIRD_PARTY_NOTICES.md`。
- [x] 不捆绑闭源 Cymple 程序、`cympleface.dll`、模型文件或 WCH 官方闭源库。
- [ ] **若计划分发预编译 `.bin` / `.apk`（GitHub Releases）**：请按 `THIRD_PARTY_NOTICES.md` 补齐实际链接的 Arduino-ESP32 `3.3.12` / ESP-IDF `5.5.5` / `esp32-camera` 组件许可与 `NOTICE`，并使用你自己的正式签名密钥重新签名 Android APK（勿直接发布本地测试签名 `debug` APK）。
- [ ] **上游版权核对**：本仓库中 `archive/esp-optimized-patch/` 与部分相机参数参考来自 `Project_Cymple`（GPLv3），公开发布前请确保保留原始上游署名与 commit 引用。
- [ ] **EasyEDA Pro / 硬件许可**：如希望 `hardware/` 与 `enclosure/` 使用单独硬件协议（例如 CERN-OHL 或 CC-BY-SA），可在根目录 `README.md` 与对应子目录补充说明；当前默认随仓库提供。

## 4. 硬件文档与生产前必查（尚未实物验证）
- [ ] **PCB `M2` 占位符**：`hardware/fab/` 提交 SMT 时务必将 `M2`（`C9900236824`）设为 **DNP（不贴）**。
- [ ] **TVS 料号核对**：`C357962`（`D2/D3/D4` `SMBJ5.0CA`）下单前须在立创库复核有效料号、封装、极性与库存。
- [ ] **保险丝降额提示**：`F1`（`1206L300/6NR`，6V max / 3A）在 5V 轨耐压裕量偏紧且封闭温升有降额，满载长期运行需关注温升。
- [ ] **外壳与五金**：`docs/HARDWARE_DESIGN_v04.md` 与 `docs/USER_GUIDE.md` 已将四角锁壳螺丝从旧备注 `20 mm` 更正为 **`M2.5 × 22 mm`（平底沉孔配圆柱头/盘头）**；打印前请实测 `3007` 风扇孔距是否为 `24×24 mm M2.5`。
- [ ] **状态标注**：PD Hub `v0.4 RC1` PCB 与 `v0.4` 外壳均已完成软件 DRC / 网格验证，**尚未打样与实物试装**，建议在 Release 说明中明确标注 `RC1 (Unverified on hardware)`。
- [ ] **PD Hub 固件待补全**：当前 `firmware/dongle_s3/dongle_s3.ino` 已实现 ESP-NOW v2.0 接收与 USB-OTG 转发，**尚未合入** `FUSB302BMPX` `PR_SWAP` 协议栈及 `nRF52840 ↔ ESP32-S3` SPI2 全追数据转发逻辑，请在开源 README/Issue 中列为 Roadmap 或 `WIP`。

## 5. Git 仓库初始化参考命令
```bash
cd "<REPO_ROOT>"
git init
git status
git add .
git commit -m "chore: initial open-source release structure"
```
