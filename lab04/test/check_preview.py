"""Verify the standalone page and its embedded ARM execution without a browser.
Runs only this project's trusted bundle, not arbitrary input HTML.
"""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parents[1]
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from bridge import load


def main():
    page=(HERE/'preview.html').read_text(encoding='utf-8')
    data=json.loads((ROOT/'lab03/evidence/trace.json').read_bytes())
    encoded=re.search(r'const rom=Uint8Array.from\(atob\("([A-Za-z0-9+/=]+)"',page)[1]
    image=base64.b64decode(encoded,validate=True)
    assert len(image)==5772 and hashlib.sha256(image).hexdigest()==data['image']
    assert page.count('<script>')==1 and 'connect-src \'none\'' in page
    assert not re.search(r'<(?:img|script|link|video)\b[^>]*(?:src|href)=["\']https?:',page,re.I)
    for name in ('Uri Shaked','Zig contributors','Amazon.com, Inc.','原创部分尚未指定开源许可证'):
        assert name in page
    app=page.split('<script>',1)[1].rsplit('</script>',1)[0]
    ui=(HERE/'view/ui.js').read_text(encoding='utf-8')
    assert app.endswith(ui)
    core=app[:-len(ui)]
    assert core.endswith((HERE/'view/device.js').read_text(encoding='utf-8')+'\n')
    core+='''
const a=new PreviewBoard(); a.wear(true); a.touch(); a.step(110);
const test=(v,why)=>{if(!v)throw Error(why)};
test(a.hostCalls===0&&!a.visible,'light');
test(a.open(true)&&a.fast,'open'); a.step(320); test(a.pulse>=3&&a.fast,'renew');
const halt=a.now, ticks=a.ticks, last=a.edgeLog.filter(e=>e[1]===22).at(-1)[0];
const result=a.freeze();
test(!result.fast&&result.raw&&!result.gate&&result.permit&&ticks===a.ticks,'stuck high');
const cut=a.events.find(e=>e[1]==='主机撤销性能许可')[0];test(cut===last+25000000,'late cutoff');
a.recover();test(!a.fast&&!a.visible&&!a.level[20],'recovery');
test(a.open(true)&&a.fast,'second grant');a.setHeat(true);test(a.visible&&!a.fast,'thermal');
a.wear(false);a.wear(true);test(!a.visible,'wear');test(a.open(false),'new');a.lose();test(!a.visible&&!a.invalid,'loss');
const events=[];
for(const item of JSON.parse(process.argv[2])){
 const b=new PreviewBoard();b.worn=true;b.link=false;
 // Isolated pin-level observer replay of the exact previous recording.
 b.hostState='app';b.generation=1;const timestamps=[];
 for(const [n,pin,v] of item.pins){b.clock.tick(n-b.now);const was=b.fast;b.edge(pin,v);if(!was&&b.fast)timestamps.push(n)}
 const at=b.events.find(e=>e[1]==='主机撤销性能许可');
 test(at&&at[0]===item.end&&timestamps[0]===item.start,'recording mismatch');events.push([item.name,at[0]]);
}
console.log(JSON.stringify({standalone_arm_instructions:a.count,heartbeat:last,freeze:halt,cut,compared:events}));
'''
    windows=load();replays=[]
    for name in ['freeze','burst_limit']:
        pins=[p for step in data['cases'][name]['events'] for p in step['pins']]
        _,start,end,_=windows[name]['grants'][0]
        replays.append(dict(name=name,pins=pins,start=start,end=end))
    # Avoid ARG_MAX by providing the JS via stdin, with test records in argv.
    raw=subprocess.check_output(['node','-',json.dumps(replays)],input=core.encode(),timeout=30)
    result=json.loads(raw)
    assert result['heartbeat']<result['freeze']<result['cut']
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    if not __debug__:sys.exit('do not use -O')
    main()
