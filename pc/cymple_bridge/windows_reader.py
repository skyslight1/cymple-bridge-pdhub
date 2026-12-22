# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded Windows SPI capture. Default dry-run performs no DLL/device access."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import time
from .ch347_windows import OfficialApi, dll_identity, validate_device
from .codec import Reject
from .spi import Assembler

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT/'hardware_tests/windows_reader/out'


def error_record(exc):
    return dict(type=type(exc).__name__, reason=str(exc))


class CleanupFailure(OSError):
    """Cleanup failed without a preceding operation error; never report success."""


def capture(api, index, eyes, duration, emit, save, clock=time.monotonic, pause=time.sleep):
    stats = Counter()
    primary_error = None
    cleanup_errors = []

    def cleanup(stage, operation):
        try:
            operation()
        except BaseException as exc:
            cleanup_errors.append(dict(stage=stage, **error_record(exc)))
            return exc
        return None

    assemblers = {e:Assembler(e,emit) for e in eyes}
    opened = False
    configured = False
    selected = None
    initialized_high = []
    last_high = {e:float('-inf') for e in eyes}
    errors = {e:0 for e in eyes}
    retry = {e:0.0 for e in eyes}
    deadline = clock()+duration
    try:
        opened = api.open(index)
        if not opened:
            raise OSError('DEVICE_OPEN_FAILED')
        d = api.info(index)
        emit(event='DEVICE', **d)
        identity = validate_device(d,index,dll_sha256=api.identity.get('sha256'))
        emit(event='DEVICE_IDENTITY', **identity)
        # Initialize/deassert each CS independently via the unambiguous official
        # ChangeCS API. SetChipSelect is deliberately avoided: official demo,
        # Chinese header and English manual disagree about physical semantics.
        for eye in (0,1):
            selected = eye
            configured = True  # cleanup even if Init/GetCfg fails halfway
            api.configure(index,eye)
            api.high(index)
            initialized_high.append(eye)
        selected = 1
        # Duration includes initialization. Never shorten the initial 50ms wait:
        # if the remaining budget cannot hold it, finish without issuing a slot.
        if deadline-clock() >= .050:
            pause(.050)
        else:
            pause(max(0,deadline-clock()))
        while clock() < deadline:
            for eye in eyes:
                now = clock()
                assemblers[eye].expire(now)
                if now >= deadline:
                    break
                if now < retry[eye]:
                    continue
                wait = getattr(api,'min_cs_gap_s',.002)-(now-last_high[eye])
                if wait > 0:
                    pause(min(wait,max(0,deadline-clock())))
                if clock() >= deadline:
                    break
                if selected != eye:
                    # Previous CS is already high. Re-init also verifies readback.
                    selected = eye  # actual selected CS is uncertain if Init fails
                    api.configure(index,eye)
                if clock() >= deadline:
                    break
                try:
                    try:
                        raw = api.read(index,eye)
                    except BaseException:
                        # Preserve read/cancellation as primary even if release fails.
                        cleanup('slot_deassert', lambda: api.high(index))
                        raise
                    else:
                        release_error = cleanup('slot_deassert', lambda: api.high(index))
                        if release_error is not None:
                            raise release_error
                        last_high[eye] = clock()
                    stats['slots_'+str(eye)] += 1
                    frame = assemblers[eye].accept(raw,clock())
                    if frame:
                        save(frame)
                        stats['frames_'+str(eye)] += 1
                    errors[eye] = 0
                except Reject as exc:
                    reason = str(exc)
                    stats[reason+'_'+str(eye)] += 1
                    errors[eye] += 1
                    retry[eye] = clock()+min(.250,.010*2**min(errors[eye]-1,5))
                    emit(event='SLOT_REJECT',eye=eye,reason=reason,backoff_ms=round((retry[eye]-clock())*1000))
                # DLL I/O/config/CS failures are fatal: response state is unknown.
            due = min(retry[e] for e in eyes)
            if due > clock():
                pause(min(due-clock(),max(0,deadline-clock())))
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        # Do not reinitialize an unvisited CS after an Init/I/O failure: the
        # controller state is unknown. Only attempt current-CS release and close.
        if opened and configured:
            cleanup('final_deassert', lambda: api.high(index))
        if opened:
            cleanup('close', lambda: api.close(index))
        summary = dict(event='SUMMARY',counts=dict(stats),
                       eyes={str(e):dict(a.stats) for e,a in assemblers.items()},
                       hardware_test='REAL_READ_REQUESTED',
                       primary_error=error_record(primary_error) if primary_error else None,
                       cleanup_errors=cleanup_errors,
                       initial_deassert_completed_eyes=initialized_high,
                       cleanup_scope='current_cs_only_no_physical_guarantee',
                       last_selected_eye=selected)
        summary_error = cleanup('summary_emit', lambda: emit(**summary))
        if summary_error is not None and primary_error is not None:
            primary_error.add_note('SUMMARY_EMIT_FAILED: '+str(summary_error))
        if primary_error is None and cleanup_errors:
            raise CleanupFailure('CLEANUP_FAILED '+json.dumps(cleanup_errors,sort_keys=True))
    return stats


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--read',action='store_true',help='explicitly initialize SPI and read hardware')
    mode.add_argument('--enumerate',action='store_true',help='open/query/close SDK indexes; sends no SPI commands')
    mode.add_argument('--dry-run',action='store_true',help='inspect parameters and optionally PE bytes only (default)')
    p.add_argument('--dll',type=Path,help='absolute external official CH347 DLL path; never bundled')
    p.add_argument('--index',type=int,default=0)
    p.add_argument('--eye',choices=('left','right','both'))
    p.add_argument('--confirm-shared-miso-safe',action='store_true',help='operator has electrically verified shared MISO before both')
    p.add_argument('--duration',type=float,default=10.0,help='bounded seconds, 0 < duration <= 3600')
    p.add_argument('--allow-observed-byteorder-readback',action='store_true',help='experimental: permit reviewed DLL MSB request with zero GetCfg byte-order readback; CRC remains mandatory')
    p.add_argument('--out',type=Path,default=DEFAULT_OUT)
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if not 0 <= args.index < 32:
        p.error('index must be 0..31 (SDK index, never COM number)')
    if not math.isfinite(args.duration) or not 0 < args.duration <= 3600:
        p.error('duration must be finite and 0 < duration <= 3600')
    if args.read and not args.eye:
        p.error('--read requires --eye left/right/both')
    if args.read and args.eye == 'both' and not args.confirm_shared_miso_safe:
        p.error('--eye both requires --confirm-shared-miso-safe after electrical verification')
    if (args.read or args.enumerate) and not args.dll:
        p.error('--dll must name an external official DLL')
    if args.dll and not args.dll.is_absolute():
        p.error('--dll must be absolute')
    def stdout(**record):
        print(json.dumps(record,sort_keys=True),flush=True)
    if not args.read and not args.enumerate:
        stdout(event='DRY_RUN',hardware_access=False,mode=1,clock_hz=3750000,slot_bytes=256,min_same_cs_gap_us=2000,
               index=args.index,eye=args.eye,out=str(args.out),dll=dll_identity(args.dll) if args.dll else None)
        return 0
    api = OfficialApi(args.dll)
    api.allow_observed_byteorder_readback = args.allow_observed_byteorder_readback
    stdout(event='DLL_IDENTITY',**api.identity)
    if args.enumerate:
        opened_count = supported_count = 0
        for index in range(32):
            if not api.open(index):
                continue
            try:
                d = api.info(index)
                try:
                    d.update(validate_device(d,index,dll_sha256=api.identity.get('sha256')))
                    d['supported'] = True
                    supported_count += 1
                except ValueError as exc:
                    d.update(supported=False,reason=str(exc))
                stdout(event='ENUMERATED',**d)
                opened_count += 1
            finally:
                api.close(index)
        stdout(event='ENUMERATION_COMPLETE',opened_devices=opened_count,
               supported_devices=supported_count,spi_commands=False)
        return 0 if supported_count else 2
    out = args.out.resolve()
    # A unique capture directory prevents overwriting earlier hardware evidence.
    run = out/(time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns()))
    run.mkdir(parents=True)
    with (run/'capture.jsonl').open('x',encoding='utf-8') as log:
        def emit(**record):
            record['monotonic_s'] = time.monotonic()
            line = json.dumps(record,sort_keys=True)
            log.write(line+'\n')
            log.flush()
            print(line,flush=True)
        def save(frame):
            jpeg = frame.pop('jpeg')
            name = f"eye{frame['eye']}-boot{frame['boot_id']:016x}-frame{frame['frame_id']}.jpg"
            with (run/name).open('xb') as f:
                f.write(jpeg)
            emit(event='JPEG_SAVED',**frame,path=str(run/name),size=len(jpeg),sha256=hashlib.sha256(jpeg).hexdigest(),
                 validation='slot_crc+frame_crc+JPEG_SOI_EOI',image_decode_verified=False)
        try:
            emit(event='START',duration_s=args.duration,eyes=args.eye,index=args.index,
                 byteorder_readback_profile='EXPERIMENTAL_REQUEST_MSB_READBACK_ZERO' if args.allow_observed_byteorder_readback else 'STRICT',
                 confirm_shared_miso_safe=args.confirm_shared_miso_safe,
                 shared_miso_confirmation_kind='operator_declaration_not_measurement',
                 duration_scope='includes_initialization_soft_deadline',**api.identity)
            stats = capture(api,args.index,{'left':(0,), 'right':(1,), 'both':(0,1)}[args.eye],args.duration,emit,save)
            return 0 if sum(v for k,v in stats.items() if k.startswith('frames_')) else 3
        except KeyboardInterrupt:
            emit(event='CANCELLED')
            return 130
        except (OSError,ValueError) as exc:
            emit(event='FATAL',reason=str(exc))
            return 1
