# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression tests for the integration gate itself (including false-pass cases)."""
import copy
import hashlib
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from integration import assert_fault_result


class FaultGateTests(unittest.TestCase):
    def sample(self, fault='duplicate'):
        jpeg=b'\xff\xd8fixture\xff\xd9'
        summary=dict(frames_per_eye=5, max_fragments=1, reordered_frames=0)
        frames=[]; rows=[]
        for eye in (0, 1):
            for fid in range(1, 6):
                frames.append(dict(eye=eye,index=fid-1,bytes=len(jpeg),sha256=hashlib.sha256(jpeg).hexdigest()))
                rows.append(dict(event='CYMPLE_FRAME_SENT',index=fid-1,source=dict(eye=eye,frame_id=fid)))
        rows.append(dict(event='FRAME_DUPLICATE'))
        return fault,dict(frames=frames,errors=[]),rows,summary,jpeg

    def test_healthy_duplicate_path(self):
        self.assertEqual(assert_fault_result(*self.sample())['valid_frames'],10)

    def test_all_output_silently_lost(self):
        args=list(self.sample()); args[1]['frames']=[]; args[2]=[]
        with self.assertRaises(AssertionError): assert_fault_result(*args)

    def test_valid_but_wrong_jpeg(self):
        args=list(self.sample()); args[1]['frames'][0]['sha256']=hashlib.sha256(b'\xff\xd8otherxx\xff\xd9').hexdigest()
        with self.assertRaises(AssertionError): assert_fault_result(*args)

    def test_duplicate_oracle_output(self):
        args=list(self.sample()); args[1]['frames'].append(copy.deepcopy(args[1]['frames'][0]))
        with self.assertRaises(AssertionError): assert_fault_result(*args)

    def test_duplicate_source_output(self):
        args=list(self.sample()); args[2].append(copy.deepcopy(args[2][0]))
        with self.assertRaises(AssertionError): assert_fault_result(*args)

    def test_missing_rejection_evidence(self):
        args=list(self.sample()); args[2].pop()
        with self.assertRaises(AssertionError): assert_fault_result(*args)

    def test_old_session_cannot_export_even_frames(self):
        args=list(self.sample('old-session')); args[2][-1]['event']='SESSION_REJECTED'
        with self.assertRaises(AssertionError): assert_fault_result(*args)

    def test_single_fragment_is_not_reorder(self):
        with self.assertRaises(AssertionError): assert_fault_result(*self.sample('reorder'))

    def test_one_eye_requires_ingest_and_zero_output(self):
        args=list(self.sample('one-eye')); args[1]['frames']=[]
        args[2]=[dict(event='FRAME_COMPLETE',eye=0,frame_id=i) for i in range(1,6)]
        self.assertEqual(assert_fault_result(*args)['valid_frames'],0)
        args[2]=[]
        with self.assertRaises(AssertionError): assert_fault_result(*args)


if __name__=='__main__': unittest.main(verbosity=2)
