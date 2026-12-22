"""Bounded all-software acceptance orchestrator.
Only software checks are executed; device/Quest/Cymple App hardware gates remain explicit NOT_RUN.
SPDX-License-Identifier: GPL-3.0-or-later
"""
import argparse, json, os, subprocess, sys, time
from pathlib import Path
try:
    sys.stdout.reconfigure(errors='replace')
    sys.stderr.reconfigure(errors='replace')
except AttributeError:
    pass
ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def _sdk_tool(name):
    sdk_env = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not sdk_env:
        return None
    bt = Path(sdk_env) / 'build-tools/34.0.0'
    for cand in (bt / f'{name}.exe', bt / f'{name}.bat', bt / name):
        if cand.exists():
            return cand
    return None


def run(name, cmd, timeout, cwd=ROOT.parent):
    started = time.monotonic(); print(f'[{name}] RUN {subprocess.list2cmdline([str(x) for x in cmd])}', flush=True)
    try:
        p = subprocess.run([str(x) for x in cmd], cwd=cwd, text=True, encoding='utf-8', errors='replace', capture_output=True, timeout=timeout)
        output = (p.stdout + '\n' + p.stderr).strip()
        print(f'[{name}] {"PASS" if p.returncode == 0 else "FAIL"} exit={p.returncode} elapsed={time.monotonic()-started:.2f}s', flush=True)
        if output:
            print(output[-4000:], flush=True)
        return {'name': name, 'status': 'PASS' if p.returncode == 0 else 'FAIL', 'exit': p.returncode,
                'elapsed_s': round(time.monotonic() - started, 3), 'command': [str(x) for x in cmd],
                'output_tail': output[-4000:]}
    except subprocess.TimeoutExpired as ex:
        print(f'[{name}] FAIL TIMEOUT after {timeout}s', flush=True)
        return {'name': name, 'status': 'FAIL', 'exit': 124, 'elapsed_s': timeout, 'command': [str(x) for x in cmd],
                'output_tail': 'TIMEOUT ' + str(ex)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--suite', required=True, choices=('protocol', 'pc', 'android', 'integration', 'all-software'))
    a = ap.parse_args()
    results = []
    protocol = [PY, '-I', ROOT / 'protocol_tests/run.py', '--suite', 'all']
    cross = [PY, '-I', ROOT / 'protocol_tests/cross_language.py', '--vectors', ROOT / 'protocol_tests/vectors/golden-v1.json', '--android-java', '--pc-python', '--firmware-build-check']
    integration = [PY, '-I', ROOT / 'protocol_tests/integration.py', '--duration-seconds', '5', '--fault-profile', 'all', '--output', ROOT / 'protocol_tests/out/integration.json']
    if a.suite in ('protocol', 'all-software'):
        results.append(run('protocol-reference-and-models', protocol, 120))
    if a.suite in ('pc', 'all-software'):
        results.append(run('pc-unittest-entry', [PY, '-I', ROOT / 'pc/run_tests.py'], 180))
        results.append(run('pc-unittest-discovery', [PY, '-I', '-m', 'unittest', 'discover', '-s', ROOT / 'pc/tests', '-v'], 180))
    if a.suite in ('android', 'all-software'):
        results.append(run('android-jvm', [PY, '-I', ROOT / 'android/run_tests.py'], 180))
        results.append(run('android-apk-build-offline', [PY, '-I', ROOT / 'android/build.py', '--debug', '--offline'], 600))
        apk = ROOT / 'android/out/cymple-ch347-bridge-debug.apk'
        aapt2 = _sdk_tool('aapt2')
        apksigner = _sdk_tool('apksigner')
        results.append(run('android-aapt2-badging', [aapt2, 'dump', 'badging', apk], 60) if (apk.exists() and aapt2) else {'name': 'android-aapt2-badging', 'status': 'NOT_RUN', 'reason': 'APK or ANDROID_HOME missing'})
        results.append(run('android-apksigner-verify', [apksigner, 'verify', '--verbose', apk], 60) if (apk.exists() and apksigner) else {'name': 'android-apksigner-verify', 'status': 'NOT_RUN', 'reason': 'APK or ANDROID_HOME missing'})
    if a.suite in ('all-software',):
        results.append(run('cross-language-golden', cross, 900))
        results.append(run('firmware-ownership-model', [PY, '-I', ROOT / 'firmware/tests/ownership_model.py'], 120))
        results.append(run('firmware-release-both-eyes', [PY, '-I', ROOT / 'firmware/build.py', '--eye', 'all'], 900))
        results.append(run('java-python-cymple-fault-integration', integration, 900))
    if a.suite == 'integration':
        results.append(run('java-python-cymple-fault-integration', integration, 900))
    bad = [r for r in results if r.get('status') != 'PASS']
    report = {'schema': 'cymple-bridge-all-software-v1', 'results': results,
              'hardware_gates': [{'name': 'Quest USB/SPI/electrical', 'status': 'NOT_RUN'}, {'name': 'ESP32 camera/flash', 'status': 'NOT_RUN'},
                                 {'name': 'real Cymple App inference', 'status': 'NOT_RUN'}, {'name': 'measured latency/exposure sync', 'status': 'NOT_RUN'}]}
    out = ROOT / 'tools/out/all-software.json'; out.parent.mkdir(exist_ok=True); out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('ALL_SOFTWARE', 'FAIL' if bad else 'PASS', 'results=' + str(len(results)), 'report=' + str(out), flush=True)
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
