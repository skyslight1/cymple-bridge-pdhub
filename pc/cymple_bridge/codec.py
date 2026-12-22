# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit little endian wire codec. CRC detects damage, not identity."""
import struct
import zlib

NET_FIELDS = ('magic version type flags header_len payload_len eye timestamp_kind reserved '
              'bridge_session boot_id frame_id jpeg_total offset jpeg_crc32 capture_us '
              'relay_complete_us relay_first_us sync_uncertainty_us mapping_id packet_seq '
              'reserved84 reserved88 packet_crc32').split()
NET = struct.Struct('<4sBBHHHBBHQQIIIIQQQIIIIII')
CYMPLE = struct.Struct('<HHHHHBB')


class Reject(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise Reject(reason)


def crc(data):
    return zlib.crc32(data) & 0xffffffff


def jpeg_check(data):
    need(1 <= len(data) <= 65535, 'JPEG_LENGTH')
    need(data[:2] == b'\xff\xd8' and data[-2:] == b'\xff\xd9', 'JPEG_BOUNDARY')


def decode_net(data):
    need(96 <= len(data) <= 1200, 'NET_LENGTH')
    f = dict(zip(NET_FIELDS, NET.unpack_from(data)))
    f['magic'] = f['magic'].decode('ascii', errors='replace')
    f['payload_hex'] = data[96:].hex()
    need(f['magic'] == 'CBN1', 'MAGIC')
    need(f['version'] == 1, 'VERSION')
    need(1 <= f['type'] <= 7, 'TYPE')
    need(f['flags'] == 0, 'FLAGS_UNKNOWN')
    need(f['header_len'] == 96, 'HEADER_LENGTH')
    need(len(data) == 96 + f['payload_len'], 'PAYLOAD_LENGTH')
    need(f['bridge_session'] != 0, 'SESSION')
    need(not (f['reserved'] or f['reserved84'] or f['reserved88']), 'RESERVED')
    need(f['packet_crc32'] == crc(data[:92] + data[96:]), 'CRC')
    if f['type'] == 3:
        need(f['eye'] in (0, 1), 'EYE')
        need(f['timestamp_kind'] == 1 and f['sync_uncertainty_us'] == 0xffffffff and f['mapping_id'] == 0, 'TIMESTAMP_KIND')
        need(f['boot_id'] != 0, 'BOOT_ID')
        need(f['frame_id'] != 0, 'FRAME_ID')
        need(1 <= f['jpeg_total'] <= 65535, 'TOTAL_LENGTH')
        need(1 <= f['payload_len'] <= 1104, 'PAYLOAD_LENGTH')
        need(f['offset'] % 1104 == 0, 'OFFSET_ALIGNMENT')
        end = f['offset'] + f['payload_len']
        need(end <= f['jpeg_total'], 'FRAGMENT_RANGE')
        need(end == f['jpeg_total'] or f['payload_len'] == 1104, 'SHORT_FRAGMENT')
        need(f['relay_first_us'] <= f['relay_complete_us'], 'TIME_ORDER')
    else:
        need(f['eye'] == 255, 'CONTROL_EYE')
        need(all(f[k] == 0 for k in ('timestamp_kind', 'boot_id', 'frame_id', 'jpeg_total', 'offset', 'jpeg_crc32', 'capture_us', 'relay_complete_us', 'relay_first_us', 'sync_uncertainty_us', 'mapping_id')), 'CONTROL_FIELDS')
        need(f['payload_len'] == 16, 'CONTROL_LENGTH')
        a, b = struct.unpack('<QQ', data[96:])
        need(a != 0 and (b == 0 if f['type'] == 1 else b != 0), 'NONCE')
    return f


def encode_net(f):
    fields = dict(f)
    payload = bytes.fromhex(fields['payload_hex'])
    fields['magic'] = fields['magic'].encode('ascii')
    fields['packet_crc32'] = 0
    result = bytearray(NET.pack(*(fields[k] for k in NET_FIELDS)) + payload)
    struct.pack_into('<I', result, 92, crc(result[:92] + result[96:]))
    return bytes(result)


def packet(kind, session, payload, **extra):
    f = dict.fromkeys(NET_FIELDS, 0)
    f.update(magic='CBN1', version=1, type=kind, header_len=96, payload_len=len(payload), eye=255, bridge_session=session, payload_hex=payload.hex())
    f.update(extra)
    return encode_net(f)


def control(kind, session, client, server=0, seq=0):
    return packet(kind, session, struct.pack('<QQ', client, server), packet_seq=seq)


def fragments(jpeg, eye, boot, frame, session, capture_us=0, relay_first_us=0, relay_complete_us=0, seq=0):
    jpeg_check(jpeg)
    for offset in range(0, len(jpeg), 1104):
        yield packet(3, session, jpeg[offset:offset+1104], eye=eye, timestamp_kind=1, boot_id=boot, frame_id=frame, jpeg_total=len(jpeg), offset=offset, jpeg_crc32=crc(jpeg), capture_us=capture_us, relay_first_us=relay_first_us, relay_complete_us=relay_complete_us, sync_uncertainty_us=0xffffffff, packet_seq=seq & 0xffffffff)
        seq += 1


def decode_cymple(data):
    need(12 <= len(data) <= 1200, 'CYMPLE_LENGTH')
    kind, length, offset, total, size, eye, index = CYMPLE.unpack_from(data)
    need(kind == 5, 'TYPE')
    need(length == len(data)-4 and size == len(data)-12, 'PAYLOAD_LENGTH')
    need(eye in (0, 1), 'EYE')
    need(1 <= total <= 65535 and size > 0 and offset+size <= total, 'FRAGMENT_RANGE')
    return dict(type=kind, length=length, offset=offset, jpeg_total=total, payload_len=size, eye=eye, index=index, payload_hex=data[12:].hex())


def encode_cymple(f):
    return CYMPLE.pack(*(f[k] for k in ('type','length','offset','jpeg_total','payload_len','eye','index'))) + bytes.fromhex(f['payload_hex'])


def cymple_packets(jpeg, eye, index):
    jpeg_check(jpeg)
    need(eye in (0, 1), 'EYE')
    for offset in range(0, len(jpeg), 1188):
        part = jpeg[offset:offset+1188]
        yield CYMPLE.pack(5, 8+len(part), offset, len(jpeg), len(part), eye, index & 255) + part
