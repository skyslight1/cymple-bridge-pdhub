# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import json
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cymple_bridge.codec import *
from cymple_bridge.receiver import Receiver, Frame, Budgets
from cymple_bridge.cymple import Heartbeat, Exporter, bind_udp
from cymple_bridge.cli import handshake

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT.parent/'protocol_tests/vectors'
JPEG=(FIX/'tiny.jpg').read_bytes()
PEER=('127.0.0.1',32123)


def open_session(r, now=0, sid=10, peer=PEER, client=20):
    replies,_=r.ingest(control(1,sid,client),peer,now)
    accept=next(p for _,p in replies if decode_net(p)['type']==2)
    server=struct.unpack('<QQ',accept[96:])[1]
    replies,_=r.ingest(control(5,sid,client,server),peer,now+.01)
    return server,replies


def packets(eye=0, frame=1, boot=30, jpeg=JPEG, first=10000, complete=20000, capture=500, sid=10):
    return list(fragments(jpeg,eye,boot,frame,sid,capture,first,complete))


def feed(r, ps, now=.1):
    pairs=[]
    for p in ps:
        _,result=r.ingest(p,PEER,now); pairs.extend(result)
    return pairs


class CodecTests(unittest.TestCase):
    def test_all_owned_golden_vectors(self):
        fixture=json.loads((FIX/'golden-v1.json').read_text(encoding='utf-8'))
        seen=0
        for v in fixture['packets']:
            if v['codec'] not in ('net','cymple'): continue
            seen+=1
            with self.subTest(v['id']):
                decode=decode_net if v['codec']=='net' else decode_cymple
                encode=encode_net if v['codec']=='net' else encode_cymple
                if v['expected_error']:
                    with self.assertRaisesRegex(Reject,'^'+v['expected_error']+'$'): decode(bytes.fromhex(v['wire_hex']))
                else:
                    fields=decode(bytes.fromhex(v['wire_hex']))
                    self.assertEqual(encode(fields).hex(),v['wire_hex'])
        self.assertGreater(seen,20)

    def test_crc_standard(self):
        self.assertEqual(crc(b'123456789'),0xcbf43926)
        self.assertEqual(crc(b''),0)


class SessionTests(unittest.TestCase):
    def test_handshake_ack_loss_retry_preserves_partial(self):
        r=Receiver(nonce=lambda:7)
        server,_=open_session(r)
        big=b'\xff\xd8'+bytes(2200)+b'\xff\xd9'
        feed(r,packets(jpeg=big)[:1])
        result,_=r.ingest(control(5,10,20,server),PEER,.2)
        self.assertTrue(any(decode_net(p)['type']==6 for _,p in result))
        self.assertEqual(len(r.parts[0]),1)
        r.ingest(control(1,11,21),PEER,.3)
        self.assertEqual(r.active['session'],10)
        self.assertEqual(len(r.parts[0]),1)

    def test_pending_bound_expiry_and_stable_challenge(self):
        r=Receiver(nonce=lambda:7)
        a,_=r.ingest(control(1,1,20),PEER,0)
        b,_=r.ingest(control(1,1,20),PEER,.5)
        self.assertEqual(a,b)
        for sid in range(2,7):r.ingest(control(1,sid,20),PEER,.5)
        self.assertEqual(len(r.pending),4)
        r.tick(2)
        self.assertNotIn((PEER,1,20),r.pending)
        self.assertEqual(r.counts['PENDING_FULL'],2)

    def test_source_nonce_session_and_early_data(self):
        r=Receiver()
        feed(r,packets())
        self.assertEqual(r.counts['SESSION_REJECTED'],1)
        r.ingest(control(1,10,20),('192.0.2.1',2),0)
        self.assertEqual(r.counts['SOURCE_REJECTED'],1)
        server,_=open_session(r)
        r.ingest(control(7,10,20,server+1),PEER,.1)
        self.assertIsNotNone(r.active)
        r.ingest(control(4,10,20,server),('127.0.0.1',32124),.2)
        self.assertEqual(r.counts['SESSION_REJECTED'],2)
        feed(r,packets(sid=11),.2)
        r.tick(3.01)
        self.assertIsNone(r.active)
        self.assertEqual(r.snapshot()['buffered_bytes'],0)

    def test_bye_and_timeout_new_session(self):
        r=Receiver(); server,_=open_session(r)
        r.ingest(control(7,10,20,server),PEER,.1)
        self.assertIsNone(r.active)
        open_session(r,.2,11)
        feed(r,packets(sid=10),.4)
        self.assertEqual(r.active['session'],11)
        self.assertFalse(r.waiting[0])


class ReassemblyTests(unittest.TestCase):
    def setUp(self):
        self.r=Receiver(); open_session(self.r)
        self.big=b'\xff\xd8'+bytes(5000)+b'\xff\xd9'

    def test_reverse_fragments_and_crc_and_jpeg(self):
        ps=packets(jpeg=self.big)
        feed(self.r,list(reversed(ps)))
        self.assertEqual(self.r.waiting[0][0].jpeg,self.big)
        other=bytearray(packets(eye=1)[0]); other[-1]^=1
        feed(self.r,[bytes(other)])
        self.assertEqual(self.r.counts['CRC'],1)
        feed(self.r,packets(eye=1,jpeg=b'\xff\xd8xxx\xff\xd9'))
        self.assertEqual(self.r.counts['PAIR_COMPLETE'],1)

    def test_duplicate_does_not_refresh_idle(self):
        p=packets(jpeg=self.big)[0]
        feed(self.r,[p],.1);feed(self.r,[p],.599)
        self.r.tick(.6)
        self.assertFalse(self.r.parts[0])
        self.assertEqual(self.r.counts['NET_IDLE_TIMEOUT'],1)
        feed(self.r,[p],.61)
        self.assertFalse(self.r.parts[0])

    def test_new_progress_and_absolute_lifetime(self):
        big=b'\xff\xd8'+bytes(65531)+b'\xff\xd9'
        ps=packets(jpeg=big)
        for i in range(6):feed(self.r,[ps[i]],.1+i*.39)
        self.r.tick(2.1)
        self.assertEqual(self.r.counts['NET_LIFETIME_TIMEOUT'],1)
        self.assertFalse(self.r.parts[0])

    def test_max_frame_coverage_bounds(self):
        jpeg=b'\xff\xd8'+bytes(65531)+b'\xff\xd9'
        ps=packets(jpeg=jpeg)
        feed(self.r,ps[:30])
        self.assertLessEqual(self.r.snapshot()['buffered_bytes'],65535)
        feed(self.r,ps[31:])
        self.assertFalse(self.r.waiting[0])
        feed(self.r,[ps[30]],.2)
        self.assertEqual(self.r.waiting[0][0].jpeg,jpeg)

    def test_conflict_poison_and_metadata_conflict(self):
        ps=packets(jpeg=self.big);feed(self.r,ps[:1])
        f=decode_net(ps[0]); payload=bytearray.fromhex(f['payload_hex']);payload[3]^=1
        f['payload_hex']=payload.hex();feed(self.r,[encode_net(f)])
        self.assertEqual(self.r.counts['FRAGMENT_CONFLICT'],1)
        feed(self.r,ps[1:]);self.assertFalse(self.r.waiting[0])
        ps=packets(frame=2,jpeg=self.big);feed(self.r,ps[:1])
        f=decode_net(ps[1]);f['capture_us']+=1;feed(self.r,[encode_net(f)])
        self.assertEqual(self.r.counts['FRAME_METADATA_CONFLICT'],1)

    def test_boot_retirement_and_unknown_nonfirst(self):
        feed(self.r,packets(jpeg=self.big)[:1])
        feed(self.r,packets(boot=31,jpeg=self.big)[1:2])
        self.assertEqual(self.r.boots[0],30)
        feed(self.r,packets(boot=31))
        self.assertEqual(self.r.boots[0],31)
        feed(self.r,packets(boot=30,frame=2))
        self.assertEqual(self.r.boots[0],31)
        self.assertEqual(len(self.r.waiting[0]),1)
        self.assertIn(30,self.r.retired[0])

    def test_wrap_requires_new_boot_and_packet_seq_wrap_allowed(self):
        feed(self.r,packets(frame=0xffffffff))
        feed(self.r,packets(frame=1,first=30000,complete=40000,capture=1000))
        self.assertEqual(self.r.counts['FRAME_OLD_OR_WRAP'],1)
        feed(self.r,packets(frame=1,boot=31))
        self.assertEqual(self.r.boots[0],31)
        ps=packets(eye=1,jpeg=self.big)
        for i,p in enumerate(ps):
            f=decode_net(p);f['packet_seq']=(0xffffffff+i)&0xffffffff;feed(self.r,[encode_net(f)])
        self.assertEqual(self.r.counts['PAIR_COMPLETE'],1)

    def test_timestamp_rollback_same_eye_only(self):
        feed(self.r,packets())
        feed(self.r,packets(frame=2,capture=499))
        self.assertEqual(self.r.counts['FRAME_TIME_ROLLBACK'],1)
        feed(self.r,packets(eye=1,capture=999999999))
        self.assertEqual(self.r.counts['PAIR_COMPLETE'],1)

    def test_full_crc_bad_jpeg_and_overlap_rejected(self):
        ps=packets(jpeg=self.big)
        for p in ps:
            f=decode_net(p); f['jpeg_crc32']^=1; feed(self.r,[encode_net(f)])
        self.assertEqual(self.r.counts['JPEG_CRC'],1)
        malformed=b'not-a-jpeg'
        p=packet(3,10,malformed,eye=0,timestamp_kind=1,boot_id=30,frame_id=2,jpeg_total=len(malformed),jpeg_crc32=crc(malformed),capture_us=600,relay_first_us=30000,relay_complete_us=40000,sync_uncertainty_us=0xffffffff)
        feed(self.r,[p]); self.assertEqual(self.r.counts['JPEG_BOUNDARY'],1)
        f=decode_net(ps[0]); f['offset']=1
        feed(self.r,[encode_net(f)])
        self.assertEqual(self.r.counts['OFFSET_ALIGNMENT'],1)
        self.assertFalse(self.r.waiting[0])

    def test_bad_crc_and_wrong_session_do_not_refresh_progress(self):
        ps=packets(jpeg=self.big); feed(self.r,ps[:1],.1)
        broken=bytearray(ps[1]);broken[-1]^=1
        feed(self.r,[bytes(broken)],.59)
        f=decode_net(ps[1]);f['bridge_session']=11
        feed(self.r,[encode_net(f)],.599)
        self.r.tick(.6)
        self.assertEqual(self.r.counts['NET_IDLE_TIMEOUT'],1)

    def test_dedup_inclusive_64_frame_window(self):
        for fid in range(1, 66):
            feed(self.r, packets(frame=fid, first=fid*1000, complete=fid*1000, capture=fid*1000), .1)
            feed(self.r, packets(eye=1, frame=fid, first=fid*1000, complete=fid*1000, capture=fid*1000), .1)
        before=self.r.counts['PAIR_COMPLETE']
        feed(self.r, packets(frame=1, first=1000, complete=1000, capture=1000), .2)
        feed(self.r, packets(eye=1, frame=1, first=1000, complete=1000, capture=1000), .2)
        self.assertEqual(self.r.counts['PAIR_COMPLETE'], before)
        self.assertEqual(self.r.counts['FRAME_DUPLICATE'], 2)

    def test_two_partials_evict_oldest_and_dedup_bounded(self):
        for fid in range(1,80):
            feed(self.r,packets(frame=fid,jpeg=self.big)[:1])
        self.assertEqual(len(self.r.parts[0]),2)
        self.assertEqual(len(self.r.done[0]),64)
        self.assertLessEqual(self.r.snapshot()['buffered_bytes'],2*65535)


class PairTests(unittest.TestCase):
    def frame(self,eye,fid,first,done):
        return Frame(eye,1,fid,JPEG,eye*999999999,first,first+900000,10,done)

    def test_long_partner_8_second_wait_and_unknown(self):
        r=Receiver()
        left=self.frame(0,1,1000,0)
        self.assertIsNone(r.pair(left,0))
        r.tick(.501)
        result=r.pair(self.frame(1,1,1000,.501),.501)
        self.assertEqual(result[0],left)
        self.assertEqual(result[0].uncertainty,'UNKNOWN')
        r.pair(self.frame(0,2,2000,1),1)
        r.tick(9)
        self.assertFalse(r.waiting[0])
        self.assertEqual(r.counts['PAIR_WAIT_TIMEOUT'],1)

    def test_full_rejects_new_preserves_old_and_nearest(self):
        r=Receiver()
        for i in (1,2,3):r.pair(self.frame(0,i,i*1000,0),0)
        self.assertEqual([f.frame_id for f in r.waiting[0]],[1,2])
        self.assertEqual(r.counts['PAIR_QUEUE_FULL'],1)
        pair=r.pair(self.frame(1,1,1900,1),1)
        self.assertEqual(pair[0].frame_id,2)

    def test_strict_and_budget_mismatch(self):
        r=Receiver(budgets=Budgets(strict_sync=True))
        r.pair(self.frame(0,1,0,0),0)
        self.assertEqual(r.counts['STRICT_SYNC_UNMAPPED'],1)
        with self.assertRaisesRegex(ValueError,'PAIR_WAIT'):Budgets(pair_wait_ms=50)
        with self.assertRaisesRegex(ValueError,'SPI_LIFETIME'):Budgets(healthy_slot_budget_ms=80)


class HeartbeatExportTests(unittest.TestCase):
    def test_heartbeat_sources_lengths_expiry_discovery(self):
        events=[];h=Heartbeat(local=['192.0.2.10'],emit=lambda event,**f:events.append(event))
        for wire in (b'\0'*4,struct.pack('<HH',0,4),struct.pack('<HH',4,0),struct.pack('<HH',4,4)):
            self.assertTrue(h.accept(wire,'192.0.2.10',0))
        self.assertFalse(h.accept(b'\0'*4,'192.0.2.11',1))
        self.assertFalse(h.accept(b'\0'*5,'127.0.0.1',1))
        self.assertFalse(h.open(5))
        h.local=frozenset();self.assertFalse(h.accept(b'\0'*4,'192.0.2.10',6))
        self.assertIn('LOCAL_ADDRESS_DISCOVERY_INCOMPLETE',events)

    def test_real_udp_v2_independent_parser_indices_wrap_gate(self):
        h=Heartbeat()
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as collector,socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as out:
            collector.bind(('127.0.0.1',0));collector.settimeout(1)
            exporter=Exporter(out,collector.getsockname(),h)
            pair=tuple(Frame(e,1,1,JPEG,0,0,0,1,0) for e in (0,1))
            self.assertFalse(exporter.send_pair(pair,0))
            h.accept(b'\0'*4,'127.0.0.1',0)
            exporter.index=[255,42]
            for expected in ((255,42),(0,43)):
                self.assertTrue(exporter.send_pair(pair,.1))
                for eye in (0,1):
                    wire,_=collector.recvfrom(1201)
                    self.assertEqual(struct.unpack_from('<HHHHHBB',wire),(5,8+len(JPEG),0,len(JPEG),len(JPEG),eye,expected[eye]))
                    self.assertEqual(wire[12:],JPEG)

    def test_port_occupied_fails_without_reuse(self):
        with bind_udp(('127.0.0.1',0)) as first:
            with self.assertRaisesRegex(OSError,'UDP_BIND_FAILED'):bind_udp(first.getsockname())


class ProcessTests(unittest.TestCase):
    def test_windows_client_close_timeout_and_new_session(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            folder=Path(directory); ready=folder/'ready.json'; diag=folder/'diag.jsonl'
            proc=subprocess.Popen([sys.executable,'-I',str(ROOT/'run.py'),'receive','--listen','127.0.0.1:0','--heartbeat-bind','127.0.0.1:0','--duration','5','--ready-file',str(ready),'--diagnostics',str(diag),'--allow-no-heartbeat'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                deadline=time.monotonic()+3
                while not ready.exists() and time.monotonic()<deadline: time.sleep(.02)
                self.assertTrue(ready.exists())
                port=json.loads(ready.read_text())['listen'][1]
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as client:
                    client.bind(('127.0.0.1',0))
                    handshake(client,('127.0.0.1',port),10,20)
                time.sleep(3.4)
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as second:
                    second.bind(('127.0.0.1',0))
                    handshake(second,('127.0.0.1',port),11,21)
                    for eye in (0,1):
                        for packet in packets(eye=eye,sid=11): second.sendto(packet,('127.0.0.1',port))
                stdout,stderr=proc.communicate(timeout=3)
                self.assertEqual(proc.returncode,0,stderr)
                rows=[json.loads(line) for line in diag.read_text().splitlines()]
                self.assertTrue(any(row['event']=='SESSION_TIMEOUT' for row in rows))
                self.assertTrue(any(row['event']=='SESSION_ESTABLISHED' and row.get('session')==11 for row in rows))
                sent=[row for row in rows if row['event']=='CYMPLE_FRAME_SENT']
                self.assertEqual({row['source']['eye'] for row in sent},{0,1})
                self.assertTrue(all('relay_first_us' in row['source'] and 'bridge_session' in row['source'] for row in sent))
            finally:
                if proc.poll() is None: proc.kill(); proc.communicate()

    def test_receive_simulate_real_processes_and_independent_oracle(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            folder=Path(directory);ready=folder/'ready.json';diag=folder/'diag.jsonl'
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as collector:
                collector.bind(('127.0.0.1',0));collector.settimeout(3)
                target='127.0.0.1:'+str(collector.getsockname()[1])
                cmd=[sys.executable,'-I',str(ROOT/'run.py'),'receive','--listen','127.0.0.1:0','--heartbeat-bind','127.0.0.1:0','--cymple-target',target,'--allow-no-heartbeat','--duration','2','--ready-file',str(ready),'--diagnostics',str(diag)]
                proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                try:
                    deadline=time.monotonic()+3
                    while not ready.exists() and time.monotonic()<deadline and proc.poll() is None:time.sleep(.02)
                    self.assertTrue(ready.exists())
                    port=json.loads(ready.read_text())['listen'][1]
                    run=subprocess.run([sys.executable,'-I',str(ROOT/'run.py'),'simulate','--target',f'127.0.0.1:{port}','--fixture',str(FIX/'tiny.jpg'),'--duration','.6','--fps','10','--fault','drop-ack'],capture_output=True,text=True,timeout=5)
                    self.assertEqual(run.returncode,0,run.stderr)
                    seen=[[],[]]
                    for _ in range(10):
                        wire,_=collector.recvfrom(1201)
                        kind,length,offset,total,size,eye,index=struct.unpack_from('<HHHHHBB',wire)
                        self.assertEqual((kind,length,offset,total,size),(5,len(wire)-4,0,len(JPEG),len(JPEG)))
                        self.assertEqual(hashlib.sha256(wire[12:]).digest(),hashlib.sha256(JPEG).digest())
                        seen[eye].append(index)
                    self.assertEqual(seen,[list(range(5)),list(range(5))])
                    stdout,stderr=proc.communicate(timeout=5)
                    self.assertEqual(proc.returncode,0,stderr)
                    self.assertIn('UNKNOWN',stdout)
                    rows=[json.loads(l) for l in diag.read_text().splitlines()]
                    self.assertTrue(any(r['event']=='ACK_RETRY' for r in rows))
                finally:
                    if proc.poll() is None:proc.kill();proc.communicate()

    def test_replay_and_oracle_real_processes(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            folder=Path(directory); ready=folder/'receiver.json'; oracle_ready=folder/'oracle.json'; output=folder/'oracle-output.json'
            oracle=subprocess.Popen([sys.executable,'-I',str(ROOT/'oracle.py'),'--duration','2.5','--ready-file',str(oracle_ready),'--output',str(output)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            receiver=None
            try:
                deadline=time.monotonic()+3
                while not oracle_ready.exists() and time.monotonic()<deadline and oracle.poll() is None:time.sleep(.02)
                self.assertTrue(oracle_ready.exists())
                port=json.loads(oracle_ready.read_text())['listen'][1]
                receiver=subprocess.Popen([sys.executable,'-I',str(ROOT/'run.py'),'receive','--listen','127.0.0.1:0','--heartbeat-bind','127.0.0.1:0','--duration','2','--ready-file',str(ready),'--cymple-target',f'127.0.0.1:{port}','--allow-no-heartbeat'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                deadline=time.monotonic()+3
                while not ready.exists() and time.monotonic()<deadline and receiver.poll() is None:time.sleep(.02)
                self.assertTrue(ready.exists())
                rport=json.loads(ready.read_text())['listen'][1]
                record=folder/'replay.jsonl'
                record.write_text('\n'.join(json.dumps({'wire_hex':p.hex(),'delay_ms':0}) for eye in (0,1) for p in packets(eye=eye)),encoding='utf-8')
                result=subprocess.run([sys.executable,'-I',str(ROOT/'run.py'),'replay','--input',str(record),'--target',f'127.0.0.1:{rport}'],capture_output=True,text=True,timeout=5)
                self.assertEqual(result.returncode,0,result.stderr)
                _,err=receiver.communicate(timeout=5);self.assertEqual(receiver.returncode,0,err)
                _,err=oracle.communicate(timeout=5);self.assertEqual(oracle.returncode,0,err)
                document=json.loads(output.read_text())
                self.assertEqual(document['errors'],[])
                self.assertEqual([f['eye'] for f in document['frames']],[0,1])
                self.assertTrue(all(f['sha256']==hashlib.sha256(JPEG).hexdigest() for f in document['frames']))
            finally:
                for proc in (receiver,oracle):
                    if proc and proc.poll() is None:proc.kill();proc.communicate()

    def test_vector_cli_and_dryrun(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            out=Path(directory)/'vectors.json'
            cmd=[sys.executable,'-I',str(ROOT/'run.py'),'vector-codec','--vectors',str(FIX/'golden-v1.json'),'--out',str(out)]
            p=subprocess.run(cmd,capture_output=True,text=True,timeout=10)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertGreater(len(json.loads(out.read_text())['results']),20)
        p=subprocess.run([sys.executable,'-I',str(ROOT/'run.py'),'probe-cymple','--fixture',str(FIX/'tiny.jpg')],capture_output=True,text=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('"dryrun": true',p.stdout)

if __name__=='__main__':unittest.main()
