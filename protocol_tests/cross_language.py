"""Compare frozen vectors across real language entry points.
No expected bytes are generated from a tested implementation.
SPDX-License-Identifier: GPL-3.0-or-later
"""
import argparse, json, os, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT/'protocol_tests/vectors/golden-v1.json'
PY = sys.executable

def run(cmd, timeout=180):
    print('+', subprocess.list2cmdline([str(x) for x in cmd]), flush=True)
    return subprocess.run([str(x) for x in cmd], cwd=ROOT.parent, text=True,
                          encoding='utf-8', errors='replace', capture_output=True, timeout=timeout)

def expected_map(doc, allowed):
    out={}
    for item in doc['packets']:
        if item['codec'] in allowed: out[item['id']]=item
    if 'c3' in allowed:
        for item in doc['c3_streams']: out[item['id']]=item
    return out

def verify_result(path, expected, implementation):
    doc=json.loads(path.read_text(encoding='utf-8'))
    assert doc.get('schema')=='cymple-bridge-vector-result-v1', doc
    assert doc.get('implementation')==implementation, doc
    assert doc.get('unsupported')==[], doc.get('unsupported')
    rows=doc.get('results',[])
    assert len(rows)==len(expected),(len(rows),len(expected))
    seen=set()
    for row in rows:
        ident=row.get('id'); assert ident in expected and ident not in seen, ident
        seen.add(ident); vector=expected[ident]
        assert row.get('error')==vector.get('expected_error'),(ident,row.get('error'),vector.get('expected_error'))
        if row.get('error') is None:
            wanted=vector.get('wire_hex',vector.get('expected_hex'))
            assert row.get('encoded_hex')==wanted,(ident,'reencode mismatch')
    assert seen==set(expected),(set(expected)-seen)
    return len(rows)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--vectors',default=str(FIX)); ap.add_argument('--android-java',action='store_true')
    ap.add_argument('--pc-python',action='store_true'); ap.add_argument('--firmware-build-check',action='store_true')
    ap.add_argument('--out',default=str(ROOT/'protocol_tests/out/cross-language.json'))
    a=ap.parse_args(); fixture=json.loads(Path(a.vectors).read_text(encoding='utf-8')); report=[]
    if not (a.android_java or a.pc_python or a.firmware_build_check):
        ap.error('select at least one real implementation gate')
    with tempfile.TemporaryDirectory(dir=ROOT/'protocol_tests') as td:
        temp=Path(td)
        if a.android_java:
            out=temp/'android.json'
            r=run([PY,'-I',str(ROOT/'android/vector_cli.py'),'--vectors',a.vectors,'--out',out])
            if r.returncode: print(r.stdout+r.stderr,file=sys.stderr); return 1
            n=verify_result(out,expected_map(fixture,{'spi','net','command'}|{'c3'}),'android-java')
            report.append({'implementation':'android-java','vectors':n,'status':'PASS'})
        if a.pc_python:
            out=temp/'pc.json'
            r=run([PY,'-I',str(ROOT/'pc/run.py'),'vector-codec','--vectors',a.vectors,'--out',out])
            if r.returncode: print(r.stdout+r.stderr,file=sys.stderr); return 1
            n=verify_result(out,expected_map(fixture,{'net','cymple'}),'pc-python')
            report.append({'implementation':'pc-python','vectors':n,'status':'PASS'})
        if a.firmware_build_check:
            build=ROOT/'firmware/build.py'
            if not build.is_file(): print('NOT_RUN firmware build entry missing',file=sys.stderr); return 2
            r=run([PY,'-I',str(build),'--eye','all','--codec-selftest'],timeout=600)
            print(r.stdout,end='')
            if r.returncode: print(r.stderr,file=sys.stderr); return 1
            report.append({'implementation':'firmware-arduino','status':'PASS','qualification':'compile-only; device NOT_RUN'})
    Path(a.out).parent.mkdir(parents=True,exist_ok=True)
    Path(a.out).write_text(json.dumps({'schema':'cymple-bridge-cross-language-v1','results':report},indent=2),encoding='utf-8')
    print('CROSS_LANGUAGE PASS',json.dumps(report,separators=(',',':')))
    return 0
if __name__=='__main__':
    try: raise SystemExit(main())
    except (AssertionError,KeyError,ValueError,subprocess.TimeoutExpired) as ex:
        print('CROSS_LANGUAGE FAIL',ex,file=sys.stderr); raise SystemExit(1)
