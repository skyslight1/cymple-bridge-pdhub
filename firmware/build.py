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
DONGLE_FQBN = 'esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=cdc,FlashMode=dio,FlashSize=4M,PSRAM=disabled,PartitionScheme=min_spiffs,CPUFreq=240'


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


def build_dongle(common_flag, source_hash_fn):
    build = CACHE_ROOT / 'release' / 'dongle_s3'
    out = ROOT / 'out/release/dongle_s3'; out.mkdir(parents=True, exist_ok=True)
    argv = [CLI, 'compile', '--fqbn', DONGLE_FQBN, *config_args(), '--build-path', build, '--output-dir', out, '--build-property', 'compiler.cpp.extra_flags=' + common_flag, ROOT / 'dongle_s3']
    run(argv, out / 'build.log')
    artifacts = {p.name: {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in out.iterdir() if p.suffix in ('.bin', '.elf', '.map')}
    if not any(n.endswith('.ino.bin') for n in artifacts):
        raise SystemExit('FAIL missing dongle application binary')
    manifest = {
        'schema': 'cymple-dongle-s3-build-v1', 'target': 'dongle_s3', 'core': '3.3.12', 'idf': '5.5.5', 'fqbn': DONGLE_FQBN,
        'usb': {'mode': 'USB-OTG TinyUSB CDC', 'vid': '0x303A'},
        'espnow': {'channel': 1, 'max_payload': 1404, 'usb_video_magic': 'CYU2', 'usb_stats_magic': 'CYS2'},
        'argv': [str(x) for x in argv], 'artifacts': artifacts, 'source_sha256': source_hash_fn(), 'device_execution': 'NOT_RUN',
    }
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print('BUILT dongle_s3 release artifacts', len(artifacts), 'device execution NOT_RUN', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--eye', choices=['left', 'right', 'all', 'none'], default=None)
    ap.add_argument('--codec-selftest', action='store_true')
    ap.add_argument('--dongle', action='store_true')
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
    eyes = [] if a.eye == 'none' else (['left', 'right'] if a.eye == 'all' else [a.eye])
    for eye in eyes:
        build = CACHE_ROOT / variant / eye
        out = ROOT / 'out' / variant / eye; out.mkdir(parents=True, exist_ok=True)
        flags = '-I' + ROOT.joinpath('common').as_posix() + (' -DBRIDGE_CODEC_SELFTEST=1' if a.codec_selftest else '')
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
        argv = [CLI, 'compile', '--fqbn', FQBN, *config_args(), '--build-path', build, '--output-dir', out, '--build-property', 'compiler.cpp.extra_flags=' + flags, ROOT / eye]
        run(argv, out / 'build.log')
        artifacts = {p.name: {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in out.iterdir() if p.suffix in ('.bin', '.elf', '.map')}
        if not any(n.endswith('.ino.bin') for n in artifacts):
            raise SystemExit('FAIL missing application binary')
        source = collect_sources()
        manifest = {
            'schema': 'cymple-firmware-build-v1', 'eye': eye, 'eye_id': 0 if eye == 'left' else 1, 'core': '3.3.12', 'idf': '5.5.5', 'fqbn': FQBN, 'variant': variant,
            'spi': {'host': 'SPI2', 'mode': 1, 'slot_bytes': 256, 'sck': 14, 'mosi': 13, 'miso': 12, 'cs': 15, 'queue_depth': 2},
            'camera': {'format': 'JPEG', 'size': 'QVGA', 'quality': 7, 'fb_count': 3, 'grab': 'LATEST', 'xclk_hz': 20000000, 'core': 1},
            'argv': [str(x) for x in argv], 'artifacts': artifacts, 'source_sha256': source, 'device_execution': 'NOT_RUN',
            'transport': {'policy': 'spi_valid_transaction_priority', 'fallback_after_ms': 3000, 'espnow_direct': {'channel': 1, 'probe_ms': 2500, 'dongle_timeout_ms': 4000, 'max_payload': 1388}, 'wifi': 'Cymple UDP V2 (lwIP socket)', 'heartbeat_port': 23302, 'image_port': 23303, 'payload_bytes': 1388, 'udp_pacing_us': [120, 800], 'provisioning': 'local AP and NVS'},
            'ota': {'partition_scheme': 'min_spiffs', 'ota_slot_bytes': 1966080, 'web_ota': '/ota', 'arduino_ota_port': 3232, 'mdns': f'cymple-{eye}.local', 'mgmt_task_core': 1},
            'sync': {'wire_gpio': 2, 'priority': 'wire_then_espnow', 'vts_pll': True, 'espnow_div': 4},
            'golden_compile_assert': a.codec_selftest, 'public_fixture_sha256': fixture_hash,
        }
        (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        print('BUILT', eye, variant, 'artifacts', len(artifacts), 'device execution NOT_RUN', flush=True)
    if a.dongle:
        build_dongle('-I' + ROOT.joinpath('common').as_posix(), collect_sources)


if __name__ == '__main__':
    main()
