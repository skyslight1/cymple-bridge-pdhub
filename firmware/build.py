# SPDX-License-Identifier: GPL-3.0-or-later
"""Pinned Arduino build, never uploads. Standard library only."""
import argparse, hashlib, json, os, pathlib, shutil, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent
CLI_ENV = os.environ.get('ARDUINO_CLI')
CLI = pathlib.Path(CLI_ENV) if CLI_ENV else pathlib.Path(shutil.which('arduino-cli') or 'arduino-cli')
CONFIG_ENV = os.environ.get('ARDUINO_CLI_CONFIG', '')
CONFIG = pathlib.Path(CONFIG_ENV) if CONFIG_ENV else None
CACHE_ROOT = pathlib.Path(os.environ.get('FIRMWARE_BUILD_CACHE', str(ROOT / '.build_cache')))
FQBN = 'esp32:esp32:esp32cam:FlashMode=dio,FlashFreq=40,PartitionScheme=min_spiffs'
CAM_CPU_FREQ_DEFAULT = os.environ.get('CAM_CPU_FREQ', '160')
CAM_ESPNOW_TX_POWER_QDBM_DEFAULT = int(os.environ.get('CAM_ESPNOW_TX_POWER_QDBM', '80'))  # 80 = 20 dBm max (stock S3 antenna safe)
CAM_WIFI_TX_POWER_QDBM_DEFAULT = int(os.environ.get('CAM_WIFI_TX_POWER_QDBM', '56'))      # 56 = 14.0 dBm
DONGLE_CPU_FREQ_DEFAULT = os.environ.get('DONGLE_CPU_FREQ', '80')
DONGLE_TX_POWER_QDBM_DEFAULT = int(os.environ.get('DONGLE_TX_POWER_QDBM', '34'))  # 34 = 8.5 dBm (40 = 10 dBm)
DONGLE_CDC_TX_BUFSIZE_DEFAULT = int(os.environ.get('DONGLE_CDC_TX_BUFSIZE', '2048'))  # 2048 B TinyUSB TX FIFO (stock=64)
ESPNOW_CHANNEL_DEFAULT = int(os.environ.get('ESPNOW_DIRECT_CHANNEL', '6'))  # Ch 6 avoids S3 native USB ch 1-5 noise
ESPNOW_MAX_FPS_DEFAULT = int(os.environ.get('ESPNOW_MAX_FPS', '0'))  # 0=unlimited (verified 45.6/45.7 FPS w/ 2048B FIFO)


def cam_fqbn(cpu_freq='160'):
    return f'esp32:esp32:esp32cam:CPUFreq={cpu_freq},FlashMode=dio,FlashFreq=40,PartitionScheme=min_spiffs'


def dongle_fqbn(cpu_freq='80'):
    return (
        'esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=cdc,FlashMode=dio,'
        f'FlashSize=4M,PSRAM=disabled,PartitionScheme=min_spiffs,CPUFreq={cpu_freq}'
    )


DONGLE_FQBN = dongle_fqbn(DONGLE_CPU_FREQ_DEFAULT)


def config_args():
    return ['--config-file', str(CONFIG)] if CONFIG and CONFIG.exists() else []


def run(argv, log):
    command = 'COMMAND ' + json.dumps([str(x) for x in argv])
    print(command, flush=True)
    with log.open('w', encoding='utf-8') as stream:
        stream.write(command + '\n'); stream.flush()
        process = subprocess.Popen([str(x) for x in argv], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
        for line in process.stdout:
            print(line, end='', flush=True); stream.write(line); stream.flush()
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, argv)


def build_dongle(common_flag, source_hash_fn, cpu_freq='80', tx_power_qdbm=34, force_11b=False, espnow_channel=6, cdc_tx_bufsize=2048):
    fqbn = dongle_fqbn(cpu_freq)
    extra_flags = f'{common_flag} -DDONGLE_TX_POWER_QDBM={int(tx_power_qdbm)} -DESPNOW_DIRECT_CHANNEL_NUM={int(espnow_channel)} -DDONGLE_CDC_TX_BUFSIZE={int(cdc_tx_bufsize)}'
    if force_11b:
        extra_flags += ' -DDONGLE_WIFI_FORCE_11B=1'
    build = CACHE_ROOT / 'release' / 'dongle_s3'
    out = ROOT / 'out/release/dongle_s3'; out.mkdir(parents=True, exist_ok=True)
    argv = [CLI, 'compile', '--fqbn', fqbn, *config_args(), '--build-path', build, '--output-dir', out, '--build-property', 'compiler.cpp.extra_flags=' + extra_flags]
    if int(cdc_tx_bufsize) > 64:
        argv += ['--build-property', 'compiler.c.elf.extra_flags=-Wl,--wrap=tu_edpt_stream_init']
    argv += [ROOT / 'dongle_s3']
    run(argv, out / 'build.log')
    artifacts = {p.name: {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in out.iterdir() if p.suffix in ('.bin', '.elf', '.map')}
    if not any(n.endswith('.ino.bin') for n in artifacts):
        raise SystemExit('FAIL missing dongle application binary')
    manifest = {
        'schema': 'cymple-dongle-s3-build-v1', 'target': 'dongle_s3', 'core': '3.3.12', 'idf': '5.5.5', 'fqbn': fqbn,
        'usb': {'mode': 'USB-OTG TinyUSB CDC', 'vid': '0x303A', 'cdc_tx_bufsize': int(cdc_tx_bufsize), 'wrap_tu_edpt_stream_init': int(cdc_tx_bufsize) > 64},
        's3_supermini_tuning': {
            'psram': 'disabled',
            'cpu_freq_mhz': int(cpu_freq),
            'max_tx_power_qdbm': int(tx_power_qdbm),
            'max_tx_power_dbm': int(tx_power_qdbm) * 0.25,
            'wifi_country': 'CN (ch 1-13, manual)',
            'wifi_force_11b': bool(force_11b),
            'nvs_flash_init': 'explicit with erase recovery',
            'onboard_led_gpio48': 'off (rgbLedWrite 0,0,0 + rmtDeinit + LOW)',
        },
        'espnow': {'channel': int(espnow_channel), 'max_payload': 1404, 'usb_video_magic': 'CYU2', 'usb_stats_magic': 'CYS2'},
        'argv': [str(x) for x in argv], 'artifacts': artifacts, 'source_sha256': source_hash_fn(), 'device_execution': 'NOT_RUN',
    }
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print('BUILT dongle_s3 release artifacts', len(artifacts), f'ch={espnow_channel} cpu={cpu_freq}MHz tx={tx_power_qdbm*0.25:.2f}dBm cdc_tx={cdc_tx_bufsize}B', 'device execution NOT_RUN', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--eye', choices=['left', 'right', 'all', 'none'], default=None)
    ap.add_argument('--codec-selftest', action='store_true')
    ap.add_argument('--dongle', action='store_true')
    ap.add_argument('--espnow-channel', type=int, choices=range(1, 14), default=ESPNOW_CHANNEL_DEFAULT,
                    help='ESP-NOW channel shared by left/right/dongle_s3 (default 6)')
    ap.add_argument('--espnow-max-fps', type=int, default=ESPNOW_MAX_FPS_DEFAULT,
                    help='Per-eye ESP-NOW max FPS cap (default 0=unlimited; e.g. 30 for lower heat)')
    ap.add_argument('--cam-cpu-freq', choices=['80', '160', '240'], default=CAM_CPU_FREQ_DEFAULT,
                    help='ESP32-CAM CPU frequency in MHz (default 160; verified 46 FPS w/ lower heat)')
    ap.add_argument('--cam-espnow-tx-power-qdbm', type=int, default=CAM_ESPNOW_TX_POWER_QDBM_DEFAULT,
                    help='ESP32-CAM ESP-NOW TX power in 0.25 dBm units (default 80 = 20 dBm; lower to 44 after S3 antenna mod)')
    ap.add_argument('--cam-wifi-tx-power-qdbm', type=int, default=CAM_WIFI_TX_POWER_QDBM_DEFAULT,
                    help='ESP32-CAM Wi-Fi UDP TX power in 0.25 dBm units (default 56 = 14.0 dBm)')
    ap.add_argument('--dongle-cpu-freq', choices=['80', '160', '240'], default=DONGLE_CPU_FREQ_DEFAULT)
    ap.add_argument('--dongle-tx-power-qdbm', type=int, default=DONGLE_TX_POWER_QDBM_DEFAULT,
                    help='0.25 dBm units (default 34 = 8.5 dBm; 40 = 10 dBm; 80 = 20 dBm)')
    ap.add_argument('--dongle-cdc-tx-bufsize', type=int, default=DONGLE_CDC_TX_BUFSIZE_DEFAULT,
                    help='TinyUSB CDC TX FIFO size in bytes (default 2048; stock precompiled=64)')
    ap.add_argument('--dongle-force-11b', action='store_true',
                    help='NOT for normal eye video (drops 11G 12M/6M frames); bench test only')
    a = ap.parse_args()
    if a.eye is None:
        a.eye = 'none' if a.dongle else 'all'
    cores = json.loads(subprocess.check_output([str(CLI), 'core', 'list', *config_args(), '--format', 'json'], cwd=ROOT))
    platforms = cores.get('platforms', [])
    if not any(p.get('id') == 'esp32:esp32' and p.get('installed_version') == '3.3.12' for p in platforms):
        raise SystemExit('FAIL: require installed esp32:esp32 3.3.12 (set ARDUINO_CLI / ARDUINO_CLI_CONFIG if needed)')

    def collect_sources():
        return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.rglob('*')) if p.is_file() and not set(p.relative_to(ROOT).parts) & {'out', '.build_cache', '__pycache__'}}

    variant = 'codec-selftest' if a.codec_selftest else 'release'
    eye_fqbn = cam_fqbn(a.cam_cpu_freq)
    eyes = [] if a.eye == 'none' else (['left', 'right'] if a.eye == 'all' else [a.eye])
    for eye in eyes:
        build = CACHE_ROOT / variant / eye
        out = ROOT / 'out' / variant / eye; out.mkdir(parents=True, exist_ok=True)
        flags = (
            '-I' + ROOT.joinpath('common').as_posix() +
            f' -DESPNOW_DIRECT_CHANNEL_NUM={int(a.espnow_channel)}'
            f' -DESPNOW_MAX_FPS_VAL={int(a.espnow_max_fps)}'
            f' -DCAM_ESPNOW_TX_POWER_QDBM={int(a.cam_espnow_tx_power_qdbm)}'
            f' -DCAM_WIFI_TX_POWER_QDBM={int(a.cam_wifi_tx_power_qdbm)}' +
            (' -DBRIDGE_CODEC_SELFTEST=1' if a.codec_selftest else '')
        )
        fixture = ROOT.parent / 'protocol_tests/vectors/golden-v1.json'
        fixture_hash = None
        if a.codec_selftest:
            fixture_hash = hashlib.sha256(fixture.read_bytes()).hexdigest()
            vectors = json.loads(fixture.read_text(encoding='utf-8'))
            lines = ['#pragma once', '#include "spi_slots.hpp"', 'namespace bridge {']
            count = 0
            for packet in vectors['packets']:
                if packet['codec'] != 'spi' or packet['expected_error'] is not None:
                    continue
                b = bytes.fromhex(packet['wire_hex'])
                def u(at, n): return int.from_bytes(b[at:at + n], 'little')
                n = u(10, 2)
                lines += ['constexpr bool fixture%d(){' % count, 'constexpr uint8_t expected[256]={' + ','.join(str(x) for x in b) + '};', 'uint8_t out[256]={}; Fields f;']
                for key, at, size in [('eye', 6, 1), ('seq', 12, 4), ('boot', 16, 8), ('frame', 24, 4), ('total', 28, 4), ('offset', 32, 4), ('capture', 40, 8), ('jpegCrc', 48, 4), ('drops', 52, 4), ('status', 56, 2)]:
                    lines.append('f.%s=%dULL;' % (key, u(at, size)))
                lines += ['encode(out,f,expected+64,%d);' % n, 'for(unsigned i=0;i<256;++i)if(out[i]!=expected[i])return false;return true;}', 'static_assert(fixture%d(),"public fixture %s");' % (count, packet['id'])]
                count += 1
            lines += ['}']
            generated = out / 'fixture_asserts.hpp'; generated.write_text('\n'.join(lines), encoding='utf-8')
            flags += ' -include ' + generated.as_posix()
            print('PUBLIC_FIXTURE_COMPILE_ASSERTS', count, 'sha256', fixture_hash, flush=True)
        argv = [CLI, 'compile', '--fqbn', eye_fqbn, *config_args(), '--build-path', build, '--output-dir', out, '--build-property', 'compiler.cpp.extra_flags=' + flags, ROOT / eye]
        run(argv, out / 'build.log')
        artifacts = {p.name: {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in out.iterdir() if p.suffix in ('.bin', '.elf', '.map')}
        if not any(n.endswith('.ino.bin') for n in artifacts):
            raise SystemExit('FAIL missing application binary')
        source = collect_sources()
        manifest = {
            'schema': 'cymple-firmware-build-v1', 'eye': eye, 'eye_id': 0 if eye == 'left' else 1, 'core': '3.3.12', 'idf': '5.5.5', 'fqbn': eye_fqbn, 'variant': variant,
            'thermal_rf': {'cpu_freq_mhz': int(a.cam_cpu_freq), 'espnow_tx_power_qdbm': int(a.cam_espnow_tx_power_qdbm), 'espnow_tx_power_dbm': int(a.cam_espnow_tx_power_qdbm) * 0.25, 'wifi_tx_power_qdbm': int(a.cam_wifi_tx_power_qdbm), 'wifi_tx_power_dbm': int(a.cam_wifi_tx_power_qdbm) * 0.25},
            'spi': {'host': 'SPI2', 'mode': 1, 'slot_bytes': 256, 'sck': 14, 'mosi': 13, 'miso': 12, 'cs': 15, 'queue_depth': 2},
            'camera': {'format': 'JPEG', 'size': 'QVGA', 'quality': 7, 'fb_count': 3, 'grab': 'LATEST', 'xclk_hz': 20000000, 'core': 1},
            'argv': [str(x) for x in argv], 'artifacts': artifacts, 'source_sha256': source, 'device_execution': 'NOT_RUN',
            'transport': {'policy': 'spi_valid_transaction_priority', 'fallback_after_ms': 3000, 'espnow_direct': {'channel': int(a.espnow_channel), 'max_fps_per_eye': int(a.espnow_max_fps), 'probe_ms': 2500, 'dongle_timeout_ms': 4000, 'max_payload': 1388}, 'wifi': 'Cymple UDP V2 (lwIP socket)', 'heartbeat_port': 23302, 'image_port': 23303, 'payload_bytes': 1388, 'udp_pacing_us': [120, 800], 'provisioning': 'local AP and NVS'},
            'ota': {'partition_scheme': 'min_spiffs', 'ota_slot_bytes': 1966080, 'web_ota': '/ota', 'arduino_ota_port': 3232, 'mdns': f'cymple-{eye}.local', 'mgmt_task_core': 1},
            'sync': {'wire_gpio': 2, 'priority': 'wire_then_espnow', 'vts_pll': True, 'espnow_div': 4},
            'golden_compile_assert': a.codec_selftest, 'public_fixture_sha256': fixture_hash,
        }
        (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        print('BUILT', eye, variant, 'artifacts', len(artifacts), 'device execution NOT_RUN', flush=True)
    if a.dongle:
        build_dongle(
            '-I' + ROOT.joinpath('common').as_posix(),
            collect_sources,
            cpu_freq=a.dongle_cpu_freq,
            tx_power_qdbm=a.dongle_tx_power_qdbm,
            force_11b=a.dongle_force_11b,
            espnow_channel=a.espnow_channel,
            cdc_tx_bufsize=a.dongle_cdc_tx_bufsize,
        )


if __name__ == '__main__':
    main()
