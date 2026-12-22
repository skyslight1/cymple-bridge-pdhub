# SPDX-License-Identifier: GPL-3.0-or-later
"""使用 PyInstaller 构建零基础单文件 Windows EXE（可选内嵌 esptool 与 3 个整包固件）."""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def find_esptool_bin(explicit):
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    env = os.environ.get("ESPTOOL_PATH")
    if env and Path(env).exists():
        return Path(env)
    found = shutil.which("esptool.exe") or shutil.which("esptool")
    if found:
        return Path(found)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--esptool", default="", help="esptool.exe 路径（也可用 ESPTOOL_PATH 环境变量）")
    ap.add_argument("--firmware-dir", default="", help="可选：包含 left/right/dongle_s3 整包 .bin 的目录，一并打包进单文件 EXE")
    ap.add_argument("--name", default="Cymple一键刷机配网工具", help="输出 EXE 名称（不含 .exe）")
    args = ap.parse_args()

    sep = ";" if sys.platform == "win32" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name", args.name,
        "--distpath", str(HERE / "dist"),
        "--workpath", str(HERE / "build"),
        "--specpath", str(HERE / "build"),
    ]

    esptool = find_esptool_bin(args.esptool)
    if esptool:
        print(f"Embedding esptool: {esptool}")
        cmd.extend(["--add-binary", f"{esptool}{sep}."])
    else:
        print("WARNING: esptool.exe not found; EXE will require esptool.exe alongside it or in PATH.")

    if args.firmware_dir:
        fw_dir = Path(args.firmware_dir)
        for fname in ("left-esp32cam-merged-0x0.bin", "right-esp32cam-merged-0x0.bin", "dongle-esp32s3-merged-0x0.bin"):
            cand = fw_dir / fname
            if cand.exists():
                print(f"Embedding firmware: {cand}")
                cmd.extend(["--add-data", f"{cand}{sep}firmware"])
            else:
                print(f"WARNING: missing firmware {cand}")

    cmd.append(str(HERE / "cymple_flasher.py"))
    print("RUN:", " ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"DONE: {HERE / 'dist' / (args.name + '.exe')}")


if __name__ == "__main__":
    main()
