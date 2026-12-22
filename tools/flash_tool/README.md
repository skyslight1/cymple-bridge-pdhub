# Cymple 一键刷机与配网工具（源码与打包说明）

面向零基础用户的 Windows 图形界面工具：
- **一键刷写固件**：自动检测串口、内建 3 块板子引导说明、烧录地址固定 `0x0`、防止误刷 OTA 小包、中文报错翻译。
- **一键无线配网**：自动扫描 `Cymple-Setup-*` 热点 → 临时连接 → 调用 `POST http://192.168.4.1/wifi` → 自动切回原本的 Wi-Fi（不在日志里显示密码）。
- **局域网快捷管理**：一键检测 `status.json`、打开网页控制台、修改 Wi-Fi 与远程重启。

## 直接运行（开发者）
需要 Python 3.10+ 与 `pyserial`（`tkinter` 为 Windows Python 自带）：
```powershell
python -m pip install pyserial
python tools/flash_tool/cymple_flasher.py
```

## 打包单文件 EXE
```powershell
python -m pip install pyinstaller pyserial
# 仅内嵌 esptool.exe（推荐放到固件同目录）：
python tools/flash_tool/build_exe.py --esptool <path-to-esptool.exe>

# 全内嵌单文件（含 esptool.exe + 3 个 0x0 整包固件，双击即用、完全离线）：
python tools/flash_tool/build_exe.py --esptool <path-to-esptool.exe> --firmware-dir <dir-with-merged-bins>
```
