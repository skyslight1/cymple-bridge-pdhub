# SPDX-License-Identifier: GPL-3.0-or-later
"""Test-only UDP V2 collector; reports JPEG hash, not model inference.

Independent integration tests should audit emitted datagrams with their own
expected parser. This oracle is intentionally not used by the PC core tests.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse
import hashlib
import json
import select
import socket
import struct
import time
from cymple_bridge.cymple import bind_udp
from cymple_bridge.cli import address


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--listen',default='127.0.0.1:0')
    p.add_argument('--duration',type=float,default=15)
    p.add_argument('--output',required=True)
    p.add_argument('--ready-file',required=True)
    p.add_argument('--heartbeat-target')
    a=p.parse_args()
    partial={}; frames=[]; errors=[]; last_hb=0
    with bind_udp(address(a.listen)) as sock:
        Path(a.ready_file).parent.mkdir(parents=True,exist_ok=True)
        Path(a.ready_file).write_text(json.dumps({'listen':sock.getsockname()}),encoding='utf-8')
        end=time.monotonic()+a.duration
        while time.monotonic()<end:
            now=time.monotonic()
            if a.heartbeat_target and now>=last_hb+.2:
                sock.sendto(b'\x00'*4,address(a.heartbeat_target)); last_hb=now
            for key in list(partial):
                if now-partial[key]['first']>=2:
                    del partial[key]
            readable,_,_=select.select([sock],[],[],.05)
            if not readable: continue
            wire,peer=sock.recvfrom(65536)
            if not 12<=len(wire)<=1200:
                errors.append('LENGTH'); continue
            kind,tlv,offset,total,size,eye,index=struct.unpack_from('<HHHHHBB',wire)
            if kind!=5 or tlv!=len(wire)-4 or size!=len(wire)-12 or eye not in (0,1) or not size or not 1<=total<=65535 or offset+size>total:
                errors.append('FIELDS'); continue
            key=(peer,eye,index)
            if key not in partial:
                if len(partial)>=4:
                    errors.append('CAPACITY'); continue
                partial[key]={'first':now,'total':total,'data':bytearray(total),'seen':bytearray(total)}
            state=partial[key]
            if state['total']!=total:
                errors.append('CONFLICT'); del partial[key]; continue
            conflict=any(state['seen'][offset+i] and state['data'][offset+i]!=b for i,b in enumerate(wire[12:]))
            if conflict:
                errors.append('CONFLICT'); del partial[key]; continue
            state['data'][offset:offset+size]=wire[12:]
            state['seen'][offset:offset+size]=b'\x01'*size
            if all(state['seen']):
                jpeg=bytes(state['data']); del partial[key]
                if jpeg[:2]!=b'\xff\xd8' or jpeg[-2:]!=b'\xff\xd9': errors.append('JPEG'); continue
                frames.append(dict(eye=eye,index=index,bytes=len(jpeg),sha256=hashlib.sha256(jpeg).hexdigest()))
    Path(a.output).parent.mkdir(parents=True,exist_ok=True)
    Path(a.output).write_text(json.dumps(dict(frames=frames,errors=errors,model_inference=False),indent=2),encoding='utf-8')
    print(json.dumps(dict(frames=len(frames),errors=len(errors))))
    return 1 if errors else 0

if __name__=='__main__': raise SystemExit(main())
