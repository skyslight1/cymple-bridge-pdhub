# SPDX-License-Identifier: GPL-3.0-or-later
"""Deterministic bounded receiver state; all deadlines use injected PC monotonic time."""
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
import secrets
import struct
from .codec import Reject, crc, jpeg_check, decode_net, control


@dataclass
class Budgets:
    net_idle_ms: int = 500
    net_lifetime_ms: int = 2000
    spi_idle_ms: int = 500
    spi_lifetime_ms: int = 5000
    healthy_slot_budget_ms: int = 10
    pair_window_ms: int = 30
    pair_wait_ms: int = 8000
    strict_sync: bool = False

    def __post_init__(self):
        if not (500 <= self.spi_idle_ms <= 2000 and 5000 <= self.spi_lifetime_ms <= 30000 and 10 <= self.healthy_slot_budget_ms <= 80):
            raise ValueError('SPI_BUDGET_RANGE')
        if self.spi_lifetime_ms < 341*self.healthy_slot_budget_ms + 1000:
            raise ValueError('SPI_LIFETIME_BUDGET_MISMATCH')
        if not (0 < self.net_idle_ms <= self.net_lifetime_ms and 1 <= self.pair_window_ms <= 250):
            raise ValueError('NETWORK_PAIR_BUDGET_RANGE')
        if self.pair_wait_ms < self.spi_lifetime_ms+self.net_lifetime_ms+1000:
            raise ValueError('PAIR_WAIT_BUDGET_MISMATCH')


@dataclass
class Frame:
    eye: int
    boot_id: int
    frame_id: int
    jpeg: bytes
    capture_us: int
    relay_first_us: int
    relay_complete_us: int
    bridge_session: int
    completed_at: float
    sync: str = 'ARRIVAL_ONLY'
    uncertainty: str = 'UNKNOWN'
    def trace(self):
        return dict(eye=self.eye, boot_id=self.boot_id, frame_id=self.frame_id,
                    bridge_session=self.bridge_session, capture_us=self.capture_us,
                    relay_first_us=self.relay_first_us, relay_complete_us=self.relay_complete_us,
                    pc_completed_monotonic_us=int(self.completed_at*1000000),
                    jpeg_bytes=len(self.jpeg), jpeg_crc32=crc(self.jpeg),
                    timestamp_kind=1, mapping_id=0, sync_uncertainty_us=0xffffffff,
                    sync=self.sync, uncertainty=self.uncertainty)


@dataclass
class Partial:
    metadata: tuple
    first: float
    progress: float
    fields: dict
    pieces: dict = field(default_factory=dict)


class Receiver:
    """One active peer, four pending challenges; <=4 partial +4 paired-wait JPEGs."""
    META = ('eye','boot_id','frame_id','jpeg_total','jpeg_crc32','capture_us','relay_complete_us','relay_first_us','bridge_session','timestamp_kind','sync_uncertainty_us','mapping_id')

    def __init__(self, allowed_sources=('127.0.0.1',), budgets=None, emit=None, nonce=None):
        self.allowed = frozenset(allowed_sources)
        if not self.allowed:
            raise ValueError('SOURCE_ALLOWLIST_REQUIRED')
        self.b = budgets or Budgets()
        self.emit = emit or (lambda event, **fields: None)
        self.nonce = nonce or (lambda: secrets.randbits(64) or 1)
        self.counts = Counter()
        self.pending = OrderedDict()
        self.active = None
        self.last_keepalive = 0
        self.reset_frames()

    def note(self, event, **fields):
        self.counts[event] += 1
        self.emit(event, **fields)

    def reset_frames(self):
        self.boots = [None, None]
        self.retired = [deque(maxlen=8), deque(maxlen=8)]
        self.parts = [OrderedDict(), OrderedDict()]
        self.done = [deque(maxlen=64), deque(maxlen=64)]
        # Terminal IDs in the inclusive [high-63, high] numeric window. Unlike
        # completion-order deque eviction, this cannot reopen an in-window ID.
        self.terminal = [set(), set()]
        self.waiting = [[], []]
        self.high = [0, 0]
        self.high_times = [None, None]

    def disconnect(self, reason='LOCAL_DISCONNECT'):
        self.note(reason)
        self.active = None
        self.pending.clear()
        self.reset_frames()

    def tick(self, now):
        for key, value in list(self.pending.items()):
            if now >= value[1]:
                del self.pending[key]
        if self.active and now >= self.active['last']+3:
            self.disconnect('SESSION_TIMEOUT')
        for eye in (0, 1):
            for key, p in list(self.parts[eye].items()):
                if now >= p.first+self.b.net_lifetime_ms/1000:
                    self.drop(eye, key, 'NET_LIFETIME_TIMEOUT')
                elif now >= p.progress+self.b.net_idle_ms/1000:
                    self.drop(eye, key, 'NET_IDLE_TIMEOUT')
            keep = []
            for f in self.waiting[eye]:
                if now >= f.completed_at+self.b.pair_wait_ms/1000:
                    self.note('PAIR_WAIT_TIMEOUT', eye=eye, frame_id=f.frame_id)
                else:
                    keep.append(f)
            self.waiting[eye] = keep
        replies = []
        if self.active and now >= self.last_keepalive+1:
            a = self.active
            replies.append((a['peer'], control(4, a['session'], a['client'], a['server'])))
            self.last_keepalive = now
        return replies

    def mark_terminal(self, eye, key):
        if key not in self.done[eye]:
            self.done[eye].append(key)
        if self.high[eye]-64 <= key[1] <= self.high[eye]:
            self.terminal[eye].add(key[1])

    def drop(self, eye, key, reason):
        self.parts[eye].pop(key, None)
        self.mark_terminal(eye, key)
        self.note(reason, eye=eye, boot_id=key[0], frame_id=key[1])

    def ingest(self, data, peer, now):
        replies = self.tick(now)
        pairs = []
        if peer[0] not in self.allowed:
            self.note('SOURCE_REJECTED', source=peer[0])
            return replies, pairs
        try:
            f = decode_net(data)
        except Reject as ex:
            self.note(str(ex))
            return replies, pairs
        sid, kind = f['bridge_session'], f['type']
        if kind == 1:
            client, _ = struct.unpack('<QQ', data[96:])
            if self.active:
                self.note('HELLO_WHILE_ACTIVE')
                return replies, pairs
            key = (peer, sid, client)
            if key not in self.pending:
                if len(self.pending) == 4:
                    self.note('PENDING_FULL')
                    return replies, pairs
                self.pending[key] = (self.nonce(), now+2)
            server, _ = self.pending[key]
            replies.append((peer, control(2, sid, client, server)))
            return replies, pairs
        if kind == 5:
            client, server = struct.unpack('<QQ', data[96:])
            key = (peer, sid, client)
            a = self.active
            if a and (peer, sid, client, server) == (a['peer'], a['session'], a['client'], a['server']):
                a['last'] = now
                replies.append((peer, control(6, sid, client, server)))
                self.note('ACK_RETRY')
            elif not a and key in self.pending and server == self.pending[key][0]:
                self.active = dict(peer=peer, session=sid, client=client, server=server, last=now)
                self.pending.clear()
                self.reset_frames()
                self.last_keepalive = now
                replies.append((peer, control(6, sid, client, server)))
                self.note('SESSION_ESTABLISHED', session=sid, source=peer[0])
            else:
                self.note('START_REJECTED')
            return replies, pairs
        a = self.active
        if not a or peer != a['peer'] or sid != a['session']:
            self.note('SESSION_REJECTED')
            return replies, pairs
        if kind in (4, 7):
            if struct.unpack('<QQ', data[96:]) != (a['client'], a['server']):
                self.note('NONCE_REJECTED')
                return replies, pairs
            a['last'] = now
            if kind == 7:
                self.disconnect('PEER_BYE')
        elif kind == 3:
            a['last'] = now
            result = self.data(f, now)
            if result:
                pair = self.pair(result, now)
                if pair:
                    pairs.append(pair)
        else:
            self.note('CONTROL_DIRECTION_REJECTED')
        return replies, pairs

    def data(self, f, now):
        eye, boot, fid = (f[k] for k in ('eye','boot_id','frame_id'))
        if boot != self.boots[eye]:
            if boot in self.retired[eye] or (self.boots[eye] is not None and f['offset'] != 0):
                self.note('OLD_OR_UNKNOWN_BOOT', eye=eye)
                return None
            if self.boots[eye] is not None:
                self.retired[eye].append(self.boots[eye])
            self.boots[eye] = boot
            self.parts[eye].clear()
            self.done[eye].clear()
            self.terminal[eye].clear()
            self.waiting[eye].clear()
            self.high[eye] = 0
            self.high_times[eye] = None
            self.note('BOOT_CHANGED', eye=eye, boot_id=boot)
        key = (boot, fid)
        if key in self.done[eye] or fid in self.terminal[eye]:
            self.note('FRAME_DUPLICATE', eye=eye)
            return None
        times = (f['capture_us'], f['relay_first_us'], f['relay_complete_us'])
        if fid > self.high[eye]:
            if self.high_times[eye] and any(a < b for a, b in zip(times, self.high_times[eye])):
                self.drop(eye, key, 'FRAME_TIME_ROLLBACK')
                return None
            self.high[eye], self.high_times[eye] = fid, times
            self.terminal[eye] = {i for i in self.terminal[eye] if i >= fid-64}
        elif fid+64 <= self.high[eye] and key not in self.parts[eye]:
            self.note('FRAME_OLD_OR_WRAP', eye=eye)
            return None
        metadata = tuple(f[k] for k in self.META)
        p = self.parts[eye].get(key)
        if p and p.metadata != metadata:
            self.drop(eye, key, 'FRAME_METADATA_CONFLICT')
            return None
        if not p:
            if len(self.parts[eye]) == 2:
                self.drop(eye, next(iter(self.parts[eye])), 'REASSEMBLY_EVICTED')
            p = Partial(metadata, now, now, f)
            self.parts[eye][key] = p
        offset = f['offset']
        payload = bytes.fromhex(f['payload_hex'])
        if offset in p.pieces:
            if p.pieces[offset] != payload:
                self.drop(eye, key, 'FRAGMENT_CONFLICT')
            else:
                self.note('FRAGMENT_DUPLICATE', eye=eye)
            return None
        p.pieces[offset] = payload
        p.progress = now
        total = f['jpeg_total']
        if len(p.pieces) != (total+1103)//1104:
            return None
        jpeg = b''.join(p.pieces[o] for o in range(0, total, 1104))
        self.parts[eye].pop(key)
        self.mark_terminal(eye, key)
        if len(jpeg) != total or crc(jpeg) != f['jpeg_crc32']:
            self.note('JPEG_CRC', eye=eye)
            return None
        try:
            jpeg_check(jpeg)
        except Reject as ex:
            self.note(str(ex), eye=eye)
            return None
        service_span = f['relay_complete_us']-f['relay_first_us']
        service_target = max(0, (total+191)//192-1)*self.b.healthy_slot_budget_ms*1000
        if service_span > service_target:
            self.note('SERVICE_BUDGET_EXCEEDED', eye=eye, relay_span_us=service_span, software_target_us=service_target, measured_hardware=False)
        frame = Frame(eye, boot, fid, jpeg, f['capture_us'], f['relay_first_us'], f['relay_complete_us'], f['bridge_session'], now)
        self.note('FRAME_COMPLETE', **frame.trace())
        return frame

    def pair(self, f, now):
        if self.b.strict_sync:
            self.note('STRICT_SYNC_UNMAPPED', eye=f.eye)
            return None
        other = self.waiting[1-f.eye]
        candidates = [p for p in other if abs(p.relay_first_us-f.relay_first_us) <= self.b.pair_window_ms*1000]
        if candidates:
            p = min(candidates, key=lambda p: (abs(p.relay_first_us-f.relay_first_us), p.relay_first_us, p.frame_id))
            other.remove(p)
            pair = (f, p) if f.eye == 0 else (p, f)
            self.note('PAIR_COMPLETE', left_frame=pair[0].frame_id, right_frame=pair[1].frame_id, left=pair[0].trace(), right=pair[1].trace(), arrival_delta_us=abs(p.relay_first_us-f.relay_first_us), sync='ARRIVAL_ONLY', uncertainty='UNKNOWN')
            return pair
        if len(self.waiting[f.eye]) == 2:
            self.note('PAIR_QUEUE_FULL', eye=f.eye)
        else:
            self.waiting[f.eye].append(f)
        return None

    def snapshot(self):
        return dict(active_session=self.active['session'] if self.active else None, pending=len(self.pending), partials=[len(x) for x in self.parts], waiting=[len(x) for x in self.waiting], buffered_bytes=sum(sum(len(v) for v in p.pieces.values()) for e in self.parts for p in e.values())+sum(len(f.jpeg) for e in self.waiting for f in e), sync='ARRIVAL_ONLY', uncertainty='UNKNOWN', counts=dict(self.counts))
