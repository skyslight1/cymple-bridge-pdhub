"""Run the complete independent reference suite, never application mocks."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import unittest
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_codec as ref
from virtual_models import VirtualModelTests

FIXTURE = json.loads((HERE / 'vectors/golden-v1.json').read_text(encoding='utf-8'))


class ReferenceTests(unittest.TestCase):
    def test_crc_independent_bitwise(self):
        for item in FIXTURE['crc_vectors']:
            with self.subTest(item=item['id']):
                self.assertEqual(ref.crc32(bytes.fromhex(item['input_hex'])), item['expected'])
        # Separate standard library oracle, including full-byte range and frame max.
        for data in (bytes(range(256)), bytes(range(256))*255+b'xyz'):
            self.assertEqual(ref.crc32(data), zlib.crc32(data))

    def test_packets(self):
        for case in FIXTURE['packets']:
            with self.subTest(vector=case['id']):
                wire = bytes.fromhex(case['wire_hex'])
                if case['expected_error']:
                    with self.assertRaises(ref.Reject) as ctx:
                        ref.DECODERS[case['codec']](wire)
                    self.assertEqual(str(ctx.exception), case['expected_error'])
                else:
                    fields = ref.DECODERS[case['codec']](wire)
                    if case['codec'] in ref.ENCODERS:
                        self.assertEqual(ref.ENCODERS[case['codec']](fields), wire)
                    if case.get('jpeg_error'):
                        with self.assertRaises(ref.Reject) as ctx:
                            ref.jpeg_check(bytes.fromhex(fields['payload_hex']))
                        self.assertEqual(str(ctx.exception),case['jpeg_error'])

    def test_c3_streams(self):
        for case in FIXTURE['c3_streams']:
            with self.subTest(vector=case['id']):
                parser = ref.C3Replies()
                def consume():
                    for chunk in case['chunks_hex']:
                        parser.feed(bytes.fromhex(chunk))
                        self.assertLessEqual(len(parser.buffer), 510)
                        self.assertLessEqual(len(parser.result), 256)
                    return parser.finish()
                if case['expected_error']:
                    with self.assertRaises(ref.Reject) as ctx:
                        consume()
                    self.assertEqual(str(ctx.exception),case['expected_error'])
                else:
                    self.assertEqual(consume().hex(),case['expected_hex'])

    def test_original_jpeg_hash_and_headers(self):
        image = FIXTURE['image']
        data = (HERE/'vectors'/image['path']).read_bytes()
        self.assertEqual(len(data),image['length'])
        self.assertEqual(hashlib.sha256(data).hexdigest(),image['sha256'])
        self.assertEqual(ref.crc32(data),image['crc32'])
        ref.jpeg_check(data)
        # SOF0 actually contains the declared dimensions; no optional decoder needed.
        pos = data.index(b'\xff\xc0')
        self.assertEqual(int.from_bytes(data[pos+5:pos+7],'big'),image['height'])
        self.assertEqual(int.from_bytes(data[pos+7:pos+9],'big'),image['width'])

    def test_both_eye_fixture_reassembly(self):
        image = (HERE/'vectors/tiny.jpg').read_bytes()
        groups = {}
        for case in FIXTURE['packets']:
            if 'frame_group' in case:
                groups.setdefault(case['frame_group'],[]).append(case)
        self.assertEqual(len(groups),6)
        for group,cases in groups.items():
            with self.subTest(group=group):
                decoded=[ref.DECODERS[c['codec']](bytes.fromhex(c['wire_hex'])) for c in cases]
                decoded.sort(key=lambda f:f['offset'])
                self.assertEqual([f['offset'] for f in decoded],
                                 list(range(0,len(image),192 if group.startswith('spi') else 1104)))
                self.assertEqual(b''.join(bytes.fromhex(f['payload_hex']) for f in decoded),image)
                if not group.startswith('cymple'):
                    self.assertTrue(all(f['jpeg_crc32']==ref.crc32(image) for f in decoded))

    def test_physical_eye(self):
        c = next(c for c in FIXTURE['packets'] if c['id']=='spi_ascii_valid_fields')
        with self.assertRaisesRegex(ref.Reject,'PHYSICAL_EYE'):
            ref.decode_spi(bytes.fromhex(c['wire_hex']),expected_eye=1)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--suite',choices=('all','reference'),default='all')
    args=parser.parse_args()
    print(f"REFERENCE ONLY: {len(FIXTURE['packets'])} packet vectors, {len(FIXTURE['c3_streams'])} C3 stream vectors; no application/hardware checks",flush=True)
    suite=unittest.TestSuite()
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ReferenceTests))
    if args.suite == 'all':
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(VirtualModelTests))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
