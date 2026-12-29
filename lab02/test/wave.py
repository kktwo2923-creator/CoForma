"""Generate stand-alone plots and GTKWave signals from the recorded edges."""
from pathlib import Path
import sys
import json


def samples(case):
    rows=case['events']
    start=next(r['start_ns'] for r in rows if r['event']=='halt_before_limit')
    end=next(r['start_ns'] for r in rows if r['event']=='resume')
    def edges(pin):
        return [(t,v) for r in rows for t,p,v in r['pins'] if p==pin]
    signals={'running':[(0,1),(start,0),(end,1)], 'heartbeat':edges(22),
             'raw_permit':edges(25), 'protected_model':[(t,v) for t,v,w in case['external_model']]}
    trip=next(t for t,v,w in case['external_model'] if w=='timeout')
    last=max(t for t,v in signals['heartbeat'] if t<start)
    assert last<start<trip<end and trip-last==25000000
    return signals, (last,start,trip,end)


def vcd(sig):
    lines=['$comment CoForma 02 - simulation only $end','$timescale 1ns $end',
           '$scope module cpu_freeze $end']
    changes=[]
    for i,(name,edges) in enumerate(sig.items()):
        key=chr(ord('a')+i)
        lines.append(f'$var wire 1 {key} {name} $end')
        if edges[0][0]!=0:changes.append((0,key,0))
        changes.extend((t,key,v) for t,v in edges)
    lines+=['$upscope $end','$enddefinitions $end']
    prior=-1
    for t,k,v in sorted(changes):
        if t!=prior:lines.append(f'#{t}')
        lines.append(f'{v}{k}');prior=t
    return '\n'.join(lines)+'\n'


def plot(sig, times):
    h,a,b,c=times
    left, right=94_000_000, 218_000_000
    def x(t):return 102+389*(t-left)/(right-left)
    def line(edges,y):
        initial=next((v for t,v in reversed(edges) if t<left),0)
        d=f'M102 {y-initial*23}'
        for t,v in edges:
            if not left<=t<right:continue
            d+=f'H{x(t):.3f}V{y-v*23}'
        return d+'H491'
    w=x(c)-x(a)
    paths=[f'<rect x="{x(a):.3f}" y="23" width="{w:.3f}" height="221" fill="#f2dfbc" opacity=".56"/>',
           f'<text text-anchor="middle" x="{x(a)+w/2:.2f}" y="17" fill="#774112">模拟停机 {(c-a)/1e6:g} ms</text>']
    for t in (100,125,150,175,200):
        sx=x(t*1_000_000)
        paths.append(f'<path d="M{sx:.1f} 23v221" stroke="#c3cfda" stroke-dasharray="4 4"/><text x="{sx:.1f}" y="264" text-anchor="middle">{t}</text>')
    for i,(edges,title,color) in enumerate(zip(sig.values(),('执行指令¹','心跳边沿','原始许可','保护输出²'),('#3d5066','#12649c','#b24717','#006855'))):
        y=64+i*54
        paths.append(f'<text x="3" y="{y-7}">{title}</text><path d="{line(edges,y)}" stroke="{color}" fill="none" stroke-width="3.1"/>')
    paths.append(f'<path d="M{x(b):.2f} 112V231" stroke="#006855" stroke-width="1.5" stroke-dasharray="4 3"/><circle cx="{x(b):.2f}" cy="226" r="5" fill="#006855"/>')
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>合构 · 停机对照实验</title>
<style>*{{box-sizing:border-box}}body{{background:#f5f8fa;color:#17344d;font:16px/1.65 system-ui,sans-serif;margin:0}}main{{max-width:720px;padding:22px 16px 42px;margin:auto}}small{{color:#50677b}}h1{{font-size:clamp(23px,5.4vw,33px);margin:.55em 0}}p{{margin:10px 0}}figure{{background:#fff;margin:20px -4px 8px;padding:13px 7px 9px;border-radius:13px;border:1px solid #dde4ea}}svg{{width:100%;font-size:16px;fill:#314b61;display:block}}figcaption{{text-align:center;font-size:13px;color:#536a7f}}dl{{display:grid;grid-template-columns:max-content 1fr;gap:10px 14px;margin:24px 0}}dt{{font-variant-numeric:tabular-nums;font-weight:bold}}dd{{margin:0}}strong{{color:#006855}}footer{{border-top:1px solid #c2ced8;padding-top:12px;font-size:14px}}</style>
<main><small>合构 CoForma　/　实验 02　/　虚拟 RP2040</small>
<h1>控制器停了，眼镜能自己熄屏吗？</h1>
<p>在这次仿真里，控制器停住后，橙色的原始许可仍然为高。<strong>绿色的独立保护模型在最后一次心跳变化 25 ms 后关闭输出。</strong></p>
<figure><svg viewBox="0 0 505 276" role="img" aria-label="原始许可在停机期间持续为高，外部保护模型先行关闭输出。">{''.join(paths)}</svg><figcaption>虚拟时间（ms） · 高电平在上，低电平在下</figcaption></figure>
<dl><dt>{h/1e6:.2f} ms</dt><dd>最后一次心跳变化。</dd><dt>{a/1e6:.2f} ms</dt><dd>停止执行 ARM 指令，模拟时钟继续走。</dd><dt>{b/1e6:.2f} ms</dt><dd>保护模型超时，距停机 {(b-a)/1e6:.2f} ms。</dd><dt>{c/1e6:.2f} ms</dt><dd>恢复执行。实时任务随后清零原始许可，未自动重开。</dd></dl>
<footer>¹ 表示仿真器允许运行或强制暂停，不是 CPU 利用率。<br>² 保护输出由独立计时逻辑模型推算，不是真实电路测量。该图截取归档 cpu_freeze 场景的 94–218 ms，不能用来承诺真机熄屏时间。</footer></main></html>'''


if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    data=json.loads(Path(sys.argv[1]).read_bytes())
    sig,times=samples(data['cases']['cpu_freeze'])
    out=Path(sys.argv[2]);out.mkdir(exist_ok=True,parents=True)
    (out/'cpu_freeze.vcd').write_text(vcd(sig))
    (out/'wave.html').write_text(plot(sig,times),encoding='utf-8')
