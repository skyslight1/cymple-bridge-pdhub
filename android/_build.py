# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline standard-library build helpers; no downloads or Gradle dependencies."""
from pathlib import Path
import os, subprocess

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'out'
_sdk_env = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
SDK = Path(_sdk_env) if _sdk_env else Path('android-sdk')
BT = SDK / 'build-tools/34.0.0'


def tool(name):
    for cand in (BT / f'{name}.exe', BT / f'{name}.bat', BT / name):
        if cand.exists():
            return cand
    return BT / name


def require_sdk():
    if not _sdk_env or not SDK.exists():
        raise SystemExit('FAIL: set ANDROID_HOME (or ANDROID_SDK_ROOT) to your Android SDK directory containing platforms/android-34 and build-tools/34.0.0')


def run(args, **kw):
    args = [str(a) for a in args]
    print('+', subprocess.list2cmdline(args), flush=True)
    subprocess.run(args, check=True, **kw)


def jvm():
    dest = OUT / 'jvm'; dest.mkdir(parents=True, exist_ok=True)
    sources = sorted((ROOT / 'core').rglob('*.java')) + sorted((ROOT / 'jvm').rglob('*.java')) + sorted((ROOT / 'tests').rglob('*.java'))
    run(['javac', '--release', '8', '-encoding', 'UTF-8', '-d', dest, *sources])
    return dest
