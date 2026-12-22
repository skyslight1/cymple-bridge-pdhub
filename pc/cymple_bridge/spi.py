# SPDX-License-Identifier: GPL-3.0-or-later
"""SPI v1 decoder and bounded assembly; mirrors Android's validated state machine.
CRC/JPEG primitives are shared with the existing PC codec; UDP is unchanged.
"""
from collections import Counter, deque
import struct
from .codec import need, crc, jpeg_check

FIELDS = ('magic version kind eye flags header_len payload_len slot_seq boot_id '
          'frame_id jpeg_total offset fragment_index capture_us jpeg_crc32 '
          'dropped_frames status reserved slot_crc32').split()
HEADER = struct.Struct('<4sBBBBHHIQIIIIQIIHHI')


def decode_spi(wire, eye):
    need(len(wire) == 256, 'SPI_LENGTH')
    f = dict(zip(FIELDS, HEADER.unpack_from(wire)))
    need(f['magic'] == b'CSB1', 'MAGIC')
    need(f['version'] == 1, 'VERSION')
    need(f['header_len'] == 64, 'HEADER_LENGTH')
    need(f['kind'] in (1, 2), 'KIND')
    need(f['eye'] in (0, 1) and f['eye'] == eye, 'PHYSICAL_EYE')
    need(f['boot_id'] != 0, 'BOOT_ID')
    need(f['reserved'] == 0, 'RESERVED')
    need(f['flags'] & ~3 == 0, 'FLAGS_UNKNOWN')
    n = f['payload_len']
    need(n == 0 if f['kind'] == 1 else 1 <= n <= 192, 'PAYLOAD_LENGTH')
    need(f['slot_crc32'] == crc(wire[:60] + wire[64:]), 'CRC')
    need(not any(wire[64+n:]), 'PADDING')
    if f['kind'] == 1:
        need(f['flags'] == 0, 'STATUS_FLAGS')
        need(f['status'] in range(5), 'STATUS_CODE')
        need(all(f[k] == 0 for k in ('frame_id','jpeg_total','offset','fragment_index','capture_us','jpeg_crc32')), 'STATUS_FIELDS')
    else:
        need(f['status'] == 0, 'DATA_STATUS')
        need(f['frame_id'] != 0, 'FRAME_ID')
        need(1 <= f['jpeg_total'] <= 65535, 'TOTAL_LENGTH')
        off, total = f['offset'], f['jpeg_total']
        need(off % 192 == 0, 'OFFSET_ALIGNMENT')
        need(f['fragment_index'] == off // 192, 'FRAGMENT_INDEX')
        need(off+n <= total, 'FRAGMENT_RANGE')
        need(off+n == total or n == 192, 'SHORT_FRAGMENT')
        need(bool(f['flags'] & 1) == (off == 0) and bool(f['flags'] & 2) == (off+n == total), 'FLAGS_MISMATCH')
    f['payload'] = wire[64:64+n]
    return f


class Assembler:
    def __init__(self, eye, emit=lambda **kw: None):
        self.eye, self.emit = eye, emit
        self.stats = Counter()
        self.boot = 0
        self.seq = None
        self.retired = deque(maxlen=8)
        self.done = deque(maxlen=64)
        self.current = None

    def drop(self, why):
        if self.current is not None:
            self.done.append(self.current['frame_id'])
            self.current = None
            self.stats[why] += 1
            self.emit(event=why, eye=self.eye)

    def expire(self, now):
        p = self.current
        if p:
            if now-p['first'] >= 5:
                self.drop('SPI_LIFETIME_TIMEOUT')
            elif now-p['last'] >= .5:
                self.drop('SPI_IDLE_TIMEOUT')

    def accept(self, wire, now):
        self.expire(now)
        f = decode_spi(wire, self.eye)
        self.stats['valid_slots'] += 1
        boot, frame, off = f['boot_id'], f['frame_id'], f['offset']
        if boot != self.boot:
            if boot in self.retired or (f['kind'] != 1 and off != 0):
                self.stats['retired_or_unknown_boot'] += 1
                return None
            if self.boot:
                self.retired.append(self.boot)
            self.drop('BOOT_DROP')
            self.boot, self.seq = boot, None
            self.done.clear()
            self.emit(event='BOOT_CHANGE', eye=self.eye, boot_id=boot)
        if self.seq is not None:
            delta = (f['slot_seq']-self.seq) & 0xffffffff
            if delta == 0 or delta >= 0x80000000:
                self.stats['duplicate_or_old_slot'] += 1
                return None
        self.seq = f['slot_seq']
        if f['kind'] == 1:
            self.stats['status_'+str(f['status'])] += 1
            self.emit(event='STATUS', eye=self.eye, boot_id=boot, status=f['status'], dropped_frames=f['dropped_frames'], slot_seq=self.seq)
            return None
        if frame in self.done:
            return None
        if self.current is None or self.current['frame_id'] != frame:
            if off:
                self.stats['unknown_nonfirst'] += 1
                return None
            self.drop('NEW_FIRST')
            self.current = dict(f, data=bytearray(f['jpeg_total']), covered=set(), count=0, first=now, last=now)
        p = self.current
        if any(p[k] != f[k] for k in ('jpeg_total','capture_us','jpeg_crc32')):
            self.drop('SPI_METADATA_CONFLICT')
            return None
        index = off//192
        if index in p['covered']:
            if p['data'][off:off+len(f['payload'])] != f['payload']:
                self.drop('SPI_DUPLICATE_CONFLICT')
            return None
        if now-p['last'] > .010:
            self.stats['SERVICE_BUDGET_EXCEEDED'] += 1
        p['data'][off:off+len(f['payload'])] = f['payload']
        p['covered'].add(index)
        p['count'] += len(f['payload'])
        p['last'] = now
        if p['count'] != len(p['data']):
            return None
        self.current = None
        self.done.append(frame)
        jpeg = bytes(p.pop('data'))
        need(crc(jpeg) == p['jpeg_crc32'], 'JPEG_CRC')
        jpeg_check(jpeg)
        self.stats['frames'] += 1
        return dict(eye=self.eye, boot_id=boot, frame_id=frame, capture_us=p['capture_us'], jpeg=jpeg, first=p['first'], complete=now)
