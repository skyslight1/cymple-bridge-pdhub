"""Bounded software integration gates.

The primary path is a real Java Android simulation process -> real Python receiver
process -> separate Python Cymple V2 oracle process. The oracle has its own parser
and does not import receiver reassembly. No hardware is claimed.
SPDX-License-Identifier: GPL-3.0-or-later
"""
import argparse, hashlib, json, os, signal, socket, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PY=sys.executable
FIX=ROOT/'protocol_tests/vectors/tiny.jpg'


def wait_ready(path, proc, timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if path.exists(): return json.loads(path.read_text(encoding='utf-8'))
        if proc.poll() is not None: raise RuntimeError('process exited before ready: '+str(proc.returncode))
        time.sleep(.02)
    raise TimeoutError('ready timeout '+str(path))


def kill(proc):
    if proc is None: return
    if isinstance(proc, subprocess.CompletedProcess): return
    if proc.poll() is None:
        proc.kill()
    try: proc.communicate(timeout=3)
    except subprocess.TimeoutExpired: proc.kill(); proc.communicate()


def start(cmd, cwd=ROOT.parent):
    print('+',subprocess.list2cmdline([str(x) for x in cmd]),flush=True)
    return subprocess.Popen([str(x) for x in cmd],cwd=cwd,text=True,encoding='utf-8',errors='replace',
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE)


def run_java_chain(duration=5):
    with tempfile.TemporaryDirectory(dir=ROOT/'protocol_tests') as td:
        d=Path(td); oracle_json=d/'oracle.json'; oracle_ready=d/'oracle.ready'
        recv_json=d/'receiver.json'; recv_ready=d/'receiver.ready'; recv_diag=d/'receiver.jsonl'
        oracle=start([PY,'-I',str(ROOT/'pc/oracle.py'),'--listen','127.0.0.1:0','--duration',str(duration+5),
                      '--output',oracle_json,'--ready-file',oracle_ready])
        receiver=None; java=None
        try:
            o=wait_ready(oracle_ready,oracle)
            receiver=start([PY,'-I',str(ROOT/'pc/run.py'),'receive','--listen','127.0.0.1:0',
                            '--heartbeat-bind','127.0.0.1:0','--cymple-target',f"127.0.0.1:{o['listen'][1]}",
                            '--allow-no-heartbeat','--duration',str(duration+3),'--ready-file',recv_ready,
                            '--diagnostics',recv_diag])
            r=wait_ready(recv_ready,receiver)
            java=start([PY,'-I',str(ROOT/'android/simulate.py'),'simulate','--target',
                         f"127.0.0.1:{r['listen'][1]}",'--fixture',FIX,'--duration-seconds',str(duration),
                         '--summary',d/'android-summary.json'])
            jout,jerr=java.communicate(timeout=duration+15)
            if java.returncode != 0: raise RuntimeError('JAVA_SIM_FAIL '+jerr[-2000:])
            rout,rerr=receiver.communicate(timeout=10)
            if receiver.returncode != 0: raise RuntimeError('RECEIVER_FAIL '+rerr[-2000:])
            oout,oerr=oracle.communicate(timeout=10)
            if oracle.returncode != 0: raise RuntimeError('ORACLE_FAIL '+oerr[-2000:])
            summary=json.loads((d/'android-summary.json').read_text(encoding='utf-8'))
            result=json.loads(oracle_json.read_text(encoding='utf-8'))
            digest=hashlib.sha256(FIX.read_bytes()).hexdigest()
            frames=result.get('frames',[])
            counts={eye:sum(1 for f in frames if f['eye']==eye) for eye in (0,1)}
            if result.get('errors'): raise AssertionError(('oracle errors',result['errors']))
            if min(counts.values()) < 5: raise AssertionError(('frames per eye',counts,summary))
            if any(f['sha256'] != digest for f in frames): raise AssertionError('JPEG hash mismatch')
            return {'status':'PASS','java_summary':summary,'oracle_frames':len(frames),
                    'frames_per_eye':counts,'jpeg_sha256':digest,'source_processes':['android-java','pc-receiver','independent-cymple-oracle']}
        finally:
            kill(java); kill(receiver); kill(oracle)


def assert_fault_result(fault, doc, rows, summary, jpeg):
    """Fail closed: prove liveness, identity, uniqueness and rejection semantics."""
    if doc.get('errors'):
        raise AssertionError((fault, 'oracle errors', doc['errors']))
    n = summary['frames_per_eye']
    if n < 5:
        raise AssertionError((fault, 'insufficient injection', n))
    if fault == 'reorder' and not (summary['max_fragments'] > 1 and summary['reordered_frames'] >= 2):
        raise AssertionError('reorder did not change multi-fragment send order')
    healthy = set(range(1, n+1))
    if fault in ('drop', 'crc', 'old-session'):
        healthy = {fid for fid in healthy if fid % 2}
    expected = set() if fault == 'one-eye' else {(eye, fid) for eye in (0, 1) for fid in healthy}
    sent = [row for row in rows if row['event'] == 'CYMPLE_FRAME_SENT']
    identities = [(r['source']['eye'], r['source']['frame_id']) for r in sent]
    if len(identities) != len(set(identities)) or set(identities) != expected:
        raise AssertionError((fault, 'missing/unexpected/duplicate source output', identities, sorted(expected)))
    frames = doc.get('frames', [])
    digest = hashlib.sha256(jpeg).hexdigest()
    if any(f['sha256'] != digest or f['bytes'] != len(jpeg) for f in frames):
        raise AssertionError((fault, 'JPEG identity mismatch'))
    oracle_ids = [(f['eye'], f['index']) for f in frames]
    export_ids = [(r['source']['eye'], r['index']) for r in sent]
    if len(oracle_ids) != len(set(oracle_ids)) or sorted(oracle_ids) != sorted(export_ids):
        raise AssertionError((fault, 'oracle missing/unexpected/duplicate outputs', oracle_ids, export_ids))
    events = [r['event'] for r in rows]
    required = {'duplicate':'FRAME_DUPLICATE', 'crc':'CRC', 'old-session':'SESSION_REJECTED', 'drop-ack':'ACK_RETRY'}
    if fault in required and required[fault] not in events:
        raise AssertionError((fault, 'missing rejection/retry evidence', required[fault]))
    if fault == 'one-eye':
        completed = [r for r in rows if r['event'] == 'FRAME_COMPLETE']
        if len(completed) != n or any(r['eye'] != 0 for r in completed):
            raise AssertionError('one-eye must ingest healthy left frames and export zero pairs')
    return {'status':'PASS', 'fault':fault, 'valid_frames':len(frames),
            'expected_frames':len(expected), 'jpeg_sha256':digest,
            'rejection_event':required.get(fault), 'source_summary':summary}


def run_pc_fault(fault):
    """Real PC simulator/receiver/oracle path for each available fault profile."""
    with tempfile.TemporaryDirectory(dir=ROOT/'protocol_tests') as td:
        d=Path(td); ready=d/'r.ready'; out=d/'o.json'; oready=d/'o.ready'; diag=d/'d.jsonl'
        fixture=FIX
        if fault == 'reorder':
            # A legal JPEG COM segment makes the actual image span >=3 fragments.
            original=FIX.read_bytes(); comment=b'fragment-order-regression'*100
            fixture=d/'multi-fragment.jpg'
            fixture.write_bytes(original[:2]+b'\xff\xfe'+(len(comment)+2).to_bytes(2,'big')+comment+original[2:])
        oracle=start([PY,'-I',str(ROOT/'pc/oracle.py'),'--listen','127.0.0.1:0','--duration','5',
                      '--output',out,'--ready-file',oready])
        receiver=None; sim=None
        try:
            o=wait_ready(oready,oracle); receiver=start([PY,'-I',str(ROOT/'pc/run.py'),'receive',
                '--listen','127.0.0.1:0','--heartbeat-bind','127.0.0.1:0','--cymple-target',f"127.0.0.1:{o['listen'][1]}",
                '--allow-no-heartbeat','--duration','3','--ready-file',ready,'--diagnostics',diag])
            r=wait_ready(ready,receiver)
            sim=subprocess.run([PY,'-I',str(ROOT/'pc/run.py'),'simulate','--target',f"127.0.0.1:{r['listen'][1]}",
                                '--fixture',fixture,'--duration','1.0','--fps','10','--fault',fault],cwd=ROOT.parent,
                               text=True,encoding='utf-8',capture_output=True,timeout=8)
            if sim.returncode != 0: raise RuntimeError('SIM_FAIL '+fault+' '+sim.stderr[-1000:])
            rr,re=receiver.communicate(timeout=8); oo,oe=oracle.communicate(timeout=8)
            if receiver.returncode != 0: raise RuntimeError('RECEIVER_FAIL '+re[-1000:])
            if oracle.returncode not in (0,1): raise RuntimeError('ORACLE_FAIL '+oe[-1000:])
            doc=json.loads(out.read_text(encoding='utf-8'))
            rows=[json.loads(line) for line in diag.read_text(encoding='utf-8').splitlines()]
            summaries=[json.loads(line) for line in sim.stdout.splitlines() if line.startswith('{')]
            summary=next(row for row in summaries if row.get('event')=='SUMMARY')
            return assert_fault_result(fault,doc,rows,summary,fixture.read_bytes())
        finally:
            kill(sim); kill(receiver); kill(oracle)


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--duration-seconds',type=float,default=5)
    ap.add_argument('--fault-profile',default='all',choices=['all','none','available'])
    ap.add_argument('--output',required=True); a=ap.parse_args()
    if a.duration_seconds <= 0 or a.duration_seconds > 30: raise ValueError('DURATION_RANGE')
    results=[]
    subprocess.run([PY,'-I',str(ROOT/'protocol_tests/test_integration_gate.py')],cwd=ROOT.parent,check=True,timeout=30)
    results.append({'name':'fault_gate_regressions','status':'PASS','qualification':'executed test_integration_gate.py; false-pass regression checks'})
    results.append({'name':'java_to_python_to_cymple','result':run_java_chain(a.duration_seconds)})
    faults=['drop','duplicate','reorder','crc','old-session','one-eye','drop-ack']
    if a.fault_profile in ('all','available'):
        for fault in faults:
            results.append({'name':'pc_fault_'+fault,'result':run_pc_fault(fault)})
    # This entry does not execute conflict/timeout models or receiver unit tests.
    results.append({'name':'independent_fault_models','status':'NOT_RUN','profiles':['conflict','timeout'],
                    'qualification':'external coverage only: pc/tests/test_bridge.py; not executed by this integration entry'})
    document={'schema':'cymple-bridge-integration-v1','hardware':'NOT_RUN','results':results,
              'fixture_sha256':hashlib.sha256(FIX.read_bytes()).hexdigest()}
    Path(a.output).parent.mkdir(parents=True,exist_ok=True); Path(a.output).write_text(json.dumps(document,indent=2),encoding='utf-8')
    print('INTEGRATION PASS',json.dumps({'results':len(results),'java_chain':next(r['result']['frames_per_eye'] for r in results if r['name']=='java_to_python_to_cymple')},separators=(',',':')),flush=True)
    return 0

if __name__=='__main__':
    try: raise SystemExit(main())
    except Exception as ex:
        print('INTEGRATION FAIL',repr(ex),file=sys.stderr,flush=True); raise SystemExit(1)
