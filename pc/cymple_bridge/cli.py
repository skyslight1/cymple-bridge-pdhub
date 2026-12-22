# SPDX-License-Identifier: GPL-3.0-or-later
"""CLI, real UDP loop and explicit simulation/replay utilities."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import random
import secrets
import select
import socket
import struct
import sys
import time
from .codec import Reject, control, decode_net, encode_net, fragments, decode_cymple, encode_cymple, jpeg_check
from .receiver import Receiver, Budgets
from .cymple import Heartbeat, Exporter, bind_udp, ipv4


def configure_udp(sock):
    """Suppress Windows' asynchronous UDP ICMP reset; keep POSIX unchanged."""
    if hasattr(socket, 'SIO_UDP_CONNRESET'):
        try:
            sock.ioctl(socket.SIO_UDP_CONNRESET, struct.pack('I', 0))
        except (OSError, AttributeError):
            # Some Python/Windows combinations expose the constant but reject
            # ioctl on a particular socket family. recv/send still handle reset.
            pass
    return sock


def udp_send(sock, packet, peer, diag=None):
    try:
        sock.sendto(packet, peer)
        return True
    except ConnectionResetError:
        if diag:
            diag('UDP_PEER_UNREACHABLE', source=peer[0], port=peer[1], operation='send')
        return False


def address(text):
    host, port = text.rsplit(':', 1)
    port = int(port)
    if not 0 <= port <= 65535:
        raise ValueError('PORT_RANGE')
    return socket.gethostbyname(host), port


class Diagnostics:
    def __init__(self, path=None):
        self.file = None
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.file = open(path, 'w', encoding='utf-8')

    def __call__(self, event, **fields):
        row = dict(event=event, pc_monotonic_us=time.monotonic_ns()//1000, **fields)
        line = json.dumps(row, ensure_ascii=True)
        if self.file:
            self.file.write(line+'\n')
            self.file.flush()
        if event in ('READY','SUMMARY','ERROR','LOCAL_ADDRESS_DISCOVERY_INCOMPLETE','PROBE','ORACLE_FRAME'):
            print(line, flush=True)

    def close(self):
        if self.file:
            self.file.close()


def receive(args):
    diag = Diagnostics(args.diagnostics)
    budgets = Budgets(**{k:getattr(args,k) for k in asdict(Budgets())})
    receiver = Receiver(args.allow_source or ['127.0.0.1'], budgets, diag)
    hb = Heartbeat(args.heartbeat_local_address, args.heartbeat_allow_source, emit=diag)
    sockets = []
    try:
        net = configure_udp(bind_udp(address(args.listen))); sockets.append(net)
        heartbeat = configure_udp(bind_udp(address(args.heartbeat_bind))); sockets.append(heartbeat)
        out = configure_udp(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)); sockets.append(out)
        exporter = Exporter(out, address(args.cymple_target), hb, args.allow_no_heartbeat, diag)
        diag('READY', listen=net.getsockname(), heartbeat_bind=heartbeat.getsockname(), cymple_target=exporter.target, allowed_sources=sorted(receiver.allowed), budgets=asdict(budgets), sync='ARRIVAL_ONLY', uncertainty='UNKNOWN')
        if args.ready_file:
            Path(args.ready_file).parent.mkdir(parents=True, exist_ok=True)
            Path(args.ready_file).write_text(json.dumps(dict(listen=net.getsockname(), heartbeat_bind=heartbeat.getsockname(), pid=__import__('os').getpid())), encoding='utf-8')
        start = time.monotonic()
        while not args.duration or time.monotonic()-start < args.duration:
            now = time.monotonic()
            hb.refresh(now)
            for peer, packet in receiver.tick(now):
                udp_send(net, packet, peer, diag)
            readable, _, _ = select.select([net, heartbeat], [], [], .05)
            for sock in readable:
                try:
                    data, peer = sock.recvfrom(65536)
                except ConnectionResetError:
                    diag('UDP_PEER_UNREACHABLE', operation='receive', socket='heartbeat' if sock is heartbeat else 'network')
                    continue
                now = time.monotonic()
                if sock is heartbeat:
                    hb.accept(data, peer[0], now)
                else:
                    replies, pairs = receiver.ingest(data, peer, now)
                    for target, packet in replies:
                        udp_send(net, packet, target, diag)
                    for pair in pairs:
                        exporter.send_pair(pair, now)
        diag('SUMMARY', **receiver.snapshot(), **hb.status(time.monotonic()))
    finally:
        for sock in sockets:
            sock.close()
        diag.close()


def handshake(sock, target, session, client, drop_first_ack=False):
    server = None
    ignored = False
    for _ in range(8):
        sock.sendto(control(1 if server is None else 5, session, client, server or 0), target)
        deadline = time.monotonic()+.25
        while time.monotonic() < deadline:
            sock.settimeout(max(.001, deadline-time.monotonic()))
            try:
                data, peer = sock.recvfrom(1201)
            except socket.timeout:
                break
            if peer != target:
                continue
            try:
                f = decode_net(data)
            except Reject:
                continue
            a, b = struct.unpack('<QQ', data[96:]) if f['type'] != 3 else (0, 0)
            if f['bridge_session'] != session or a != client:
                continue
            if f['type'] == 2 and b:
                server = b
                sock.sendto(control(5, session, client, server), target)
            elif f['type'] == 6 and b == server:
                if drop_first_ack and not ignored:
                    ignored = True
                    continue
                return server
    raise RuntimeError('HANDSHAKE_TIMEOUT')


def simulate(args):
    jpeg = Path(args.fixture).read_bytes(); jpeg_check(jpeg)
    target = address(args.target)
    rng = random.Random(args.seed)
    session, client = secrets.randbits(64) or 1, secrets.randbits(64) or 1
    boots = [rng.getrandbits(64) or 1, rng.getrandbits(64) or 1]
    diag = Diagnostics(args.diagnostics)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1' if target[0].startswith('127.') else '0.0.0.0', 0))
        server = handshake(sock, target, session, client, args.fault == 'drop-ack')
        end = time.monotonic()+args.duration
        frame, sent, last_keep = 1, 0, 0
        reordered_frames = 0
        max_fragments = 0
        while time.monotonic() < end:
            now = time.monotonic()
            if now >= last_keep+1:
                sock.sendto(control(4, session, client, server), target); last_keep = now
            first = time.monotonic_ns()//1000
            for eye in (0, 1):
                if args.fault == 'one-eye' and eye == 1:
                    continue
                packets = list(fragments(jpeg, eye, boots[eye], frame, session, capture_us=frame*100000+(eye*900000000), relay_first_us=first, relay_complete_us=first+1000, seq=sent))
                max_fragments = max(max_fragments, len(packets))
                # Establish boot identity in frame 1, then reverse real fragments.
                # A nonzero-offset first packet for an unknown boot is rejected.
                if args.fault == 'reorder' and frame > 1 and len(packets) > 1:
                    packets.reverse()
                    reordered_frames += 1
                if args.fault == 'drop' and frame % 2 == 0:
                    packets = packets[1:]
                if args.fault == 'crc' and frame % 2 == 0 and packets:
                    p = bytearray(packets[0]); p[-1] ^= 1; packets[0] = bytes(p)
                if args.fault == 'old-session' and frame % 2 == 0:
                    packets = list(fragments(jpeg, eye, boots[eye], frame, session ^ 1 or 2, relay_first_us=first, relay_complete_us=first+1000))
                for packet in packets:
                    sock.sendto(packet, target); sent += 1
                    if args.fault == 'duplicate':
                        sock.sendto(packet, target)
            frame += 1
            time.sleep(1/args.fps)
        sock.sendto(control(7, session, client, server), target)
    diag('SUMMARY', simulation=True, frames_per_eye=frame-1, datagrams=sent, fault=args.fault, hardware=False,
         reordered_frames=reordered_frames, max_fragments=max_fragments)
    diag.close()


def replay(args):
    """Bounded JSONL records {delay_ms, wire_hex}; sends only to explicit target.

    Raw mode preserves original sessions and requires a captured handshake. Default
    re-session mode performs a real new handshake and rewrites DATA session/CRC.
    """
    target = address(args.target)
    session, client = secrets.randbits(64) or 1, secrets.randbits(64) or 1
    count = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1' if target[0].startswith('127.') else '0.0.0.0', 0))
        server = None if args.raw else handshake(sock, target, session, client)
        last_keep = time.monotonic()
        with open(args.input, encoding='utf-8') as source:
            while True:
                line = source.readline(16385)
                if not line:
                    break
                if len(line) > 16384:
                    raise ValueError('REPLAY_LINE_TOO_LONG')
                row = json.loads(line)
                delay = float(row.get('delay_ms', 0))
                if not 0 <= delay <= 30000:
                    raise ValueError('REPLAY_DELAY_RANGE')
                deadline = time.monotonic()+delay/1000
                while time.monotonic() < deadline:
                    if not args.raw and time.monotonic() >= last_keep+1:
                        sock.sendto(control(4, session, client, server), target); last_keep=time.monotonic()
                    time.sleep(min(.05, max(0, deadline-time.monotonic())))
                packet = bytes.fromhex(row['wire_hex'])
                if not args.raw:
                    f = decode_net(packet)
                    if f['type'] != 3:
                        continue
                    f['bridge_session'] = session
                    packet = encode_net(f)
                if len(packet) > 1200:
                    raise ValueError('REPLAY_PACKET_TOO_LARGE')
                sock.sendto(packet, target); count += 1
        if not args.raw:
            sock.sendto(control(7, session, client, server), target)
    print(json.dumps(dict(replayed=count, raw=args.raw)))


def vector_codec(args):
    document = json.loads(Path(args.vectors).read_text(encoding='utf-8'))
    results = []
    for vector in document['packets']:
        kind = vector['codec']
        if kind not in ('net', 'cymple'):
            continue
        try:
            fields = (decode_net if kind == 'net' else decode_cymple)(bytes.fromhex(vector['wire_hex']))
            encoded = (encode_net if kind == 'net' else encode_cymple)(fields).hex()
            row = dict(id=vector['id'], error=None, encoded_hex=encoded, fields=fields)
        except Reject as ex:
            row = dict(id=vector['id'], error=str(ex), encoded_hex=None, fields=None)
        results.append(row)
    output = dict(schema='cymple-bridge-vector-result-v1', implementation='pc-python', results=results, unsupported=[])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(output, indent=2), encoding='utf-8')
    print(json.dumps(dict(vectors=len(results), out=args.out)))


def probe(args):
    diag = Diagnostics(args.diagnostics)
    hb = Heartbeat(args.heartbeat_local_address, args.heartbeat_allow_source, emit=diag)
    fixture = Path(args.fixture).read_bytes() if args.fixture else None
    if fixture is not None:
        jpeg_check(fixture)
    if args.send and fixture is None:
        raise ValueError('--send requires --fixture')
    diag('PROBE', dryrun=not args.send, heartbeat_bind=args.heartbeat_bind, target=args.cymple_target, fixture_sha256=hashlib.sha256(fixture).hexdigest() if fixture else None, app_compatibility='NOT_VERIFIED')
    sock = None
    try:
        hb.refresh(time.monotonic())
        if args.observe_heartbeat_seconds or args.send:
            sock = bind_udp(address(args.heartbeat_bind))
            end = time.monotonic()+(args.observe_heartbeat_seconds or 1)
            while time.monotonic() < end:
                readable, _, _ = select.select([sock], [], [], min(.1, max(0,end-time.monotonic())))
                if readable:
                    data, peer = sock.recvfrom(65536)
                    hb.accept(data, peer[0], time.monotonic())
                hb.refresh(time.monotonic())
        if args.send:
            if not hb.open(time.monotonic()) and not args.allow_no_heartbeat:
                raise RuntimeError('NO_LOCAL_HEARTBEAT: no image sent')
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
                for eye in (0, 1):
                    for packet in __import__('cymple_bridge.codec', fromlist=['cymple_packets']).cymple_packets(fixture, eye, 0):
                        out.sendto(packet, address(args.cymple_target))
        diag('SUMMARY', **hb.status(time.monotonic()), image_sent=args.send, app_compatibility='NOT_VERIFIED')
    finally:
        if sock: sock.close()
        diag.close()


def parser():
    p = argparse.ArgumentParser(description='CH347 bridge PC adapter; ARRIVAL_ONLY / UNKNOWN; no hardware claims')
    sub = p.add_subparsers(dest='command', required=True)
    r = sub.add_parser('receive'); r.set_defaults(func=receive)
    r.add_argument('--listen', default='0.0.0.0:23310')
    r.add_argument('--allow-source', action='append', type=ipv4)
    r.add_argument('--duration', type=float, default=0)
    r.add_argument('--ready-file')
    for name, default in asdict(Budgets()).items():
        r.add_argument('--'+name.replace('_','-'), **({'action':'store_true'} if isinstance(default,bool) else {'type':int,'default':default}))
    for target in (r,):
        heartbeat_options(target)
    s = sub.add_parser('simulate'); s.set_defaults(func=simulate)
    s.add_argument('--target', required=True); s.add_argument('--fixture', required=True)
    s.add_argument('--duration', type=float, default=5); s.add_argument('--fps', type=float, default=10)
    s.add_argument('--seed', type=int, default=1)
    s.add_argument('--fault', choices=['none','drop','duplicate','reorder','crc','old-session','one-eye','drop-ack'], default='none')
    s.add_argument('--diagnostics')
    s = sub.add_parser('replay'); s.set_defaults(func=replay)
    s.add_argument('--target', required=True); s.add_argument('--input', required=True); s.add_argument('--raw', action='store_true')
    s = sub.add_parser('vector-codec'); s.set_defaults(func=vector_codec)
    s.add_argument('--vectors', required=True); s.add_argument('--out', required=True)
    s = sub.add_parser('probe-cymple'); s.set_defaults(func=probe)
    heartbeat_options(s)
    s.add_argument('--fixture'); s.add_argument('--send', action='store_true')
    s.add_argument('--observe-heartbeat-seconds', type=float, default=0)
    return p


def heartbeat_options(p):
    p.add_argument('--cymple-target', default='127.0.0.1:23303')
    p.add_argument('--heartbeat-bind', default='0.0.0.0:23302')
    p.add_argument('--heartbeat-local-address', action='append', type=ipv4, default=[])
    p.add_argument('--heartbeat-allow-source', action='append', type=ipv4, default=[])
    p.add_argument('--allow-no-heartbeat', action='store_true')
    p.add_argument('--diagnostics')


def main():
    args = parser().parse_args()
    try:
        if getattr(args,'duration',0) < 0 or getattr(args,'fps',1) <= 0 or getattr(args,'observe_heartbeat_seconds',0) < 0:
            raise ValueError('DURATION_FPS_RANGE')
        args.func(args)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError) as ex:
        print(json.dumps(dict(event='ERROR', reason=str(ex))), file=sys.stderr, flush=True)
        return 2
