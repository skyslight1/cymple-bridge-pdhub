# SPDX-License-Identifier: GPL-3.0-or-later
"""Executable independent driver-ownership model; does not emulate hardware timing."""
import dataclasses, pathlib, random, unittest
@dataclasses.dataclass
class Desc:
    owned: bool=False
    offset: int=0
    length: int=0
    frozen: tuple=()
class Model:
    def __init__(self,total):
        self.total=total; self.reserved=0; self.committed=0; self.poisoned=False
        self.drops=0; self.returns=0; self.active=True; self.ds=[Desc(),Desc()]; self.fifo=[]
    def queue(self,i,success=True):
        d=self.ds[i]
        assert not d.owned, 'write before get_result'
        if not self.active or self.poisoned or self.reserved==self.total:return
        d.offset=self.reserved; d.length=min(192,self.total-self.reserved)
        if success:
            d.owned=True; d.frozen=(d.offset,d.length); self.reserved+=d.length; self.fifo.append(i)
    def timeout(self):
        # Every driver-owned object is immutable, including after timeout.
        for d in self.ds:
            if d.owned:assert (d.offset,d.length)==d.frozen
    def result(self,bits=2048):
        i=self.fifo.pop(0); d=self.ds[i]; assert d.owned
        assert (d.offset,d.length)==d.frozen
        d.owned=False
        if bits!=2048 or (not self.poisoned and d.offset!=self.committed):
            if not self.poisoned:self.drops+=1
            self.poisoned=True
        if not self.poisoned:self.committed+=d.length
        if not self.fifo and (self.poisoned or self.committed==self.total):
            assert self.active; self.active=False; self.returns+=1
class StartupModel:
    def __init__(self):
        self.buffers=[None]*4;self.owned=[False,False];self.allocated=[];self.freed=[]
        self.handle=True;self.initialized=False
    def allocate(self,fail_at=None):
        for descriptor in range(2):
            for i in (descriptor*2,descriptor*2+1):
                if i!=fail_at:self.buffers[i]=i+1;self.allocated.append(i+1)
            if None in self.buffers[descriptor*2:descriptor*2+2]:return False
        return True
    def cleanup(self):
        if any(self.owned):return False
        for i,pointer in enumerate(self.buffers):
            if pointer is not None:
                assert pointer not in self.freed
                self.freed.append(pointer);self.buffers[i]=None
        self.handle=False
        return True
class OwnershipTests(unittest.TestCase):
    def test_startup_each_allocation_failure_returns_all(self):
        for fail in range(4):
            with self.subTest(fail_at=fail):
                m=StartupModel();self.assertFalse(m.allocate(fail))
                self.assertTrue(m.cleanup());self.assertEqual(sorted(m.freed),sorted(m.allocated))
                self.assertEqual(m.buffers,[None]*4);self.assertFalse(m.handle)
                previous=list(m.freed);self.assertTrue(m.cleanup());self.assertEqual(m.freed,previous)
    def test_startup_initialize_failure_returns_all(self):
        m=StartupModel();self.assertTrue(m.allocate());self.assertFalse(m.initialized)
        self.assertTrue(m.cleanup());self.assertEqual(sorted(m.freed),[1,2,3,4]);self.assertFalse(m.handle)
    def test_startup_owned_descriptor_refuses_all_cleanup(self):
        m=StartupModel();m.allocate();m.owned[1]=True
        self.assertFalse(m.cleanup());self.assertEqual(m.freed,[]);self.assertEqual(m.buffers,[1,2,3,4])
    def test_depth_two_first_short_drains_second(self):
        m=Model(1000);m.queue(0);m.queue(1)
        self.assertEqual((m.reserved,m.committed),(384,0));m.result(1024)
        self.assertTrue(m.poisoned);self.assertEqual(m.returns,0)
        m.queue(0);self.assertEqual(m.reserved,384)
        for _ in range(1000):m.timeout()
        self.assertTrue(m.ds[1].owned);self.assertEqual(m.returns,0)
        with self.assertRaises(AssertionError):m.queue(1)
        m.result();self.assertEqual((m.returns,m.committed,m.drops),(1,0,1))
    def test_last_copy_not_release(self):
        m=Model(193);m.queue(0);m.queue(1)
        self.assertEqual(m.reserved,193);self.assertEqual(m.returns,0)
        m.result();self.assertEqual(m.committed,192);self.assertEqual(m.returns,0)
        m.result();self.assertEqual(m.returns,1)
    def test_queue_failure_not_reserved(self):
        m=Model(400);m.queue(0,False);self.assertEqual((m.reserved,m.committed),(0,0));self.assertFalse(m.ds[0].owned)
        m.queue(0);m.queue(1);m.result();m.queue(0);m.result();m.result();self.assertEqual(m.returns,1)
    def test_multiple_errors_one_drop(self):
        m=Model(400);m.queue(0);m.queue(1);m.result(0);m.result(4096)
        self.assertEqual((m.drops,m.returns),(1,1))
    def test_sizes_and_random_faults(self):
        rng=random.Random(347)
        for n in [1,4,191,192,193,384,635,65535]:
            for fault in [False,True]:
                m=Model(n);count=0
                while m.active:
                    for i in range(2):
                        if not m.ds[i].owned:m.queue(i,success=rng.random()>0.1)
                    m.timeout()
                    if m.fifo:
                        m.result(2040 if fault and rng.random()<0.15 else 2048);count+=1
                self.assertEqual(m.returns,1)
                self.assertLessEqual(len(m.fifo),2)
                if not fault:self.assertEqual(m.committed,n);self.assertEqual(count,(n+191)//192)
    def test_long_report_and_saturation_blind_spot(self):
        detected=Model(192);detected.queue(0);detected.result(4096)
        self.assertTrue(detected.poisoned)
        saturated=Model(192);saturated.queue(0);saturated.result(2048)
        # Actual 4096 clocks with a saturated report is indistinguishable here.
        self.assertFalse(saturated.poisoned)
        self.assertEqual(saturated.committed,192)
    def test_wrap_requires_drain(self):
        m=Model(193);m.queue(0);m.queue(1);oldboot=1;nextframe=0
        self.assertFalse(nextframe==0 and not m.fifo)
        m.result();self.assertFalse(nextframe==0 and not m.fifo)
        m.result();self.assertTrue(nextframe==0 and not m.fifo)
    def test_mailbox_exactly_once(self):
        # Owner tokens: camera -> mailbox -> current -> return, plus replacements.
        returned=[];latest=None;current=None
        for token in range(100):
            if latest is not None:returned.append(latest)
            latest=token
            if token%3==0:
                if current is not None:returned.append(current)
                current,latest=latest,None
        if latest is not None:returned.append(latest)
        if current is not None:returned.append(current)
        self.assertEqual(sorted(returned),list(range(100)))
if __name__=='__main__':unittest.main(verbosity=2)
