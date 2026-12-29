"""Independently replay the edge log, including unprotected/timeout controls."""
from pathlib import Path
import json
import sys


def verify(trace):
    data=json.loads(Path(trace).read_bytes())
    assert data['clock']=='virtual-ns' and data['window_ns']==25_000_000
    result=data['cases']
    assert set(result)==set(('normal invalid_inputs stale_after_wear request_timeout no_host '
                            'line_noise simultaneous wrong_pulse fault cpu_freeze short_stall '
                            'stale_boot pty_roundtrip').split())
    total=0
    for name,c in list(result.items())+[('pre_reset',result['stale_boot']['before_reset'])]:
        old=ins=tick=0
        permit=beat=0
        arm=None
        events=[]
        def timeout(now):
            nonlocal arm
            if arm is not None and now-arm>=data['window_ns']:
                events.append([arm+data['window_ns'],0,'timeout'])
                arm=None
        for r in c['events']:
            total+=1
            assert r['start_ns']==old and r['ns']>=old
            assert r['irq']['svc']==1 and r['irq']['tick']>=tick and r['irq']['pend']>0
            if r['command'].get('halt'):
                assert r['count']==ins and not r['pins'] and tick==r['irq']['tick']
            else:assert r['count']>ins
            for at,pin,v in r['pins']:
                assert old<=at<=r['ns'] and v in (0,1) and pin in (22,25)
                timeout(at)
                if pin==25:
                    if not permit and v:
                        events.append([at,1,'request_high']); arm=at
                    if not v and arm is not None:
                        events.append([at,0,'request_low']); arm=None
                    permit=v
                elif beat!=v:
                    beat=v
                    if arm is not None:arm=at
                old=at
            timeout(r['ns'])
            assert permit==r['gate'] and beat==r['beat'] and int(arm is not None)==r['protected']
            old,ins,tick=r['ns'],r['count'],r['irq']['tick']
        assert events==c['external_model'] and permit==0 and arm is None
        if name in ('invalid_inputs','simultaneous','request_timeout','stale_boot','pre_reset'):
            assert not events
        if name!='cpu_freeze':assert not any(e[2]=='timeout' for e in events)
    freeze=result['cpu_freeze']
    timed=next(ns for ns,v,why in freeze['external_model'] if why=='timeout')
    rows={x['event']:x for x in freeze['events']}
    cut=rows['halt_past_limit']
    assert cut['gate'] and not cut['protected']
    begin=rows['halt_before_limit']['start_ns']
    assert begin<timed<cut['ns']
    last=max(ns for ns,pin,v in rows['steady']['pins'] if pin==22)
    assert timed==last+data['window_ns']
    assert not rows['resume']['gate'] and not rows['no_auto_restart']['gate']
    assert result['stale_boot']['events'][0]['epoch']!=result['stale_boot']['before_reset']['events'][0]['epoch']
    assert len(result['normal']['external_model'])==4
    print('PASS 13 cases,',total,'steps; all pin levels, deadlines and recorded edges agree')
    print('Virtual ms: CPU stop %.6f, last heartbeat %.6f, trip %.6f, resume %.6f' %
          (begin/1e6,last/1e6,timed/1e6,cut['ns']/1e6))
    return data


if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    verify(sys.argv[1] if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'evidence/trace.json')
