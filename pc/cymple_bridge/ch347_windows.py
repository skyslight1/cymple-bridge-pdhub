# SPDX-License-Identifier: GPL-3.0-or-later
"""WCH CH347DLL V1.5 bindings. No DLL load or device access at import."""
import ctypes as C
import hashlib
from pathlib import Path
import re
import struct

U8, U16, U32, BOOL = C.c_uint8, C.c_uint16, C.c_uint32, C.c_int32


class SpiConfig(C.LittleEndianStructure):
    _pack_ = 1
    _fields_ = [('iMode',U8),('iClock',U8),('iByteOrder',U8),
                ('iSpiWriteReadInterval',U16),('iSpiOutDefaultData',U8),
                ('iChipSelect',U32),('CS1Polarity',U8),('CS2Polarity',U8),
                ('iIsAutoDeativeCS',U16),('iActiveDelay',U16),('iDelayDeactive',U32)]


class DeviceInfo(C.LittleEndianStructure):
    _pack_ = 1
    _fields_ = [('iIndex',U8),('DevicePath',U8*260),('UsbClass',U8),('FuncType',U8),
                ('DeviceID',C.c_char*64),('ChipMode',U8),('DevHandle',C.c_void_p),
                ('BulkOutEndpMaxSize',U16),('BulkInEndpMaxSize',U16),('UsbSpeedType',U8),
                ('CH347IfNum',U8),('DataUpEndp',U8),('DataDnEndp',U8),
                ('ProductString',C.c_char*64),('ManufacturerString',C.c_char*64),
                ('WriteTimeout',U32),('ReadTimeout',U32),('FuncDescStr',C.c_char*64),('FirewareVer',U8)]


def dll_identity(path):
    path = Path(path).resolve(strict=True)
    b = path.read_bytes()
    if b[:2] != b'MZ' or len(b) < 64:
        raise ValueError('DLL_NOT_PE')
    pe = struct.unpack_from('<I', b, 60)[0]
    if b[pe:pe+4] != b'PE\0\0':
        raise ValueError('DLL_NOT_PE')
    machine = struct.unpack_from('<H', b, pe+4)[0]
    expected = 0x8664 if C.sizeof(C.c_void_p) == 8 else 0x14c
    if machine != expected:
        raise ValueError(f'DLL_ARCH_MISMATCH machine={machine:#x} python_bits={C.sizeof(C.c_void_p)*8}')
    digest = hashlib.sha256(b).hexdigest()
    # Pin this reviewed V1.5 package: structure layouts vary between SDK releases.
    reviewed = {
        0x8664: {'d08c1ccd0146376a55602d9f2038dabc39c36af95cf7a36f11b17d42f8420388',
                 '0a0b757f774a2c456d33985957c26be41229da84fa7882cf661073e96e215a54'},
        0x14c: {'7c9f762a5f379928ed99da8f2fe4c6128139a8331ce8d89a6f0e98317401a407',
                '9461b586890d0b75255ac2dfa3046aba31869ed5c702860af77cf86fa4ae6dc4'},
    }
    if digest not in reviewed[machine]:
        raise ValueError('DLL_VERSION_NOT_REVIEWED sha256='+digest)
    return dict(path=str(path), machine=hex(machine), sha256=digest,
                python_bits=C.sizeof(C.c_void_p)*8, spi_size=C.sizeof(SpiConfig), device_size=C.sizeof(DeviceInfo), calling_convention='WINAPI/stdcall (Windows x64 unified ABI)')


def snapshot(d):
    text = lambda v: bytes(v).split(b'\0',1)[0].decode('utf-8',errors='replace')
    return dict(index=d.iIndex, device_id=text(d.DeviceID), device_path=text(d.DevicePath),
                usb_class=d.UsbClass, function=d.FuncType, chip_mode=d.ChipMode,
                interface=d.CH347IfNum, in_endpoint=d.DataUpEndp, out_endpoint=d.DataDnEndp,
                speed=d.UsbSpeedType, firmware=d.FirewareVer,
                bulk_in_max=d.BulkInEndpMaxSize, bulk_out_max=d.BulkOutEndpMaxSize)


# Only this DLL has a supplied real enumeration with the undocumented 0/6/6
# representation. Do not infer that CH347IfNum is an index or mask endpoint bits.
OBSERVED_DLL_SHA256 = '0a0b757f774a2c456d33985957c26be41229da84fa7882cf661073e96e215a54'
_USB_ID = re.compile(
    r'(?:USB\\|\\\\\?\\USB#)VID_([0-9A-F]{4})&PID_([0-9A-F]{4})'
    r'(?:&REV_[0-9A-F]{4})?(?:&MI_([0-9A-F]{2}))?(?:[#\\].*)?', re.I)


def _usb_identity(value):
    match = _USB_ID.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError('DEVICE_IDENTITY_MALFORMED')
    vid, pid, mi = match.groups()
    return vid.upper(), pid.upper(), mi.upper() if mi else None


def validate_device(d, index, *, dll_sha256=None):
    """Return an explicit SDK identity profile; never claim descriptor readback.

    UsbClass is WCH's driver category, not USB bInterfaceClass. Raw SDK fields
    remain untouched. See hardware_tests/windows_reader/identity_review.md.
    """
    if d['index'] != index:
        raise ValueError('DEVICE_INDEX_MISMATCH')
    identities = [('device_id', _usb_identity(d.get('device_id')))]
    # Some SDKs supply MI only in DevicePath. If a path is present it must also
    # parse and agree; an unrelated/malformed path cannot be silently ignored.
    if d.get('device_path'):
        identities.append(('device_path', _usb_identity(d['device_path'])))
    if any(identity[:2] != ('1A86', '55DB') for _, identity in identities):
        raise ValueError('DEVICE_ID_UNSUPPORTED_OR_CONFLICT')
    if any(identity[2] not in (None, '02') for _, identity in identities):
        raise ValueError('DEVICE_MI_CONFLICT')
    sources = [source for source, identity in identities if identity[2] == '02']
    if not sources:
        raise ValueError('DEVICE_MI_02_REQUIRED')
    if (d['usb_class'], d['function'], d['chip_mode']) != (0, 1, 1):
        raise ValueError('DEVICE_MODE_OR_FUNCTION_UNSUPPORTED')
    # This reader supports HS 512-byte bulk only, not arbitrary nonzero sizes.
    if (d['speed'], d['bulk_in_max'], d['bulk_out_max']) != (1, 512, 512):
        raise ValueError('DEVICE_SPEED_OR_ENDPOINT_SIZE_UNSUPPORTED')
    raw = (d['interface'], d['in_endpoint'], d['out_endpoint'])
    if raw == (2, 0x86, 0x06):
        profile = 'wch-v1.5-documented-mode1-mi02'
        semantics = 'header_interface_number_and_endpoint_addresses_not_descriptor_verified'
    elif raw == (0, 6, 6):
        if dll_sha256 != OBSERVED_DLL_SHA256 or d['firmware'] != 68:
            raise ValueError('DEVICE_OBSERVED_PROFILE_DLL_OR_FIRMWARE_UNREVIEWED')
        profile = 'wch-win1x-a64-fw44-observed-mode1-mi02'
        semantics = 'sdk_interface_and_endpoint_semantics_unknown_observed_tuple_only'
    else:
        raise ValueError('DEVICE_SDK_FIELDS_UNREVIEWED')
    return dict(identity_profile=profile, identity_evidence='sdk_get_device_info',
                mi_02_sources=sources, sdk_field_semantics=semantics,
                usb_descriptor_read=False)


class OfficialApi:
    def __init__(self, path):
        self.identity = dll_identity(path)
        if not hasattr(C, 'WinDLL'):
            raise OSError('WINDOWS_REQUIRED')
        # Explicit path and secure default DLL search. No PATH/current-directory search.
        self.lib = C.WinDLL(self.identity['path'], use_last_error=True, winmode=0x1100)
        signatures = {
            'CH347OpenDevice':(C.c_void_p,[U32]),
            'CH347CloseDevice':(BOOL,[U32]),
            'CH347GetDeviceInfor':(BOOL,[U32,C.POINTER(DeviceInfo)]),
            'CH347SetTimeout':(BOOL,[U32,U32,U32]),
            'CH347SPI_SetFrequency':(BOOL,[U32,U32]),
            'CH347SPI_Init':(BOOL,[U32,C.POINTER(SpiConfig)]),
            'CH347SPI_GetCfg':(BOOL,[U32,C.POINTER(SpiConfig)]),
            'CH347SPI_ChangeCS':(BOOL,[U32,U8]),
            'CH347SPI_Read':(BOOL,[U32,U32,U32,C.POINTER(U32),C.c_void_p]),
            'CH347SPI_WriteRead':(BOOL,[U32,U32,U32,C.c_void_p]),
        }
        for name,(result,args) in signatures.items():
            f = getattr(self.lib,name)
            f.restype, f.argtypes = result,args

    def checked(self, name, *args):
        if not getattr(self.lib,name)(*args):
            raise OSError(f'{name}_FAILED winerror={C.get_last_error()}')

    def open(self, index):
        h = self.lib.CH347OpenDevice(index)
        return h not in (None, C.c_void_p(-1).value)

    def close(self, index):
        self.checked('CH347CloseDevice',index)

    def info(self, index):
        d = DeviceInfo()
        self.checked('CH347GetDeviceInfor',index,C.byref(d))
        return snapshot(d)

    def configure(self, index, eye):
        self.checked('CH347SetTimeout',index,1000,1000)
        cfg = SpiConfig(iMode=1,iClock=getattr(self,'clock_index',4),iByteOrder=1,iChipSelect=0x80|eye,iIsAutoDeativeCS=1,iActiveDelay=getattr(self,'active_delay_us',0))
        self.checked('CH347SPI_SetFrequency',index,getattr(self,'frequency_hz',0))
        self.checked('CH347SPI_Init',index,C.byref(cfg))
        self.high(index)
        actual = SpiConfig()
        self.checked('CH347SPI_GetCfg',index,C.byref(actual))
        for name in ('iMode','iClock','iByteOrder','iSpiOutDefaultData','iChipSelect','CS1Polarity','CS2Polarity','iIsAutoDeativeCS'):
            if getattr(actual,name) != getattr(cfg,name):
                observed_byteorder = (
                    name == 'iByteOrder' and actual.iByteOrder == 0 and cfg.iByteOrder == 1
                    and getattr(self, 'allow_observed_byteorder_readback', False)
                    and self.identity['sha256'] == OBSERVED_DLL_SHA256
                )
                if observed_byteorder:
                    continue
                raise OSError('SPI_CONFIG_READBACK_MISMATCH '+name)

    def high(self, index):
        # Official ChangeCS 0 = deassert the CS selected by SPI_Init.
        self.checked('CH347SPI_ChangeCS',index,0)

    def read(self, index, eye):
        # The DLL pure-read path produces zero-bit slave completions on the
        # tested module. A full-duplex slot clocks exactly the requested bytes.
        data = (U8*256)()
        self.checked('CH347SPI_WriteRead',index,0x80|eye,256,data)
        return bytes(data)
