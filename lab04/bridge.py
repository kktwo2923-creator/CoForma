"""Read the Lab 03 control stream; translate heartbeat *edges*, not high levels.

Offline, ideal host clock = recorded virtual nanoseconds. Not the process timing
experiment. WAKE observations stand in for a trusted host approval for this lab.
"""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from host.lease import Lease
from lab02.host.serial_host import crc
from linux_service import FRAME, OPEN
from lab03.host.power_host import WAKE
from lab03.test.audit import verify

SOURCE = ROOT/'lab03/evidence/trace.json'


def frame(raw):
    if not raw:
        return None
    data=bytes.fromhex(raw)
    if data[:1]!=b'\x7e' or data[-1:]!=b'\x7e':return None
    buf=bytearray(); escape=False
    for b in data[1:-1]:
        if b==0x7e:return None
        if escape:
            if b not in (0x5d,0x5e):return None
            b^=0x20;escape=False
        elif b==0x7d:
            escape=True;continue
        buf.append(b)
    if escape or len(buf)!=FRAME.size+2 or crc(buf[:-2])!=buf[-2:]:return None
    magic,v,op,boot,seq,arg=FRAME.unpack(buf[:-2])
    if (magic,v)!=(b'GL',1) or not boot or not seq:return None
    return op,boot,seq,arg


class Arbiter:
    """One approved link epoch; timing must come from the local observer."""
    def __init__(self,boot):
        self.boot=boot
        self.last=0
        self.accepted=0
        self.seq=0
        self.requested=False
        self.pins={19:0,20:0,21:0,22:0,25:0}
        self.lease=Lease()
        self.pulses=0
        self.activity=[]
        self.refused=0

    def advance(self,ns):
        self.lease.advance(ns)
        self.last=ns

    def host_frame(self,ns,raw):
        self.advance(ns)
        msg=frame(raw)
        if msg is None:return
        op,boot,seq,arg=msg
        if boot!=self.boot or arg or not self.pins[20]:return
        if op==WAKE and seq>self.accepted:
            self.lease.cancel(ns)
            self.accepted=self.seq=seq
            self.requested=False
        elif op==OPEN and seq==self.seq:
            self.requested=True

    def observe(self,ns,pin,level):
        self.advance(ns)  # expiry wins ties, even against an arriving edge
        old=self.pins[pin];self.pins[pin]=level
        if level==old:return
        if pin in (20,25) and not level:
            self.lease.cancel(ns)
            self.seq=0;self.requested=False
        elif pin==19:
            if not level:
                self.lease.cancel(ns)
            elif not (self.seq and self.requested and self.pins[20] and self.pins[25]
                      and self.lease.start(ns,self.seq)):
                self.refused+=1
            else:
                self.pulses=0
                self.activity.append([ns,self.seq])
        elif pin==22 and self.lease.active:
            self.pulses+=1
            if not self.lease.pulse(ns,self.seq,self.pulses):
                raise ValueError('bad heartbeat edge')


def replay(rows):
    a=Arbiter(rows[0]['epoch'])
    sessions=[];start=None;raw=[];feedback=[];beats=[];local=None;perf=None
    for r in rows:
        assert r['epoch']==a.boot
        for ns,pin,val in r['pins']:
            old=a.pins[pin]
            a.observe(ns,pin,val)
            if old==val:continue
            if pin==25:
                if val:
                    assert a.requested and a.seq and start is None
                    start=[a.seq,ns]
                else:
                    assert start is not None
                    sessions.append(start+[ns]);start=None
            elif pin==19:
                if val:perf=ns
                else:raw.append([perf,ns]);perf=None
            elif pin==21:
                if val:local=ns
                else:feedback.append([local,ns]);local=None
            elif pin==22:beats.append(ns)
        a.host_frame(r['ns'],r['tx'])
    assert not a.lease.active and start is None and perf is None and local is None
    assert not a.refused and len(raw)==len(a.activity)
    # Intersection: the application can consume boost only while authorized.
    grants=[]
    for (ns,seq),on,off,pair in zip(a.activity,a.lease.edges[::2],a.lease.edges[1::2],raw):
        assert pair[0]==ns==on[0] and on[0]<off[0]<=pair[1]
        grants.append([seq,ns,off[0],off[2]])
    return dict(sessions=sessions,raw=raw,grants=grants,feedback=feedback,beats=beats)


def load(path=SOURCE):
    data=json.loads(path.read_bytes())
    verify(data)
    return {k:replay(c['events']) for k,c in data['cases'].items()}
