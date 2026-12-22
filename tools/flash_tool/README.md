# Cymple 全合一刷机 · 配网 · 装 APK 工具（源码与打包说明）

面向零基础用户的 Windows 图形界面工具：
- **1. 一键刷写固件 + 直写 2.4GHz Wi-Fi（NVS）**：自动检测串口、内建 3 块板子引导说明、烧录地址固定 `0x0`、防止误刷 OTA 小包、中文报错翻译；**支持刷机时直接将 Wi-Fi 写入 `cymplebridge` NVS 分区（`0x9000`），或对已刷好的板子 2 秒单独串口写入 Wi-Fi**（免连热点！）。
- **2. 无线改 Wi-Fi（备用）**：自动扫描 `Cymple-Setup-*` 热点 → 临时连接 → 调用 `POST http://192.168.4.1/wifi` → 自动切回原本的 Wi-Fi（日志隐藏密码）。
- **3. 一键装 Quest APK**：内建 `ADB`（`adb.exe` + 3 个运行库 DLL）和桥接 APK，免装 SideQuest / Android SDK，一键检测授权、安装并自动打开。
- **4. 局域网快捷管理**：一键检测 `status.json`、打开网页控制台、修改 Wi-Fi 与远程重启。

## 直接运行（开发者）
```powershell
python -m pip install pyserial
python tools/flash_tool/cymple_flasher.py
```

## 打包全合一单文件 EXE
```powershell
python -m pip install pyinstaller pyserial
python tools/flash_tool/build_exe.py `
  --esptool <path-to-esptool.exe> `
  --firmware-dir <dir-with-merged-bins> `
  --adb-dir <path-to-platform-tools> `
  --apk <path-to-apk> `
  --name Cymple一键刷机配网装APK工具
```
