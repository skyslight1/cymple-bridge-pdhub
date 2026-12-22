"""Independent v1 wire oracle. No imports from firmware/android/pc.
SPDX-License-Identifier: GPL-3.0-or-later

This module checks packet semantics separately from full JPEG validity.
Errors are stable fixture/CLI labels, not a requirement on application log text.
"""
import struct


class Reject(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Reject(reason)


def crc32(data):
    value = 0xffffffff
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xedb88320 if value & 1 else 0)
    return value ^ 0xffffffff


def jpeg_check(data):
    require(1 <= len(data) <= 65535, 'JPEG_LENGTH')
    require(data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'), 'JPEG_BOUNDARY')


SPI_FIELDS = ('magic version kind eye flags header_len payload_len slot_seq boot_id '
              'frame_id jpeg_total offset fragment_index capture_us jpeg_crc32 '
              'dropped_frames status reserved slot_crc32').split()
SPI_FMT = '<4sBBBBHHIQIIIIQIIHHI'
NET_FIELDS = ('magic version type flags header_len payload_len eye timestamp_kind reserved '
              'bridge_session boot_id frame_id jpeg_total offset jpeg_crc32 capture_us '
              'relay_complete_us relay_first_us sync_uncertainty_us mapping_id packet_seq '
              'reserved84 reserved88 packet_crc32').split()
NET_FMT = '<4sBBHHHBBHQQIIIIQQQIIIIII'


def raw_spi(wire):
    require(len(wire) == 256, 'SPI_LENGTH')
    fields = dict(zip(SPI_FIELDS, struct.unpack_from(SPI_FMT, wire)))
    fields['magic'] = fields['magic'].decode('ascii', errors='replace')
    fields['payload_hex'] = wire[64:64 + min(fields['payload_len'], 192)].hex()
    return fields


def decode_spi(wire, expected_eye=None):
    f = raw_spi(wire)
    require(f['magic'] == 'CSB1', 'MAGIC')
    require(f['version'] == 1, 'VERSION')
    require(f['header_len'] == 64, 'HEADER_LENGTH')
    require(f['kind'] in (1, 2), 'KIND')
    require(f['eye'] in (0, 1), 'EYE')
    require(expected_eye is None or f['eye'] == expected_eye, 'PHYSICAL_EYE')
    require(f['boot_id'] != 0, 'BOOT_ID')
    require(f['reserved'] == 0, 'RESERVED')
    require(f['flags'] & ~3 == 0, 'FLAGS_UNKNOWN')
    require((f['payload_len'] == 0 if f['kind'] == 1 else 1 <= f['payload_len'] <= 192), 'PAYLOAD_LENGTH')
    require(f['slot_crc32'] == crc32(wire[:60] + wire[64:]), 'CRC')
    require(not any(wire[64 + f['payload_len']:]), 'PADDING')
    if f['kind'] == 1:
        require(f['flags'] == 0, 'STATUS_FLAGS')
        require(f['status'] in range(5), 'STATUS_CODE')
        require(all(f[k] == 0 for k in ('payload_len', 'frame_id', 'jpeg_total', 'offset',
                    'fragment_index', 'capture_us', 'jpeg_crc32')), 'STATUS_FIELDS')
    else:
        require(f['status'] == 0, 'DATA_STATUS')
        require(f['frame_id'] != 0, 'FRAME_ID')
        require(1 <= f['jpeg_total'] <= 65535, 'TOTAL_LENGTH')
        require(1 <= f['payload_len'] <= 192, 'PAYLOAD_LENGTH')
        require(f['offset'] % 192 == 0, 'OFFSET_ALIGNMENT')
        require(f['fragment_index'] == f['offset'] // 192, 'FRAGMENT_INDEX')
        end = f['offset'] + f['payload_len']
        require(end <= f['jpeg_total'], 'FRAGMENT_RANGE')
        require(end == f['jpeg_total'] or f['payload_len'] == 192, 'SHORT_FRAGMENT')
        require(bool(f['flags'] & 1) == (f['offset'] == 0) and
                bool(f['flags'] & 2) == (end == f['jpeg_total']), 'FLAGS_MISMATCH')
    return f


def encode_spi(f):
    values = dict(f)
    payload = bytes.fromhex(values.pop('payload_hex'))
    values['magic'] = values['magic'].encode('ascii')
    values['slot_crc32'] = 0
    wire = bytearray(struct.pack(SPI_FMT, *(values[k] for k in SPI_FIELDS)) + payload)
    require(len(payload) == f['payload_len'] and len(wire) <= 256, 'PAYLOAD_LENGTH')
    wire.extend(bytes(256 - len(wire)))
    struct.pack_into('<I', wire, 60, crc32(wire[:60] + wire[64:]))
    return bytes(wire)


def decode_net(wire):
    require(96 <= len(wire) <= 1200, 'NET_LENGTH')
    f = dict(zip(NET_FIELDS, struct.unpack_from(NET_FMT, wire)))
    f['magic'] = f['magic'].decode('ascii', errors='replace')
    f['payload_hex'] = wire[96:].hex()
    require(f['magic'] == 'CBN1', 'MAGIC')
    require(f['version'] == 1, 'VERSION')
    require(f['type'] in range(1, 8), 'TYPE')
    require(f['flags'] == 0, 'FLAGS_UNKNOWN')
    require(f['header_len'] == 96, 'HEADER_LENGTH')
    require(len(wire) == 96 + f['payload_len'], 'PAYLOAD_LENGTH')
    require(f['bridge_session'] != 0, 'SESSION')
    require(all(f[k] == 0 for k in ('reserved', 'reserved84', 'reserved88')), 'RESERVED')
    require(f['packet_crc32'] == crc32(wire[:92] + wire[96:]), 'CRC')
    if f['type'] == 3:
        require(f['eye'] in (0, 1), 'EYE')
        require(f['timestamp_kind'] == 1 and f['sync_uncertainty_us'] == 0xffffffff
                and f['mapping_id'] == 0, 'TIMESTAMP_KIND')
        require(f['boot_id'] != 0, 'BOOT_ID')
        require(f['frame_id'] != 0, 'FRAME_ID')
        require(1 <= f['jpeg_total'] <= 65535, 'TOTAL_LENGTH')
        require(1 <= f['payload_len'] <= 1104, 'PAYLOAD_LENGTH')
        require(f['offset'] % 1104 == 0, 'OFFSET_ALIGNMENT')
        end = f['offset'] + f['payload_len']
        require(end <= f['jpeg_total'], 'FRAGMENT_RANGE')
        require(end == f['jpeg_total'] or f['payload_len'] == 1104, 'SHORT_FRAGMENT')
        require(f['relay_first_us'] <= f['relay_complete_us'], 'TIME_ORDER')
    else:
        require(f['eye'] == 255, 'CONTROL_EYE')
        require(all(f[k] == 0 for k in ('timestamp_kind', 'boot_id', 'frame_id', 'jpeg_total',
                    'offset', 'jpeg_crc32', 'capture_us', 'relay_complete_us', 'relay_first_us',
                    'sync_uncertainty_us', 'mapping_id')), 'CONTROL_FIELDS')
        require(f['payload_len'] == 16, 'CONTROL_LENGTH')
        client, server = struct.unpack('<QQ', wire[96:])
        require(client != 0 and ((server == 0) if f['type'] == 1 else (server != 0)), 'NONCE')
    return f


def encode_net(f):
    values = dict(f)
    payload = bytes.fromhex(values.pop('payload_hex'))
    values['magic'] = values['magic'].encode('ascii')
    values['packet_crc32'] = 0
    wire = bytearray(struct.pack(NET_FMT, *(values[k] for k in NET_FIELDS)) + payload)
    struct.pack_into('<I', wire, 92, crc32(wire[:92] + wire[96:]))
    return bytes(wire)


def decode_cymple(wire):
    require(12 <= len(wire) <= 1200, 'CYMPLE_LENGTH')
    kind, length, offset, total, size, eye, index = struct.unpack_from('<HHHHHBB', wire)
    require(kind == 5, 'TYPE')
    require(length == len(wire) - 4 and size == len(wire) - 12, 'PAYLOAD_LENGTH')
    require(eye in (0, 1), 'EYE')
    require(1 <= total <= 65535 and size > 0 and offset + size <= total, 'FRAGMENT_RANGE')
    return dict(type=kind, length=length, offset=offset, jpeg_total=total,
                payload_len=size, eye=eye, index=index, payload_hex=wire[12:].hex())


def encode_cymple(f):
    return struct.pack('<HHHHHBB', f['type'], f['length'], f['offset'], f['jpeg_total'],
                       f['payload_len'], f['eye'], f['index']) + bytes.fromhex(f['payload_hex'])


C0 = bytes.fromhex('c0 1a 00 00 00 04 01 00 00 00 00 01 00 00 02 20 00 00 00 07 00 00 00 00 00 00 00 00 00')
C1 = {name: bytes.fromhex(value) for name, value in {
    'high': 'c1 0a 00 c0 00 00 00 00 c0 00 00 00 00',
    'left': 'c1 0a 00 80 00 00 00 00 c0 00 00 00 00',
    'right': 'c1 0a 00 c0 00 00 00 00 80 00 00 00 00'}.items()}
C3 = bytes.fromhex('c3 04 00 00 01 00 00')


def decode_command(wire):
    require(len(wire) >= 3, 'COMMAND_LENGTH')
    command, length = struct.unpack_from('<BH', wire)
    require(len(wire) == length + 3, 'COMMAND_LENGTH')
    require(wire in (C0, *C1.values(), C3), 'COMMAND_PROFILE')
    return {'command': command, 'payload_hex': wire[3:].hex()}


class C3Replies:
    """A bounded stream parser for one fixed 256-byte slot; finish is mandatory."""
    def __init__(self):
        self.buffer = bytearray()
        self.result = bytearray()

    def feed(self, data):
        # Consume byte by byte: never buffer an arbitrary USB read wholesale.
        for byte in data:
            require(len(self.result) < 256, 'C3_EXTRA')
            self.buffer.append(byte)
            if len(self.buffer) >= 3:
                command, size = struct.unpack_from('<BH', self.buffer)
                require(command == 0xc3, 'C3_COMMAND')
                require(1 <= size <= 507, 'C3_LENGTH')
                require(len(self.result) + size <= 256, 'C3_OVERFLOW')
                if len(self.buffer) == 3 + size:
                    self.result.extend(self.buffer[3:])
                    self.buffer.clear()
        return bytes(self.result)

    def finish(self):
        require(not self.buffer and len(self.result) == 256, 'C3_INCOMPLETE')
        return bytes(self.result)


DECODERS = {'spi': decode_spi, 'net': decode_net, 'cymple': decode_cymple, 'command': decode_command}
ENCODERS = {'spi': encode_spi, 'net': encode_net, 'cymple': encode_cymple}
