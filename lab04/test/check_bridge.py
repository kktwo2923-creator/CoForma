"""Reconstruct lease windows from the unmodified Lab 03 evidence, no model required."""
import sys
import json
from pathlib import Path
import hashlib

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
from bridge import Arbiter, load, frame, SOURCE
from scheduler import route
from lab02.host.serial_host import frame as pack
from linux_service import encode


def denial():
    # Negative control: even a high request and display line do not create
    # permission without a valid host session and a fresh edge.
    a=Arbiter(11)
    def msg(op,boot,seq):return pack(encode(op,(boot,seq))).hex()
    a.observe(0,20,1)
    assert frame('7e7e') is None and frame('7e7d117e') is None
    a.host_frame(1,msg(7,12,1));a.host_frame(2,msg(1,11,1))
    a.observe(3,25,1);a.observe(4,19,1)
    assert not a.lease.active and a.refused==1
    a.observe(5,19,0);a.observe(6,25,0)
    a.host_frame(7,msg(7,11,2));a.host_frame(8,msg(1,11,2))
    a.observe(9,25,1);a.observe(10,19,1)
    assert a.lease.active
    a.observe(11,22,1)
    a.observe(20_000_000,22,1)  # static high is not a heartbeat
    a.observe(25_000_011,22,0)
    assert not a.lease.active and a.lease.edges[-1]==[25_000_011,0,'timeout']
    a.observe(25_000_012,19,0);a.observe(25_000_013,19,1)
    assert not a.lease.active and a.refused==2
    a.observe(25_000_014,20,0);a.host_frame(25_000_015,msg(7,11,3))
    assert a.seq==0


def main():
    denial()
    all_cases=load()
    result={}
    for name,c in all_cases.items():
        intervals=[]
        assert len(c['grants'])==len(c['raw'])
        for grant,raw in zip(c['grants'],c['raw']):
            seq,start,end,why=grant
            assert 0<end-start<=1_000_000_000 and start==raw[0] and end<=raw[1]
            assert any(s==seq and a<=start<end<=b for s,a,b in c['sessions'])
            assert not any(a<end and b>start for a,b in intervals)
            if why=='timeout':
                previous=max(ns for ns in c['beats'] if start<=ns<end)
                assert end==previous+25_000_000
            elif why=='cap':assert end==start+1_000_000_000
            else:assert why=='cancel' and end==raw[1]
            intervals.append((start,end))
        result[name]=dict(display_sessions=len(c['sessions']),raw=c['raw'],grants=c['grants'])
    assert result['burst_limit']['grants'][0][-1]=='cap'
    for name in ('thermal','battery','tail0','tail250'):
        assert result[name]['grants'] and all(g[-1]=='cancel' for g in result[name]['grants'])
    freeze=result['freeze'];seq,start,end,why=freeze['grants'][0]
    assert why=='timeout' and end<freeze['raw'][0][-1]
    # New tasks at entry and 1 ms after expiry, while the raw line is still high.
    def predict(ns,slack):
        # Separate software admission from a protected display: this decision
        # never bypasses the gate or dispatches an actual job.
        active=start<=ns<end
        now=ns//1_000_000
        return route('recognition',now+slack,now_ms=now,fast_allowed=active)
    before=predict(start+2_000_000,40)
    after=predict(end+1_000_000,40)
    tight=predict(end+1_000_000,12)
    assert before['target']=='NPU' and after['target']=='CPU' and tight['status']=='reject'
    print(json.dumps(dict(source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                          cases=result,freeze_delta_ns=freeze['raw'][0][1]-end,
                          admission=[before,after,tight]),indent=2))


if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    main()
