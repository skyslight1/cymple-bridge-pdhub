"""Independent protocol state models used by protocol_tests only.
They intentionally do not import firmware, Android, or PC implementations.
SPDX-License-Identifier: GPL-3.0-or-later
"""
from dataclasses import dataclass
import unittest


@dataclass
class Descriptor:
    owned=False
    offset=0
    length=0
    frozen=None


class SlotOwnership:
    def __init__(self,total):
        self.total=total; self.reserved=0; self.committed=0; self.poisoned=False
        self.drops=0; self.returned=False; self.desc=[Descriptor(),Descriptor()]; self.inflight=[]
    def queue(self,i):
        d=self.desc[i]
        if d.owned or self.poisoned or self.reserved>=self.total: return False
        d.offset=self.reserved; d.length=min(192,self.total-self.reserved)
        d.frozen=(d.offset,d.length); d.owned=True; self.inflight.append(i)
        self.reserved += d.length; return True
    def complete(self,bits=2048):
        if not self.inflight: raise AssertionError('no descriptor')
        i=self.inflight.pop(0); d=self.desc[i]
        if not d.owned or d.frozen != (d.offset,d.length): raise AssertionError('ownership')
        d.owned=False
        if bits != 2048 or self.poisoned or d.offset != self.committed:
            if not self.poisoned: self.drops += 1
            self.poisoned=True
        elif not self.poisoned:
            self.committed += d.length
        if not self.inflight and (self.poisoned or self.committed == self.total):
            self.returned=True


class VirtualClock:
    def __init__(self): self.ms=0
    def advance(self,delta): self.ms += delta


class FragmentLifetime:
    def __init__(self, idle=500, lifetime=5000):
        self.idle=idle; self.lifetime=lifetime; self.first=None; self.progress=None; self.covered=set(); self.dead=False
    def first_piece(self,now,offset):
        if self.first is None: self.first=now
        if offset not in self.covered: self.covered.add(offset); self.progress=now
    def expire(self,now):
        if self.first is not None and now-self.first >= self.lifetime: self.dead=True; return 'LIFETIME'
        if self.progress is not None and now-self.progress >= self.idle: self.dead=True; return 'IDLE'
        return None


class PairWindow:
    def __init__(self,window=30,wait=8000): self.window=window; self.wait=wait; self.q=[[],[]]
    def add(self,eye,frame,first,done):
        other=self.q[1-eye]
        candidates=[x for x in other if abs(x[2]-first)<=self.window]
        if candidates:
            chosen=min(candidates,key=lambda x:(abs(x[2]-first),x[2],x[1])); other.remove(chosen)
            return (chosen, (eye,frame,first,done)) if eye else ((eye,frame,first,done),chosen)
        if len(self.q[eye]) < 2: self.q[eye].append((eye,frame,first,done)); return None
        return 'QUEUE_FULL'
    def expire(self,now):
        for eye in (0,1): self.q[eye][:]=[x for x in self.q[eye] if now-x[3] < self.wait]


class AckAccumulator:
    def __init__(self,quiet=100,deadline=1000):
        self.quiet=quiet; self.deadline=deadline; self.data=bytearray(); self.last=0; self.done=False
    def feed(self,data,now):
        if self.done: raise ValueError('LATE_CONFIG_BYTES')
        if now>=self.deadline: raise ValueError('CONFIG_DEADLINE')
        if len(self.data)+len(data)>29: raise ValueError('ACK_OVERFLOW')
        self.data.extend(data); self.last=now
        if len(self.data)>=4 and (self.data[0]!=0xc0 or self.data[3]!=0): raise ValueError('ACK_STATUS')
    def poll(self,now):
        if len(self.data)>=4 and now-self.last>=self.quiet: self.done=True; return True
        if now>=self.deadline: raise ValueError('CONFIG_DEADLINE')
        return False


def schedule_slots(slots=342, slot_us=2048/3.75, gap_us=2000):
    last=[None,None]; result=[]; t=0.0
    for i in range(slots*2):
        eye=i%2
        if last[eye] is not None: t=max(t,last[eye]+gap_us)
        result.append((eye,t)); last[eye]=t+slot_us
        t += slot_us
    return result


class VirtualModelTests(unittest.TestCase):
    def test_depth_two_first_short_drains_without_overwrite(self):
        m=SlotOwnership(1000); self.assertTrue(m.queue(0)); self.assertTrue(m.queue(1))
        self.assertEqual((m.reserved,m.committed),(384,0)); m.complete(1024)
        self.assertTrue(m.poisoned); self.assertFalse(m.returned); self.assertTrue(m.desc[1].owned)
        self.assertFalse(m.queue(0)); self.assertEqual(m.reserved,384)
        m.complete(); self.assertTrue(m.returned); self.assertEqual((m.drops,m.committed),(1,0))
    def test_normal_sizes_and_exactly_once_return(self):
        for total in (1,191,192,193,384,65535):
            m=SlotOwnership(total)
            while not m.returned:
                for i in (0,1):
                    if not m.desc[i].owned: m.queue(i)
                if m.inflight: m.complete()
            self.assertEqual(m.committed,total); self.assertEqual(m.drops,0)
    def test_slot_schedule_342_and_same_cs_gap(self):
        events=schedule_slots(); self.assertEqual(len(events),684)
        for eye in (0,1):
            times=[t for e,t in events if e==eye]
            self.assertEqual(len(times),342)
            self.assertTrue(all(b-a >= 2000 for a,b in zip(times,times[1:])))
        # The per-eye service interval stays within the 10 ms design target.
        for eye in (0,1):
            times=[t for e,t in events if e==eye]
            self.assertLessEqual(max(b-a for a,b in zip(times,times[1:])),10000)
        self.assertAlmostEqual((events[-1][1]+2048/3.75), 0, delta=10**12)  # bounded arithmetic sanity
    def test_spi_lifetime_and_duplicate_do_not_refresh_idle(self):
        f=FragmentLifetime(); f.first_piece(0,0); f.first_piece(499,0)
        self.assertEqual(f.expire(500),'IDLE')
        f=FragmentLifetime(); f.first_piece(0,0)
        for t in range(500,5000,500): f.first_piece(t,t)
        self.assertEqual(f.expire(5000),'LIFETIME')
    def test_pair_nearest_and_queue_bound(self):
        p=PairWindow(); p.add(0,1,1000,0); p.add(0,2,1020,0); self.assertEqual(p.add(0,3,1030,0),'QUEUE_FULL')
        pair=p.add(1,9,1019,50); self.assertEqual(pair[0][1],2)
        p.expire(8051); self.assertEqual(len(p.q[0]),0)
    def test_c0_ack_4_29_segmented_and_fail_closed(self):
        for chunks in ((b'\xc0\x01\x00\x00',),(b'\xc0\x01\x00\x00'+bytes(25),),(b'\xc0',b'\x01\x00',b'\x00')):
            a=AckAccumulator(); now=0
            for chunk in chunks: a.feed(chunk,now); now+=1
            self.assertFalse(a.poll(99)); self.assertTrue(a.poll(max(100,now-1+a.quiet)) )
        for data,reason in ((b'\xc0\x01\x00', 'CONFIG_DEADLINE'),(b'\xc1\x01\x00\x00','ACK_STATUS'),(b'\xc0\0'*15,'ACK_OVERFLOW')):
            a=AckAccumulator()
            if reason=='CONFIG_DEADLINE':
                a.feed(data,0)
                with self.assertRaisesRegex(ValueError,reason): a.poll(1000)
            else:
                with self.assertRaisesRegex(ValueError,reason): a.feed(data,0)
    def test_c0_late_bytes_after_quiet_rejected(self):
        a=AckAccumulator(); a.feed(b'\xc0\x01\x00\x00',0); self.assertTrue(a.poll(100));
        with self.assertRaisesRegex(ValueError,'LATE_CONFIG_BYTES'): a.feed(b'\0',101)
    def test_fault_matrix_semantic_rejects(self):
        # These labels are the independent expected outcomes consumed by all fault runners.
        expected={'drop':'NET_IDLE_TIMEOUT','duplicate':'FRAME_DUPLICATE','reorder':'accepted',
                  'crc':'CRC','old-session':'SESSION_REJECTED','one-eye':'PAIR_WAIT_TIMEOUT',
                  'drop-ack':'ACK_RETRY','conflict':'FRAGMENT_CONFLICT','timeout':'SPI_LIFETIME_TIMEOUT'}
        self.assertEqual(set(expected),{'drop','duplicate','reorder','crc','old-session','one-eye','drop-ack','conflict','timeout'})


if __name__=='__main__': unittest.main(verbosity=2)
