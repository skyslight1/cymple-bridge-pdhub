# 第三方来源、许可证与分发边界

本项目新增代码选择 **GPL-3.0-or-later**，依据 `docs/IMPLEMENTATION_PLAN.md:9-11` 与各源码 SPDX。完整GPLv3文本为根目录LICENSE，原文逐字复用本地 `_research_Project_Cymple/LICENSE`，未修改许可文本；“or later”选择由本声明及源码SPDX表达。2026-11-12项目修改：将相机配置适配为双眼SPI Slave，实现Android bulk/网络桥接、PC适配及测试，与原无线固件有别。无担保，详见LICENSE。

本表区分参考资料、链接依赖、构建工具和闭源外部应用；不会把未知许可头文件/库或已有逆向产物改称可自由分发。来源证据为本轮读取的 `docs/firmware_usb_evidence.md:32-43,45-130`、`docs/pc_toolchain_evidence.md:88-121`；除注明本轮本机头核对外，版本/维护信息是此前证据作者记录，不是本轮重新联网验证。

|来源/固定身份|使用与许可|依赖、权限/外发和分发处理|
|---|---|---|
|Project_Cymple，本地commit `41362729fb5cc488c4fc0f41b6fd09057045203a`，`esp源代码/src/camCfg.h`、`esp32cam.cpp`|GPLv3；`firmware/common/bridge.hpp:1-3`保留适配说明，camera引脚/QVGA/quality/双buffer参考|不复制无线主链路/资源泄漏；保留上游版权与GPL及对应源码。根LICENSE来源为本地GPLv3完整文本。作者身份不凭空补填，上游原有声明随引用源保留|
|[flashrom](https://github.com/flashrom/flashrom/tree/35c679c7ecd1db67649b950ee0b0b4f74a540ef1)，`programmers/ch347_spi.c`、`include/ch347_spi.h`|GPL-2.0-or-later；copyright 2022 Nicholas Chin；C0/C1/C3命令/边界参考及适配；`android/core/org/cymple/ch347bridge/core/Ch347Packets.java:1-4`保留署名/上游SPDX|按兼容GPLv3方案提供本项目对应源码，不捆绑flashrom C程序/libusb；不是WCH官方完整USB协议保证|
|[WCH官方ch341par_linux](https://github.com/WCHSoftGroup/ch341par_linux/tree/c8216f2fe39d763d3d71815fd071194d77063981)，[ch347](https://github.com/WCHSoftGroup/ch347)|官方模式/驱动身份/API结构只读证据；顶层许可元数据null，驱动MODULE_LICENSE不能替闭源库授权|不捆绑或执行其驱动/SDK二进制，不将未知许可用户库打进APK；Android用系统USB Host API|
|YTEC-info/CH347-Softwares 旧WCH头；i2cy/CH347-HIDAPI `be30eef5aa1881d476bb63bdebfdff957655e183`|前者未知顶层许可，后者MIT但仅作研究；未导入源码/依赖|不安装hidapi，不支持模式2 HID，不因MIT项目存在推定官方HID协议已核验|
|Arduino-ESP32 core3.3.12 / ESP-IDF5.5.5 / esp32-camera|实际固定构建依赖；本轮本机 `cores/esp32/Arduino.h:3-17` 为Arduino Team、LGPL-2.1-or-later；`esp_camera.h:1-15` 为Espressif、Apache-2.0|固件链接SDK代码；core/IDF含不同许可组件与可能预编译库，不能将整个SDK简单标单一许可证。公开二进制分发前须收齐实际链接组件许可/NOTICE、对应源码/可重新链接材料及适用安装信息；本次没有完成完整链接SBOM/SDK再分发许可归档，不能宣称发布合规审计完成|
|Android平台API/SDK34、build-tools34.0.0、SDK R8 D8|构建工具来自本机已安装SDK；APK调用系统UsbManager/UsbRequest/网络/前台服务API，不捆绑android.jar或WCH库|Manifest声明USB Host、INTERNET、网络/Wi-Fi状态、connectedDevice前台服务、通知、wake lock；SDK工具及其许可保留在安装处，不复制工具分发。本轮未做SDK全包许可证审计|
|Java/javac21.0.10、keytool、Python3.14.7、ArduinoCLI1.5.1|已安装构建/运行工具，未嵌入APK或本项目源码包；各自原许可证适用，不由项目GPL重新授权|不捆绑JDK/Python发行版，不安装新依赖；disposable debug key仅项目内测试，非发布签名|
|Pillow（仅fixture生成）|`protocol_tests/build_fixtures.py:1-22`使用本机已有Pillow生成原创8×8中性棋盘JPEG，Pillow使用其原许可；运行接收器/APK不依赖Pillow|本轮未执行生成器、未审计本机Pillow完整许可证，发布若附工具/依赖须另核对；不重生成golden掩盖失败|
|tiny.jpg|原创合成fixture，与项目新增文件一同按GPL-3.0-or-later提供；635字节，SHA256 `3c4512d45d226b82af95eefd40f96a49872f205242da37040488beb8a8e7c5a6`|无人物/相机隐私数据、无下载图像；仅传输测试，不能代表眼模型解算|
|Cymple App4.20.0 / cympleface.dll|独立闭源外部软件；静态核验DLL SHA256 `1576117c501641dd35fdfc1885dbe41a2ff302458383396b24d476887aa4ddd3`，见pc证据|**不捆绑/不重新授权**DLL、模型、逆向密钥、解密材料或历史抓帧；操作者合法安装提供。桥接只实现现有UDP V2输入，不调用私有ABI；App实际兼容待验|

本轮文档工作复用了已审查证据与本机工具，没有新增联网检索/下载/解压/安装，不执行外部工程脚本。此前研究通过gh/API取得公开源码，向服务发送正常请求元数据，不外发本地图像或私有代码（证据文档记录）。运行时Quest向显式配置PC发JPEG，PC默认向127.0.0.1:23303发V2；不自动广播图像、不含遥测服务。UDP CRC/nonce无加密鉴权，部署仅可信局域网，诊断默认本地保存。

当前为本地开发交付，无commit/push/发布。后续分发固件/APK时应同时提供相同版本完整本项目源码、构建脚本、协议/fixture及本许可/署名，并补齐实际链接SDK组件的原许可和必要对应源码/重新链接材料；不能只给二进制或把GPL覆盖到闭源Cymple。debug APK仅测试使用。许可归档未齐项在DELIVERY明确列为发布前待完成，不阻塞本地软件构建，也不冒充已完成法律审核。
