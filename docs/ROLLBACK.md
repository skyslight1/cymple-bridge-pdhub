# 回滚与恢复

本轮未安装、刷机、发布、commit/push，未修改旧工程、Cymple安装、凭据或防火墙。以下设备步骤仅供到货后实际使用过本项目时操作，本轮未执行。

1. 在Quest Activity点击「停止并释放USB/网络」，或前台通知「停止」。必要时用以下命令停止测试包；USB拔出/系统终止不等于固件driver-owned事务已安全排空，停流后断电再拆接线。

```bash
<TOOLS_DIR>/ADB/adb.exe -s QUEST_SERIAL shell am force-stop org.cymple.ch347bridge
```

2. PC receiver前台按Ctrl+C；等待进程退出、JSONL文件关闭，确认占用的23302/23310释放后再运行旧接收程序。不要结束其它Cymple进程冒充释放桥接端口，不删除整个系统防火墙策略。本项目没有自动创建规则；若操作者另建过专用规则，只撤销自己记录的那条。
3. 先将Quest导出诊断、PC JSONL、manifest、验收记录和已确认的原Flash备份另存D盘受控位置。卸载会丢失APK内保存的PC地址/端口/strict设置；同签名升级通常可保留，签名变化的重建debug包需先卸载再装，不能借用用户发布密钥。

```bash
<TOOLS_DIR>/ADB/adb.exe -s QUEST_SERIAL uninstall org.cymple.ch347bridge
```

4. 恢复ESP：逐板断开CH347及另一板，使用3.3V逻辑UART、稳定板电源，GPIO0接地后复位进入下载。核对板ID、原Flash备份大小/hash及flash-id容量。只有已验证属于该板的全Flash备份才能写回0地址，示例COM7与文件路径需替换。

```bash
<TOOLS_DIR>/ArduinoCLI/data/packages/esp32/tools/esptool_py/5.3.1/esptool.exe --chip esp32 --port COM7 --baud 115200 write-flash 0x0 <CACHE_DIR>/left-before-bridge.bin
```

备份包含原引导/分区/应用/配置，勿加会覆盖原镜像设置的随意flash参数。工具到货先核对子命令help；无原备份时只能使用板卡来源明确的官方恢复镜像和配套说明，不能宣称本项目能还原未知原固件。不要先erase-flash。完成后断电移除GPIO0下载跳线，再上电验证；GPIO15低无ROM日志不是恢复失败判据。

5. 模块断电后按安装前照片/手册恢复原CH347芯片模式/拨码，不能猜HID模式。移除新增SPI线/缓冲/电源连接，核对无回灌再恢复原用途。

软件产物可在所有相关进程停止后按路径逐个删除：`android/out/`（包括disposable debug-test.keystore）、`firmware/out/`、`protocol_tests/out/`、`tools/out/`、`pc/out/`、项目自身`__pycache__/`，以及专属于本项目的 `<CACHE_DIR>/cymple_ch347_bridge/`。先保留需要归档的报告与manifest；不要删除包含唯一原Flash备份的目录。删除测试keystore后重建证书会变化，旧安装需卸载重装。

源码回滚仅移走/删除独立 `<REPO_ROOT>/`，先保存操作者新增修改和验收数据。当前工作区不是Git仓库，无可承诺的git reset目标。本次文档任务回滚只涉及README、LICENSE、THIRD_PARTY_NOTICES与docs下BUILD/INSTALL_ZH/HARDWARE_ACCEPTANCE/ROLLBACK/DELIVERY这八个新增文件，不能因此回滚其它子任务业务源码。

**保留** `_research_Project_Cymple`、`casio_ai_backpack`、`_web_ch347t*`、`<LOCAL_RE_DIR>/`、`<CYMPLE_INSTALL_DIR>/`、已安装SDK/core、其它工程缓存和用户凭据。本项目没有在这些位置写入业务文件，清理时不得扩大范围。
