"""Offline checks using only Python stdlib. Reconstruct intervals from raw GPIO."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
TRACKS=('always','tail0','tail100','tail250','tail500')
OTHER=('idle_feedback','no_wake','total_budget','premature','cancel_restart','thermal',
       'battery','burst_limit','no_renewal','grace_cancel','freeze','held_buttons')
NAMES={19:'fast',20:'host',21:'buzz',22:'beat',25:'gate'}
WINDOW=10_000_000_000


def replay(name,c):
    always=name=='always'
    assert c['always_running']==always
    rows=c['events']
    assert rows[0]['cmd']['tail']==c['tail_ms']
    assert rows[0]['cmd']['boot']==0x12347e7d
    assert c['tail_ms']==(int(name[4:]) if name.startswith('tail') else (0 if always else 250))
    signals=[] if always else [[0,'stopped']]
    stopped=not always
    level={i:0 for i in NAMES}
    high={i:[] for i in NAMES}
    rise={}; prior=counter=tick=0
    # Rebuild the independent display timeout from raw heartbeat edges.
    limit=None; protection=[]
    def expire(at):
        nonlocal limit
        if limit is not None and at>=limit:
            protection.append([limit,0,'timeout']);limit=None
    for row in rows:
        now=row['ns']; cmd=row['cmd']
        assert prior==row['begin'] and 0<=now-prior-cmd['us']*1000<=2000
        assert row['epoch']==rows[0]['cmd']['boot'] and not row['failed']
        assert row['irq']['svc']==1 and row['irq']['pend']>=1
        if cmd.get('halt'):
            assert not row['pins'] and counter==row['count'] and tick==row['irq']['tick']
        else:
            assert row['irq']['tick']>tick and row['count']>counter
        for at,pin,val in row['pins']:
            assert prior<=at<=now and pin in level and val in (0,1)
            expire(at)
            if val:
                assert not level[pin];rise[pin]=at
            elif level[pin]:
                high[pin].append([rise.pop(pin),at])
            if pin==25:
                if val:
                    assert level[20] and limit is None
                    protection.append([at,1,'request_high']);limit=at+25_000_000
                elif limit is not None:
                    protection.append([at,0,'request_low']);limit=None
            if pin==22 and level[pin]!=val and limit is not None:limit=at+25_000_000
            if pin==20 and not always and level[pin]!=val:
                stopped=not bool(val)
                signals.append([at,'stopped' if stopped else 'continued'])
            level[pin]=val;prior=at
        expire(now)
        assert row['protected']==int(limit is not None)
        assert all(row[key]==level[pin] for pin,key in NAMES.items())
        assert level[20]==(row['link']!=0) and level[25]==(row['link']==3)
        assert level[19]==(row['demand']==4) and level[25]==(row['demand'] in (3,4))
        assert not level[19] or (not row['capped'] and level[25])
        assert not level[21] or (row['demand']==2 and not level[25])
        assert (not stopped if always else stopped!=bool(level[20]))
        assert stopped==bool(row['worker_stopped'])
        prior=now;counter=row['count'];tick=row['irq']['tick']
    assert not rise and not any(level.values())
    assert signals==c['confirmed_signals'] and protection==c['protection']
    drops=[r['tx'] for r in rows if r['tx'].startswith('7e474c0105')]
    assert drops==[x[0] for x in c['drops']]
    assert all(when in ('immediate','next_wake','after_window') and status['state']=='idle' and status['beat']==0
               for _,when,status in c['drops'])
    if name=='cancel_restart':assert c['drops'][0][1]=='next_wake'
    assert [e[2] for e in protection].count('timeout')==(name=='freeze')
    m={}
    for n,pin in [('hold',20),('local',21),('display',25),('fast',19)]:
        m[n+'_ns']=sum(b-a for a,b in high[pin]);m[n+'_rises']=len(high[pin])
    m['resumes']=sum(v=='continued' for _,v in signals)
    m['requested_run_ns']=WINDOW if always else m['hold_ns']
    assert m==c['metrics'], (name,m,c['metrics'])
    if not always:assert m['resumes']==len(high[20])
    return high


def verify(data):
    assert data['version']==1 and data['clock']=='virtual-ns'
    cases=data['cases']
    assert set(cases)==set(TRACKS+OTHER)
    band={name:replay(name,c) for name,c in cases.items()}
    reference=None
    summary=[]
    for name in TRACKS:
        case=cases[name];steps=case['events'];m=case['metrics']
        workload=[(r['label'],{k:v for k,v in r['cmd'].items() if k!='tail'},r['tx']) for r in steps]
        if reference is None:reference=workload
        assert reference==workload and sum(r['cmd']['us'] for r in steps)==10_000_000
        assert set(r['demand'] for r in steps)==set(range(5))
        assert m['display_rises']==8 and m['local_rises']==4 and m['fast_rises']==2
        assert max(b for pin in band[name] for _,b in band[name][pin])<=WINDOW
        assert all(abs(m[k]-cases['always']['metrics'][k])<100_000
                   for k in ('display_ns','local_ns','fast_ns'))
        intervals=[[0,WINDOW]] if name=='always' else band[name][20]
        summary.append(dict(name=name,resumes=m['resumes'],ns=m['requested_run_ns'],intervals=intervals))
    assert [d['resumes'] for d in summary]==[0,8,6,4,3]
    assert len(band['idle_feedback'][21])==8 and not band['idle_feedback'][20]
    assert not any(r['tx'] for r in cases['idle_feedback']['events'])
    for k in ('no_wake','total_budget','premature','held_buttons'):assert not band[k][25]
    assert len(band['cancel_restart'][25])==1
    assert 999_000_000<=cases['burst_limit']['metrics']['fast_ns']<=1_002_000_000
    def find(case,label):
        return next(r for r in cases[case]['events'] if r['label']==label)
    assert find('thermal','hot')['demand']==3 and find('thermal','hot')['capped']
    assert find('battery','card')['demand']==3 and find('battery','critical')['host']==0
    assert find('grace_cancel','remove_in_grace')['host']==0
    assert find('no_renewal','late_keep')['host']==0
    z=find('freeze','halt')
    assert z['gate'] and z['host'] and z['fast'] and not z['protected']
    return summary


def audit(file):
    data=json.loads(file.read_bytes());rows=verify(data)
    print('PASS: matching application workload, GPIO, worker transitions, external protection')
    print('case        requested_ms  share_pct  resumes')
    for r in rows:
        print(f"{r['name']:10} {r['ns']/1e6:13.6f} {r['ns']/1e8:10.5f} {r['resumes']:7}")
    print('Compared with immediate release: extra permitted milliseconds per avoided wake')
    for r in rows[2:]:
        delta=(r['ns']-rows[1]['ns'])/1e6
        print('%s: %.6f' % (r['name'],delta/(rows[1]['resumes']-r['resumes'])))
    return rows


if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    audit(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'evidence/trace.json')
