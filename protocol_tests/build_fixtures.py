"""Auditable fixture provenance builder; NOT run by tests or vector CLIs.
SPDX-License-Identifier: GPL-3.0-or-later
Requires already installed Pillow only to create original synthetic JPEG.
Golden changes require protocol owner review. Never regenerate to hide a failure.
"""
from pathlib import Path
import hashlib
import io
import json
import struct
import zlib
import PIL
from PIL import Image

ROOT = Path(__file__).resolve().parent / 'vectors'
ROOT.mkdir(exist_ok=True)
# Original 8x8 neutral checker, no camera/person data, no downloaded image.
image = Image.new('RGB', (8, 8))
image.putdata([(48 + 20 * ((x + y) % 2), 64, 80) for y in range(8) for x in range(8)])
buffer = io.BytesIO()
image.save(buffer, format='JPEG', quality=70, subsampling=0, optimize=False, progressive=False)
jpeg = buffer.getvalue()
(ROOT / 'tiny.jpg').write_bytes(jpeg)
crc = lambda b: zlib.crc32(b) & 0xffffffff
cases = []


def add(name, codec, wire, error=None, jpeg_error=None, **extra):
    cases.append(dict(id=name, codec=codec, wire_hex=wire.hex(),
                      expected_error=error, jpeg_error=jpeg_error, **extra))


def spi(payload=b'123456789', *, eye=0, flags=3, total=None, offset=0, kind=2, status=0,
        boot=0x0102030405060708, frame=42, seq=7):
    if total is None:
        total = len(payload)
    b = bytearray(256)
    struct.pack_into('<4sBBBBHHIQIIIIQIIHH', b, 0, b'CSB1', 1, kind, eye, flags, 64,
                     len(payload), seq, boot, frame, total, offset, offset // 192,
                     1000000 if kind == 2 else 0, crc(b'123456789') if kind == 2 else 0,
                     5, status, 0)
    b[64:64+len(payload)] = payload
    return seal(b, 'spi')


def seal(b, codec):
    b = bytearray(b)
    pos, start = (60, 64) if codec == 'spi' else (92, 96)
    struct.pack_into('<I', b, pos, crc(b[:pos] + b[start:]))
    return bytes(b)


def mutate(name, codec, wire, pos, fmt, value, error, reseal=True):
    b = bytearray(wire)
    struct.pack_into(fmt, b, pos, value)
    add(name, codec, seal(b, codec) if reseal else bytes(b), error)


invalid = spi(flags=1)
valid = spi()
assert invalid[60:64].hex() == '51194172'
assert valid[60:64].hex() == 'd740d02c'
add('spi_layout_historical_bad_flags', 'spi', invalid, 'FLAGS_MISMATCH')
add('spi_ascii_valid_fields', 'spi', valid, jpeg_error='JPEG_BOUNDARY')
for status in range(5):
    add('spi_status_' + str(status), 'spi', spi(b'', flags=0, kind=1, total=0, frame=0, status=status))
for total in (1, 192, 193, 65535):
    for offset in sorted({0, ((total - 1) // 192) * 192}):
        n = min(192, total-offset)
        flags = (1 if offset == 0 else 0) | (2 if offset+n == total else 0)
        add(f'spi_boundary_{total}_{offset}', 'spi', spi(bytes([0x5a])*n, total=total, offset=offset, flags=flags))
for name, pos, fmt, value, error in [
    ('flags_unknown',7,'B',4,'FLAGS_UNKNOWN'), ('no_first',7,'B',2,'FLAGS_MISMATCH'),
    ('zero_total',28,'I',0,'TOTAL_LENGTH'), ('oversize_total',28,'I',65536,'TOTAL_LENGTH'),
    ('zero_payload',10,'H',0,'PAYLOAD_LENGTH'), ('large_payload',10,'H',193,'PAYLOAD_LENGTH'),
    ('offset',32,'I',1,'OFFSET_ALIGNMENT'), ('index',36,'I',1,'FRAGMENT_INDEX'),
    ('padding',100,'B',1,'PADDING'), ('reserved',58,'H',1,'RESERVED'),
    ('eye',6,'B',2,'EYE'), ('boot_zero',16,'Q',0,'BOOT_ID'),
    ('frame_zero',24,'I',0,'FRAME_ID'), ('data_status',56,'H',1,'DATA_STATUS'),
    ('version',4,'B',2,'VERSION'), ('kind',5,'B',3,'KIND')]:
    mutate('spi_bad_'+name,'spi',valid,pos,fmt,value,error)
mutate('spi_corrupt_crc','spi',valid,64,'B',0,'CRC',False)
add('spi_short_wire','spi',valid[:-1],'SPI_LENGTH')
add('spi_long_wire','spi',valid+b'\0','SPI_LENGTH')
statuswire = spi(b'',flags=0,kind=1,total=0,frame=0)
mutate('spi_status_flags','spi',statuswire,7,'B',1,'STATUS_FLAGS')
mutate('spi_status_unknown','spi',statuswire,56,'H',5,'STATUS_CODE')
mutate('spi_status_frame','spi',statuswire,24,'I',1,'STATUS_FIELDS')


def net(payload=b'123456789', *, kind=3, eye=0, total=None, offset=0, seq=3):
    if total is None:
        total = len(payload)
    b = bytearray(96+len(payload))
    struct.pack_into('<4sBBHHHBBHQQIIIIQQQIIIIII', b, 0,
        b'CBN1',1,kind,0,96,len(payload),eye if kind==3 else 255,1 if kind==3 else 0,0,
        0x1112131415161718,0x0102030405060708 if kind==3 else 0,
        42 if kind==3 else 0,total if kind==3 else 0,offset if kind==3 else 0,
        crc(b'123456789') if kind==3 else 0,1000000 if kind==3 else 0,
        2000000 if kind==3 else 0,1900000 if kind==3 else 0,
        0xffffffff if kind==3 else 0,0,seq,0,0,0)
    b[96:] = payload
    return seal(b,'net')


network = net()
assert network[92:96].hex() == 'ae734f4a'
add('net_ascii_layout','net',network,jpeg_error='JPEG_BOUNDARY')
for total in (1, 1104, 1105, 65535):
    for offset in sorted({0, ((total-1)//1104)*1104}):
        add(f'net_boundary_{total}_{offset}', 'net', net(bytes([0x5a])*min(1104,total-offset),total=total,offset=offset))
for kind, name in [(1,'hello'),(2,'accept'),(5,'start'),(6,'ack'),(4,'keepalive'),(7,'bye')]:
    add('net_'+name,'net',net(struct.pack('<QQ',0x2122232425262728,0 if kind==1 else 0x3132333435363738),kind=kind))
for name,pos,fmt,value,error in [
    ('flags',6,'H',1,'FLAGS_UNKNOWN'), ('total_zero',36,'I',0,'TOTAL_LENGTH'),
    ('total_over',36,'I',65536,'TOTAL_LENGTH'), ('offset',40,'I',1,'OFFSET_ALIGNMENT'),
    ('reserved',84,'I',1,'RESERVED'), ('time_order',64,'Q',2000001,'TIME_ORDER'),
    ('mapping',76,'I',1,'TIMESTAMP_KIND'), ('session_zero',16,'Q',0,'SESSION'),
    ('eye',12,'B',255,'EYE'), ('payload_length',10,'H',8,'PAYLOAD_LENGTH')]:
    mutate('net_bad_'+name,'net',network,pos,fmt,value,error)
mutate('net_corrupt_crc','net',network,96,'B',0,'CRC',False)
add('net_truncated','net',network[:95],'NET_LENGTH')
add('net_over_mtu','net',network+bytes(1201-len(network)),'NET_LENGTH')
cymple = bytes.fromhex('05001100000009000900002a313233343536373839')
add('cymple_ascii_layout','cymple',cymple,jpeg_error='JPEG_BOUNDARY')
for eye in (0,1):
    whole_crc = crc(jpeg)
    for offset in range(0,len(jpeg),192):
        wire = bytearray(spi(jpeg[offset:offset+192],eye=eye,total=len(jpeg),offset=offset,
                            flags=(1 if offset==0 else 0)|(2 if offset+192>=len(jpeg) else 0)))
        struct.pack_into('<I',wire,48,whole_crc)
        add(f'spi_tiny_eye{eye}_{offset}','spi',seal(wire,'spi'),image_id='tiny',frame_group=f'spi_tiny_eye{eye}')
    for offset in range(0,len(jpeg),1104):
        wire = bytearray(net(jpeg[offset:offset+1104],eye=eye,total=len(jpeg),offset=offset))
        struct.pack_into('<I',wire,44,whole_crc)
        add(f'net_tiny_eye{eye}_{offset}','net',seal(wire,'net'),image_id='tiny',frame_group=f'net_tiny_eye{eye}')
    add(f'cymple_tiny_eye{eye}','cymple',struct.pack('<HHHHHBB',5,8+len(jpeg),0,len(jpeg),len(jpeg),eye,42)+jpeg,image_id='tiny',frame_group=f'cymple_tiny_eye{eye}')
for name,value in {
    'c0_default':'c01a000000040100000000010000022000000007000000000000000000',
    'c1_high':'c10a00c000000000c000000000',
    'c1_left':'c10a008000000000c000000000',
    'c1_right':'c10a00c0000000008000000000',
    'c3_read256':'c3040000010000'}.items():
    add(name,'command',bytes.fromhex(value))
add('c3_bad_request','command',bytes.fromhex('c3040000000000'),'COMMAND_PROFILE')
add('c1_truncated','command',bytes.fromhex('c10a00'),'COMMAND_LENGTH')
replies=[]
response=bytes.fromhex('c30001')+valid
for name,chunks in [('one_read',[response]),('byte_reads',[bytes([b]) for b in response]),
                    ('two_packets',[bytes.fromhex('c38000')+valid[:128]+bytes.fromhex('c38000')+valid[128:]])]:
    replies.append(dict(id='c3_'+name,chunks_hex=[x.hex() for x in chunks],expected_hex=valid.hex(),expected_error=None))
for name,data,error in [('wrong_command',bytes.fromhex('c40100ff'),'C3_COMMAND'),
                        ('zero',bytes.fromhex('c30000'),'C3_LENGTH'),
                        ('overflow',bytes.fromhex('c30101'),'C3_OVERFLOW'),
                        ('too_large',bytes.fromhex('c3fc01'),'C3_LENGTH'),
                        ('partial',response[:-1],'C3_INCOMPLETE'),
                        ('extra',response+b'\0','C3_EXTRA')]:
    replies.append(dict(id='c3_'+name,chunks_hex=[data.hex()],expected_hex=None,expected_error=error))
# Store decoded expectations from the independently specified layout, not oracle imports.
for case in cases:
    b = bytes.fromhex(case['wire_hex'])
    if case['codec'] == 'spi' and len(b) == 256:
        case['header_hex'] = b[:64].hex()
        case['payload_hex'] = b[64:64+min(struct.unpack_from('<H',b,10)[0],192)].hex()
        case['expected_crc32'] = struct.unpack_from('<I',b,60)[0]
    elif case['codec'] == 'net' and len(b) >= 96:
        case['header_hex'] = b[:96].hex()
        case['payload_hex'] = b[96:].hex()
        case['expected_crc32'] = struct.unpack_from('<I',b,92)[0]
    elif case['codec'] == 'cymple':
        case['header_hex'] = b[:12].hex()
        case['payload_hex'] = b[12:].hex()
fixture=dict(schema='cymple-bridge-golden-v1',protocol_version=1,
    source='docs/PROTOCOL.md frozen 2026-11-12; independent struct+zlib fixture builder',
    image=dict(id='tiny',path='tiny.jpg',sha256=hashlib.sha256(jpeg).hexdigest(),length=len(jpeg),
               crc32=crc(jpeg),width=8,height=8,pillow_version=PIL.__version__,
               source='Original synthetic RGB checker from build_fixtures.py; GPL-3.0-or-later'),
    crc_vectors=[dict(id='empty',input_hex='',expected=0),dict(id='check',input_hex=b'123456789'.hex(),expected=0xcbf43926)],
    packets=cases,c3_streams=replies)
(ROOT/'golden-v1.json').write_text(json.dumps(fixture,indent=2)+'\n',encoding='utf-8')
print('CREATED',len(cases),'packets;',len(replies),'streams; JPEG',len(jpeg),fixture['image']['sha256'])
