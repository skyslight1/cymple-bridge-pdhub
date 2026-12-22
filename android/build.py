# SPDX-License-Identifier: GPL-3.0-or-later
import argparse, hashlib, os, shutil, sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _build import ROOT, OUT, SDK, require_sdk, run, tool

p = argparse.ArgumentParser()
p.add_argument('--debug', action='store_true', required=True)
p.add_argument('--offline', action='store_true', required=True)
p.parse_args()
require_sdk()
OUT.mkdir(exist_ok=True)
print('AGP cache:', list((Path.home() / '.gradle/caches/modules-2/files-2.1/com.android.tools.build/gradle').glob('*')), '; using installed standard SDK only')
jar = SDK / 'platforms/android-34/android.jar'
classes = OUT / 'apk-classes'; classes.mkdir(exist_ok=True)
dex = OUT / 'dex'; dex.mkdir(exist_ok=True)
run(['javac', '--release', '8', '-g:none', '-encoding', 'UTF-8', '-classpath', jar, '-d', classes, *sorted((ROOT / 'core').rglob('*.java')), *sorted((ROOT / 'app').rglob('*.java'))])
assets = OUT / 'assets'; assets.mkdir(exist_ok=True)
shutil.copyfile(ROOT.parent / 'protocol_tests/vectors/tiny.jpg', assets / 'tiny.jpg')
base = OUT / 'base.apk'
run([tool('aapt2'), 'link', '-I', jar, '--manifest', ROOT / 'AndroidManifest.xml', '-A', assets, '-o', base])
classesjar = OUT / 'classes.jar'
with zipfile.ZipFile(classesjar, 'w') as z:
    for f in classes.rglob('*.class'):
        z.write(f, f.relative_to(classes).as_posix())
run(['java', '-cp', SDK / 'cmdline-tools/latest/lib/r8.jar', 'com.android.tools.r8.D8', '--lib', jar, '--min-api', '26', '--output', dex, classesjar])
unsigned = OUT / 'unsigned.apk'; shutil.copyfile(base, unsigned)
with zipfile.ZipFile(unsigned, 'a') as z:
    for f in dex.glob('*.dex'):
        z.write(f, f.name)
aligned = OUT / 'aligned.apk'
run([tool('zipalign'), '-f', '4', unsigned, aligned])
key = OUT / 'debug-test.keystore'
keytool_cmd = shutil.which('keytool')
if not keytool_cmd and os.environ.get('JAVA_HOME'):
    for cand in (Path(os.environ['JAVA_HOME']) / 'bin/keytool.exe', Path(os.environ['JAVA_HOME']) / 'bin/keytool'):
        if cand.exists():
            keytool_cmd = str(cand)
            break
if not key.exists():
    if not keytool_cmd:
        raise SystemExit('FAIL: keytool not found; install a JDK or set JAVA_HOME')
    run([keytool_cmd, '-genkeypair', '-keystore', key, '-storepass', 'android', '-keypass', 'android', '-alias', 'cymple-debug-only', '-dname', 'CN=Disposable Cymple Debug Test, O=Local Test, C=XX', '-keyalg', 'RSA', '-keysize', '2048', '-validity', '3650', '-storetype', 'JKS'])
apk = OUT / 'cymple-ch347-bridge-debug.apk'
run([tool('apksigner'), 'sign', '--ks', key, '--ks-key-alias', 'cymple-debug-only', '--ks-pass', 'pass:android', '--key-pass', 'pass:android', '--out', apk, aligned])
run([tool('apksigner'), 'verify', '--verbose', apk])
run([tool('aapt2'), 'dump', 'badging', apk])
print('APK', apk, 'SHA256', hashlib.sha256(apk.read_bytes()).hexdigest(), 'DEBUG TEST SIGNATURE ONLY; DO NOT PUBLISH')
