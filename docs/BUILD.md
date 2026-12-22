# 构建与软件检查

以下命令在 Windows Git Bash、工作目录 `<WORKSPACE_ROOT>` 执行。仅构建和软件测试，不刷机、不安装 APK、不启动真实 Cymple。本轮文档任务没有运行下列构建/测试；给定子任务结果与现存报告是历史依据，软件最终验收待总控。入口已按实际源码核对，勿使用计划阶段的 Gradle/PlatformIO 示例替代当前入口。

## 已使用的工具与本机路径

|工具|当前配置/用途|依据|
|---|---|---|
|Python|PATH `python`，此前实际版本3.14.7；PC文档声明3.10+，其它版本未本轮测试|`docs/pc_toolchain_evidence.md:102`、`pc/README.md:3`|
|Arduino CLI|`<TOOLS_DIR>/ArduinoCLI/arduino-cli.exe`，1.5.1；显式配置 `<TOOLS_DIR>/ArduinoCLI/arduino-cli.yaml`|`firmware/build.py:5`、证据文档工具表|
|ESP32 core|严格3.3.12，IDF5.5.5；FQBN `esp32:esp32:esp32cam:FlashMode=dio,FlashFreq=40`|`firmware/build.py:7,19-22,54`|
|Java|PATH java/javac，此前版本21.0.10；源码 `--release 8`|`android/_build.py:15-16`、`android/build.py:10`|
|Android SDK|`<TOOLS_DIR>/android-sdk`，可用 ANDROID_HOME 覆盖；platform android-34、build-tools34.0.0、cmdline-tools/latest/lib/r8.jar|`android/_build.py:7-8`、`android/build.py:9-24`|
|测试签名工具|实际脚本调用 `<TOOLS_DIR>/jdk-25/jdk-25.0.5+8-jre/bin/keytool.exe`，只生成项目 disposable keystore|`android/build.py:21-24`|
|ADB / esptool|仅到货安装/备份/刷机用；`<TOOLS_DIR>/ADB/adb.exe`、`<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esptool_py/5.3.1/esptool.exe`|证据工具表；本轮只核对 esptool 路径存在|

本项目无 pip、NDK、libusb、HID、WCH 动态库依赖。APK 使用 javac → aapt2 link → SDK R8 D8 → zipalign → apksigner，未使用 AGP/Gradle task。不要将 `<TOOLS_DIR>/jdk-25` 猜成完整 JDK 并设置 JAVA_HOME。SDK/core 缺失则停止并核查工具清单，不自动联网安装；大缓存保留在 D 盘。

## 固件

```bash
python -I cymple_ch347_bridge/firmware/build.py --eye all
python -I cymple_ch347_bridge/firmware/build.py --eye all --codec-selftest
python -I cymple_ch347_bridge/firmware/tests/ownership_model.py
```

左右也可分别 `--eye left` / `--eye right`。构建脚本核对 core 版本，然后执行 Arduino CLI compile 并记录完整 argv（`firmware/build.py:18-55`）。缓存为 `<CACHE_DIR>/cymple_ch347_bridge/firmware/{release,codec-selftest}/{left,right}`，交付输出为 `firmware/out/{release,codec-selftest}/{left,right}/`。每目录包含 `.ino.bin`、`.ino.bootloader.bin`、`.ino.partitions.bin`、`.ino.merged.bin`、ELF/map、`build.log`、`manifest.json`。manifest 记录 eye_id、引脚、FQBN、源码/产物SHA256与 `device_execution=NOT_RUN`。

codec-selftest 包含公共20个合法SPI编码向量的 static_assert 和资源/进度 constexpr 断言，**仅交叉编译，不等于 C++ 主机运行或 ESP 设备执行**。Python ownership 11项是模型检查，不证明真实 DMA/ISR/heap 故障注入。

## APK 与 Java 核心

```bash
python -I cymple_ch347_bridge/android/run_tests.py
python -I cymple_ch347_bridge/android/build.py --debug --offline
<TOOLS_DIR>/android-sdk/build-tools/34.0.0/aapt2.exe dump badging cymple_ch347_bridge/android/out/cymple-ch347-bridge-debug.apk
<TOOLS_DIR>/android-sdk/build-tools/34.0.0/apksigner.bat verify --verbose cymple_ch347_bridge/android/out/cymple-ch347-bridge-debug.apk
python -I cymple_ch347_bridge/android/vector_cli.py --vectors cymple_ch347_bridge/protocol_tests/vectors/golden-v1.json --out cymple_ch347_bridge/android/out/vectors.json
```

输出 APK 包名 `org.cymple.ch347bridge`、minSdk26、targetSdk34、connectedDevice 前台服务。签名只应显示校验有效，不代表设备安装/USB权限/后台行为通过。`android/out/debug-test.keystore` 为脚本生成的测试材料；删除后会重新生成，证书改变可能导致 `adb install -r` 签名冲突，按回滚文档处理，勿碰用户签名密钥。构建含生成/打包时间因素，重建APK或自测固件哈希可能变化，交付前重新采集，不能照抄历史值。

## PC、协议与集成

```bash
python -I cymple_ch347_bridge/pc/run_tests.py
python -I -m unittest discover -s cymple_ch347_bridge/pc/tests -v
python -I cymple_ch347_bridge/protocol_tests/run.py --suite all
python -I cymple_ch347_bridge/protocol_tests/cross_language.py --vectors cymple_ch347_bridge/protocol_tests/vectors/golden-v1.json --android-java --pc-python --firmware-build-check
python -I cymple_ch347_bridge/protocol_tests/integration.py --duration-seconds 5 --fault-profile all --output cymple_ch347_bridge/protocol_tests/out/integration.json
```

跨语言比较 frozen fixture，Android87项、PC31项为给定实现结果的规模；不要为消除失败重生成golden。集成启动真实Java模拟源、Python receiver和独立Cymple V2 oracle进程，校验每眼至少5帧JPEG及hash；它验证软件网络链路，不验证 Android 系统API或真实App。conflict/timeout 当前为独立reference model，未具备跨端进程故障注入。模拟帧数随调度变化，不是硬件帧率或延迟。

## 统一验收入口

```bash
PYTHONIOENCODING=utf-8 python -I cymple_ch347_bridge/tools/verify.py --suite all-software
```

实际入口 `tools/verify.py:32-60` 依次运行协议14 tests、PC两个28-test入口、JVM19 assertions、offline APK、badging/签名、跨语言含固件自测编译、ownership11 tests、release两眼编译、故障集成。只运行此完整入口才可报告该门禁本轮通过，单项帮助/静态核对不能替代。结果写 `tools/out/all-software.json`，每项记录命令、退出码、输出尾部，任一失败/NOT_RUN返回非零。设备、真实App、吞吐/延迟和曝光同步仍固定NOT_RUN。此前报告全PASS不自动授予本次最终交付通过，详见 DELIVERY。
