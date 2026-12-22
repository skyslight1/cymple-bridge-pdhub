# SPDX-License-Identifier: GPL-3.0-or-later
import io
from contextlib import redirect_stdout
import tempfile
import ctypes as C
import json
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from cymple_bridge.codec import crc, Reject
from cymple_bridge.spi import Assembler, decode_spi, HEADER, FIELDS
from cymple_bridge.ch347_windows import SpiConfig, DeviceInfo, validate_device, OfficialApi, OBSERVED_DLL_SHA256, snapshot
from cymple_bridge.windows_reader import capture, main

ROOT = Path(__file__).resolve().parents[2]


def slot(jpeg=b'\xff\xd8abc\xff\xd9',eye=0,boot=1,frame=1,seq=1,off=0,**kw):
    f = dict.fromkeys(FIELDS,0)
    data = jpeg[off:off+192]
    f.update(magic=b'CSB1',version=1,kind=2,eye=eye,flags=(1 if off==0 else 0)|(2 if off+len(data)==len(jpeg) else 0),
             header_len=64,payload_len=len(data),slot_seq=seq,boot_id=boot,frame_id=frame,
             jpeg_total=len(jpeg),offset=off,fragment_index=off//192,jpeg_crc32=crc(jpeg))
    f.update(kw)
    if f['kind']==1:
        data=b''
        for k in ('flags','payload_len','frame_id','jpeg_total','offset','fragment_index','jpeg_crc32'):
            f[k]=0
    wire=bytearray(HEADER.pack(*(f[k] for k in FIELDS))+data)
    wire.extend(bytes(256-len(wire)))
    struct.pack_into('<I',wire,60,crc(wire[:60]+wire[64:]))
    return bytes(wire)


def device():
    return dict(index=0,device_id='USB\\VID_1A86&PID_55DB&MI_02',usb_class=0,function=1,chip_mode=1,
                interface=2,in_endpoint=0x86,out_endpoint=6,bulk_in_max=512,bulk_out_max=512,
                speed=1,firmware=68)


def observed_device():
    d=device()
    d.update(device_id='USB\\VID_1A86&PID_55DB&MI_02#7&2887B016&0&0002#',
             interface=0,in_endpoint=6)
    return d


class Clock:
    def __init__(self):self.t=0
    def now(self):return self.t
    def pause(self,n):self.t+=n


class FakeApi:
    identity = {}
    def __init__(self,clock,fail=None):self.c=clock;self.calls=[];self.fail=fail;self.seq=0
    def open(self,i):self.calls.append(('open',i));return True
    def close(self,i):self.calls.append(('close',i))
    def info(self,i):return device()
    def configure(self,i,e):
        self.calls.append(('configure',e))
        if self.fail=='config':raise OSError('CONFIG_FAILED')
    def high(self,i):self.calls.append(('high',self.c.now()))
    def read(self,i,e):
        self.calls.append(('read',e,self.c.now()))
        if self.fail=='read':raise OSError('USB_FAILED')
        if self.fail=='cancel':raise KeyboardInterrupt
        self.seq+=1
        return slot(eye=e,seq=self.seq,frame=self.seq)


class WindowsReaderTests(unittest.TestCase):
    def test_official_packed_abi(self):
        self.assertEqual(C.sizeof(SpiConfig),20)
        self.assertEqual(SpiConfig.iChipSelect.offset,6)
        self.assertEqual(SpiConfig.iDelayDeactive.offset,16)
        self.assertEqual(DeviceInfo.DevHandle.offset,328)
        self.assertEqual(DeviceInfo.FirewareVer.offset,536+C.sizeof(C.c_void_p))
        self.assertEqual(C.sizeof(DeviceInfo),537+C.sizeof(C.c_void_p))

    def test_shared_spi_golden_vectors(self):
        vectors=json.loads((ROOT/'protocol_tests/vectors/golden-v1.json').read_text())
        checked=0
        for v in vectors['packets']:
            if v['codec']!='spi':continue
            wire=bytes.fromhex(v['wire_hex'])
            expected=v.get('expected_error')
            if expected:
                with self.assertRaises(Reject,msg=v['id']):decode_spi(wire,wire[6])
            else:
                decode_spi(wire,wire[6])
            checked+=1
        self.assertGreater(checked,5)

    def test_physical_eye_crc_padding(self):
        with self.assertRaisesRegex(Reject,'PHYSICAL_EYE'):decode_spi(slot(eye=1),0)
        b=bytearray(slot());b[64]^=1
        with self.assertRaisesRegex(Reject,'CRC'):decode_spi(b,0)
        b=bytearray(slot());b[-1]=1;struct.pack_into('<I',b,60,crc(b[:60]+b[64:]))
        with self.assertRaisesRegex(Reject,'PADDING'):decode_spi(b,0)

    def test_real_fixture_maximum_and_missing(self):
        for jpeg in ((ROOT/'protocol_tests/vectors/tiny.jpg').read_bytes(),b'\xff\xd8'+bytes(65531)+b'\xff\xd9'):
            a=Assembler(0);result=None
            for n,off in enumerate(range(0,len(jpeg),192)):
                result=a.accept(slot(jpeg,seq=n+1,off=off),n*.003)
                if a.current:self.assertLessEqual(len(a.current['data']),65535)
            self.assertEqual(result['jpeg'],jpeg)
            self.assertEqual(a.stats['frames'],1)
        a=Assembler(0);a.accept(slot(jpeg),0)
        self.assertIsNone(a.accept(slot(jpeg,seq=2,off=384),.003))
        a.expire(.503)
        self.assertIsNone(a.current)

    def test_duplicate_status_do_not_extend_idle(self):
        jpeg=b'\xff\xd8'+bytes(400)+b'\xff\xd9';a=Assembler(0)
        a.accept(slot(jpeg),0)
        a.accept(slot(jpeg,seq=2),.3)
        a.accept(slot(kind=1,seq=3),.4)
        a.expire(.5)
        self.assertEqual(a.stats['SPI_IDLE_TIMEOUT'],1)

    def test_lifetime_and_boot_retirement(self):
        jpeg=b'\xff\xd8'+bytes(65531)+b'\xff\xd9';a=Assembler(0)
        for n in range(21):a.accept(slot(jpeg,seq=n+1,off=n*192),n*.25)
        self.assertEqual(a.stats['SPI_LIFETIME_TIMEOUT'],1)
        a.accept(slot(boot=2,kind=1,seq=1),6)
        self.assertIsNone(a.accept(slot(boot=1,seq=99),6.1))
        self.assertEqual(a.boot,2)
        self.assertLessEqual(len(a.retired),8)

    def test_jpeg_crc_and_boundary(self):
        a=Assembler(0)
        with self.assertRaisesRegex(Reject,'JPEG_CRC'):a.accept(slot(jpeg_crc32=1),0)
        with self.assertRaisesRegex(Reject,'JPEG_BOUNDARY'):Assembler(0).accept(slot(b'abcdef'),0)

    def test_metadata_and_duplicate_conflict(self):
        jpeg=b'\xff\xd8'+bytes(400)+b'\xff\xd9';a=Assembler(0);a.accept(slot(jpeg),0)
        a.accept(slot(jpeg,seq=2,off=192,capture_us=99),.01)
        self.assertEqual(a.stats['SPI_METADATA_CONFLICT'],1)
        a=Assembler(0);a.accept(slot(jpeg),0)
        other=bytearray(slot(jpeg,seq=2));other[80]^=1;struct.pack_into('<I',other,60,crc(other[:60]+other[64:]))
        a.accept(other,.01)
        self.assertEqual(a.stats['SPI_DUPLICATE_CONFLICT'],1)

    def test_device_reject_mode_endpoint_index(self):
        validate_device(device(),0)
        for field,value in [('chip_mode',2),('interface',0),('index',1),('in_endpoint',0x81),('device_id','COM19')]:
            d=device();d[field]=value
            with self.assertRaises(ValueError):validate_device(d,0)

    def test_observed_identity_requires_reviewed_profile(self):
        d=observed_device()
        result=validate_device(d,0,dll_sha256=OBSERVED_DLL_SHA256)
        self.assertEqual(result['identity_profile'],'wch-win1x-a64-fw44-observed-mode1-mi02')
        self.assertFalse(result['usb_descriptor_read'])
        self.assertIn('unknown',result['sdk_field_semantics'])
        for digest in (None,'unknown','d08c1ccd0146376a55602d9f2038dabc39c36af95cf7a36f11b17d42f8420388'):
            with self.subTest(digest=digest), self.assertRaisesRegex(ValueError,'UNREVIEWED'):
                validate_device(d,0,dll_sha256=digest)
        for field,value in [('firmware',69),('interface',1),('in_endpoint',0x86),
                            ('out_endpoint',0x86),('in_endpoint',0x16),('interface',2),
                            ('speed',0),('bulk_in_max',64),('bulk_out_max',0),
                            ('usb_class',2),('usb_class',3),('function',0),('chip_mode',3)]:
            bad=dict(d);bad[field]=value
            with self.subTest(field=field,value=value), self.assertRaises(ValueError):
                validate_device(bad,0,dll_sha256=OBSERVED_DLL_SHA256)

    def test_identity_paths_require_exact_consistent_mi02(self):
        for identity in ('COM19','XUSB\\VID_1A86&PID_55DB&MI_02',
                         'USB\\VID_1A86&PID_55DB0&MI_02','USB\\VID_1A86&PID_55DB',
                         'USB\\VID_1A86&PID_55DB&MI_020','USB\\VID_1A86&PID_55DB&MI_00',
                         'USB\\VID_1A86&PID_55DD&MI_02'):
            bad=device();bad['device_id']=identity
            with self.subTest(identity=identity), self.assertRaises(ValueError):validate_device(bad,0)
        path=r'\\?\USB#VID_1A86&PID_55DB&MI_02#7&2887B016&0&0002#{GUID}'
        d=device();d.update(device_id='USB\\VID_1A86&PID_55DB',device_path=path.lower())
        self.assertEqual(validate_device(d,0)['mi_02_sources'],['device_path'])
        for bad_path in (path.replace('MI_02','MI_00'),path.replace('55DB','55DC'),'OTHER'):
            bad=device();bad['device_path']=bad_path
            with self.subTest(path=bad_path), self.assertRaises(ValueError):validate_device(bad,0)

    def test_snapshot_retains_raw_sdk_fields(self):
        raw=DeviceInfo(iIndex=0,UsbClass=0,FuncType=1,ChipMode=1,
                       CH347IfNum=0,DataUpEndp=6,DataDnEndp=6,UsbSpeedType=1,
                       BulkInEndpMaxSize=512,BulkOutEndpMaxSize=512,FirewareVer=68)
        raw.DeviceID=observed_device()['device_id'].encode()
        d=snapshot(raw)
        self.assertEqual((d['interface'],d['in_endpoint'],d['out_endpoint']),(0,6,6))
        validate_device(d,0,dll_sha256=OBSERVED_DLL_SHA256)

    def test_observed_enumeration_and_capture_share_identity_gate(self):
        class ObservedApi(FakeApi):
            identity={'sha256':OBSERVED_DLL_SHA256}
            def open(self,index):return index==0
            def info(self,index):return observed_device()
        api=ObservedApi(Clock());output=io.StringIO()
        with patch('cymple_bridge.windows_reader.OfficialApi',return_value=api), redirect_stdout(output):
            self.assertEqual(main(['--enumerate','--dll','D:/fake.dll']),0)
        row=json.loads(output.getvalue().splitlines()[1])
        self.assertTrue(row['supported'])
        self.assertFalse(row['usb_descriptor_read'])
        self.assertEqual(row['in_endpoint'],6)
        for valid in (True,False):
            c=Clock();api=ObservedApi(c);events=[]
            if not valid:api.identity={'sha256':'unreviewed'}
            if valid:
                capture(api,0,(0,),.049,lambda **kw:events.append(kw),lambda f:None,c.now,c.pause)
                self.assertTrue(any(e['event']=='DEVICE_IDENTITY' for e in events))
            else:
                with self.assertRaisesRegex(ValueError,'UNREVIEWED'):
                    capture(api,0,(0,),.1,lambda **kw:events.append(kw),lambda f:None,c.now,c.pause)
                self.assertFalse(any(x[0] in ('configure','high','read') for x in api.calls))
                self.assertEqual(api.calls[-1],('close',0))

    def test_capture_gap_fairness_cleanup(self):
        c=Clock();api=FakeApi(c);saved=[]
        stats=capture(api,0,(0,1),.070,lambda **kw:None,saved.append,c.now,c.pause)
        self.assertGreater(len(saved),2)
        reads=[x for x in api.calls if x[0]=='read']
        self.assertEqual([x[1] for x in reads[:4]],[0,1,0,1])
        for eye in (0,1):
            ts=[x[2] for x in reads if x[1]==eye]
            self.assertTrue(all(b-a>=.002-1e-10 for a,b in zip(ts,ts[1:])))
        self.assertEqual(api.calls[-1],('close',0))
        self.assertEqual(api.calls[-2][0],'high')

    def test_failures_and_interrupt_cleanup(self):
        for fail,error in [('read',OSError),('config',OSError),('cancel',KeyboardInterrupt)]:
            c=Clock();api=FakeApi(c,fail)
            with self.assertRaises(error):capture(api,0,(0,),.1,lambda **kw:None,lambda x:None,c.now,c.pause)
            self.assertEqual(api.calls[-1],('close',0))
            self.assertEqual(api.calls[-2][0],'high')

    def test_dll_full_duplex_slot_and_failure(self):
        api=OfficialApi.__new__(OfficialApi)
        def transfer(name,index,cs,length,data):
            self.assertEqual((name,index,cs,length),('CH347SPI_WriteRead',0,0x80,256))
            self.assertEqual(bytes(data),bytes(256))
            data[:]=slot()
        api.checked=transfer
        self.assertEqual(api.read(0,0),slot())
        def failure(*args):
            raise OSError('CH347SPI_WriteRead_FAILED')
        api.checked=failure
        with self.assertRaisesRegex(OSError,'WriteRead_FAILED'):api.read(0,0)

    def test_byteorder_diagnostic_profile_is_narrow_and_explicit(self):
        api=OfficialApi.__new__(OfficialApi)
        api.identity={'sha256':OBSERVED_DLL_SHA256}
        def checked(name,*args):
            if name=='CH347SPI_GetCfg':
                cfg=C.cast(args[1],C.POINTER(SpiConfig)).contents
                cfg.iMode=1;cfg.iClock=4;cfg.iChipSelect=0x80;cfg.iIsAutoDeativeCS=1
        api.checked=checked
        with self.assertRaisesRegex(OSError,'iByteOrder'):api.configure(0,0)
        api.allow_observed_byteorder_readback=True
        api.configure(0,0)
        api.identity={'sha256':'unreviewed'}
        with self.assertRaisesRegex(OSError,'iByteOrder'):api.configure(0,0)

    def test_enumerate_counts_supported_not_only_opened(self):
        for supported,expected in ((False,2),(True,0)):
            class EnumerationApi:
                identity = {}
                def open(self,index):return index==0
                def close(self,index):pass
                def info(self,index):
                    d=device()
                    if not supported:d['device_id']='OTHER'
                    return d
            output=io.StringIO()
            with patch('cymple_bridge.windows_reader.OfficialApi',return_value=EnumerationApi()), redirect_stdout(output):
                self.assertEqual(main(['--enumerate','--dll','D:/fake.dll']),expected)
            summary=json.loads(output.getvalue().splitlines()[-1])
            self.assertEqual(summary['opened_devices'],1)
            self.assertEqual(summary['supported_devices'],int(supported))

    def test_primary_read_survives_release_and_close_failures(self):
        c=Clock();events=[]
        class BrokenCleanup(FakeApi):
            def high(self,index):
                if any(x[0]=='read' for x in self.calls):raise OSError('HIGH_FAILED')
                super().high(index)
            def close(self,index):
                super().close(index)
                raise OSError('CLOSE_FAILED')
        api=BrokenCleanup(c,'read')
        with self.assertRaisesRegex(OSError,'USB_FAILED'):
            capture(api,0,(0,),.1,lambda **kw:events.append(kw),lambda f:None,c.now,c.pause)
        summary=events[-1]
        self.assertEqual(summary['event'],'SUMMARY')
        self.assertEqual(summary['primary_error']['reason'],'USB_FAILED')
        self.assertEqual([e['stage'] for e in summary['cleanup_errors']],['slot_deassert','final_deassert','close'])
        self.assertEqual(api.calls[-1],('close',0))

    def test_close_failure_without_primary_is_failure_with_summary(self):
        c=Clock();events=[]
        class BadClose(FakeApi):
            def close(self,index):raise OSError('CLOSE_FAILED')
        with self.assertRaisesRegex(OSError,'CLEANUP_FAILED'):
            capture(BadClose(c),0,(0,),.001,lambda **kw:events.append(kw),lambda f:None,c.now,c.pause)
        self.assertIsNone(events[-1]['primary_error'])
        self.assertEqual(events[-1]['cleanup_errors'][0]['reason'],'CLOSE_FAILED')

    def test_initialization_failure_has_explicit_limited_cleanup(self):
        c=Clock();api=FakeApi(c,'config');events=[]
        with self.assertRaisesRegex(OSError,'CONFIG_FAILED'):
            capture(api,0,(0,),.1,lambda **kw:events.append(kw),lambda f:None,c.now,c.pause)
        self.assertEqual([x for x in api.calls if x[0]=='configure'],[('configure',0)])
        self.assertEqual(events[-1]['initial_deassert_completed_eyes'],[])
        self.assertEqual(events[-1]['cleanup_scope'],'current_cs_only_no_physical_guarantee')
        self.assertEqual(api.calls[-1],('close',0))

    def test_start_records_operator_confirmation_in_capture_log(self):
        for confirmed in (False,True):
            c=Clock();api=FakeApi(c);api.identity={}
            with tempfile.TemporaryDirectory(dir=ROOT/'hardware_tests/windows_reader') as tmp:
                args=['--read','--eye','both' if confirmed else 'left','--dll','D:/fake.dll','--out',tmp]
                if confirmed:args.append('--confirm-shared-miso-safe')
                with patch('cymple_bridge.windows_reader.OfficialApi',return_value=api), \
                     patch('cymple_bridge.windows_reader.capture',return_value={}), redirect_stdout(io.StringIO()):
                    self.assertEqual(main(args),3)
                log=next(Path(tmp).glob('*/capture.jsonl'))
                start=json.loads(log.read_text().splitlines()[0])
                self.assertEqual(start['confirm_shared_miso_safe'],confirmed)
                self.assertEqual(start['shared_miso_confirmation_kind'],'operator_declaration_not_measurement')

    def test_short_duration_never_starts_slot_before_initial_wait(self):
        c=Clock();api=FakeApi(c)
        capture(api,0,(0,),.049,lambda **kw:None,lambda f:None,c.now,c.pause)
        self.assertFalse(any(x[0]=='read' for x in api.calls))

    def test_switch_configuration_past_deadline_starts_no_read(self):
        c=Clock()
        class SlowSwitch(FakeApi):
            def configure(self,index,eye):
                super().configure(index,eye)
                if len([x for x in self.calls if x[0]=='configure'])>2:c.pause(.2)
        api=SlowSwitch(c)
        capture(api,0,(0,),.1,lambda **kw:None,lambda f:None,c.now,c.pause)
        self.assertFalse(any(x[0]=='read' for x in api.calls))

    def test_cli_default_no_dll_and_read_gates(self):
        with patch('cymple_bridge.windows_reader.OfficialApi',side_effect=AssertionError('DLL touched')):
            self.assertEqual(main([]),0)
            for args in (['--read'],['--read','--eye','both'],['--duration','nan'],['--index','32']):
                with self.assertRaises(SystemExit):main(args)
