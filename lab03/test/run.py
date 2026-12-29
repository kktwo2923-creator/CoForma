"""Reproducible ARM/host experiment. See Lab-03.md for interpretation."""
from pathlib import Path
import hashlib
import json
import sys
from rig import child, run_case
from scenarios import FAULTS, mixed


def summarize(t):
    counts={}
    for pin,name in [(20,'hold'),(21,'local'),(25,'display'),(19,'fast')]:
        active=total=starts=0
        for ns,pin_id,val in t.edges:
            if pin_id!=pin:continue
            if val:
                assert not active
                starts+=1;active=ns
            elif active:
                total+=ns-active;active=0
        assert not active
        counts[name+'_ns']=total
        counts[name+'_rises']=starts
    # Always-on is a counterfactual availability policy, not an alternative
    # implementation of the firmware protocol. It pays no wake after t=0.
    counts['requested_run_ns']=10_000_000_000 if t.always else counts['hold_ns']
    counts['resumes']=sum(1 for _,v in t.transitions if v=='continued')
    return counts


def run(image,pkg):
    cases={}
    with child(['node',str(Path(__file__).with_name('board.cjs')),str(image),str(pkg)]) as board:
        for name,tail,always in [('always',0,True),('tail0',0,False),('tail100',100,False),
                                 ('tail250',250,False),('tail500',500,False)]:
            with run_case(board,tail,always) as t:
                mixed(t)
                cases[name]=dict(**t.result(),metrics=summarize(t))
                m=cases[name]['metrics']
                assert m['display_rises']==8 and m['local_rises']==4 and m['fast_rises']==2
                print('PASS',name,m['resumes'],'resumes',m['requested_run_ns'],'requested ns',flush=True)
        for case in FAULTS:
            with run_case(board) as t:
                case(t)
                cases[case.__name__]=dict(**t.result(),metrics=summarize(t))
                print('PASS',case.__name__,len(t.steps),'steps',flush=True)
    return dict(version=1,image=hashlib.sha256(image.read_bytes()).hexdigest(),
                clock='virtual-ns',cases=cases)


if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    if len(sys.argv)!=4:sys.exit('run.py POWER.bin RP2040JS_DIRECTORY RESULT.json')
    data=run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
    Path(sys.argv[3]).write_text(json.dumps(data,separators=(',',':'))+'\n',encoding='utf-8')
    print('PASS',len(data['cases']),'runs;',sum(len(x['events']) for x in data['cases'].values()),'steps')
