"""Render a self-contained comparison. Usage: python3 -B report.py trace.json > report.html"""
from pathlib import Path
import json
import sys
from audit import verify, replay


def page(data):
    rows=verify(data)
    raw=replay('tail0',data['cases']['tail0'])
    tags=['常开','立即释放','保留 100 ms','保留 250 ms','保留 500 ms']
    def bars(edges,kind):
        bits=''.join(f'<i style="left:{a/1e8:.6f}%;width:{(b-a)/1e8:.6f}%"></i>' for a,b in edges)
        return f'<div aria-hidden="true" class="line {kind}">{bits}</div>'
    tracks=''
    for i,row in enumerate(rows):
        label=tags[i]
        tracks+=f'''<div class="lane" data-i="{i}"><div class="cap"><b>{label}</b>
        <span>{row['ns']/1e9:.3f} 秒</span><span>{row['resumes']} 次</span></div>
        {bars(row['intervals'],'base' if i==0 else 'hold')}</div>'''
    pairs=[{'n':r['resumes'],'ms':r['ns']/1e6,'label':label} for r,label in zip(rows,tags)]
    return '''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>合构 · 什么时候让主机休息？</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f7fa;color:#123451;font:16px/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums}main{max-width:760px;margin:auto;padding:22px clamp(14px,4vw,34px) 42px}header,.cap,.axis,.flex{display:flex;align-items:center;justify-content:space-between;gap:6px}header,small,footer,.axis{font-size:13px;color:#46637a}header b{color:#105575}h1{font-size:clamp(23px,5vw,32px);letter-spacing:-.025em;line-height:1.35;margin:17px 0 8px}p{margin:6px 0 12px;font-size:15px}figure{margin:16px 0 14px;padding:14px 14px 12px;background:#fff;border:1px solid #d4e0eb;border-radius:14px}figure .cap{font-size:14px}.cap>:first-child{flex:1}.cap>:last-child{min-width:61px;text-align:right}.line{height:12px;border-radius:3px;position:relative;overflow:hidden;background:#e8eef3}.line:after{content:'';position:absolute;inset:0;background:repeating-linear-gradient(90deg,transparent 0 calc(20% - 1px),#94abc36b calc(20% - 1px) 20%)}i{display:block;height:100%;background:#246493;position:absolute} .base i{background:#7a8f9e}.marks{height:9px;background:#edf2f5}.marks i{background:#cb651b}.lane{padding:7px 5px 9px;margin:0 -5px}.lane.pick{background:#e0f6f1;color:#045d54;border-radius:6px}.pick i{background:#0a8778}.pick b:before{content:'✓ ';font-weight:800}.axis{font-size:12px;gap:0}.head{color:#49677e;border-top:1px solid #dae3e9;padding-top:6px;margin-top:8px}figcaption{font-size:13px;color:#426078;margin-top:8px}h2{font-size:18px;line-height:1.4;margin:0}output{font-weight:700;color:#045d54;white-space:nowrap}section{padding:9px 1px}input{width:100%;margin:1px 0;accent-color:#087766;height:35px;cursor:pointer}#answer{border-left:4px solid #087766;padding-left:12px;margin:14px 0 8px;min-height:3em}summary{cursor:pointer;font-weight:650;font-size:15px}details{padding:10px 0}footer{border-top:1px solid #cddce5;padding-top:12px}table{width:100%;font-size:14px;border-collapse:collapse;text-align:left}td,th{padding:5px 0;border-bottom:1px solid #d8e3ec}td:last-child,th:last-child{text-align:right}input:focus-visible,summary:focus-visible{outline:3px solid #077bae;outline-offset:2px}@media(max-width:349px){figure{padding:11px 9px}figure .cap{font-size:13px}.cap>:last-child{min-width:49px}h2{font-size:16px}}
</style>
<main><header><b>合构 CoForma · 实验 03</b><span>ARM 指令仿真</span></header>
<h1>什么时候让主机休息？</h1>
<p>同样 10 秒，4 次轻反馈、8 次应用交互。彩条表示策略要求主机保持可用的区间，间隔处可以释放请求。</p>
<figure><div class="cap"><b>显示许可</b><span>8 次</span></div>''' + bars(raw[25],'marks') + '''
<div class="axis"><span>0</span><span>2</span><span>4</span><span>6</span><span>8</span><span>10 秒</span></div>
<div class="cap head"><span>结束后策略</span><span>可用请求时长</span><span>恢复</span></div>''' + tracks + '''
<figcaption>常开组服务从未暂停。其余四组按模拟引脚的高电平计时，恢复次数来自测试子进程。显示许可轨迹取立即释放组。</figcaption></figure>
<section><div class="flex"><h2><label for="cost">单次唤醒的等效代价</label></h2><output id="value" for="cost"></output></div>
<input type="range" id="cost" min="0" max="2500" step="10" value="400"><div class="axis"><span>0 ms</span><span>假设值 · 可拖动</span><span>2500 ms</span></div>
<p id="answer" aria-live="polite"></p><small>等效代价是一次休眠与恢复的额外能量，折算成主机多保持可用多久。它不是实测唤醒延迟。</small></section>
<details><summary>查看计算方法与五组得分</summary>
<p>简化得分＝可用请求时长＋恢复次数 × 单次等效代价。单位是等效毫秒，越低越好。对比只考虑主机，不计屏幕、无线和实时侧能耗。</p>
<table><thead><tr><th>策略</th><th>等效毫秒</th></tr></thead><tbody id="ranking"></tbody></table></details>
<footer>数据来自虚拟 RP2040 与独立 Linux 应用子进程，使用相同的合成输入。没有让手机、Linux 内核或真实 SoC 休眠，也没有测量实际电流、续航或唤醒延迟。</footer></main>
<script>
const data='''+json.dumps(pairs,ensure_ascii=False,separators=(',',':'))+''';
const cost=document.querySelector('#cost'), tracks=document.querySelectorAll('.lane');
function refresh(){const v=+cost.value;
 document.querySelector('#value').textContent=v+' ms';
 const scores=data.map((d,i)=>({...d,i,score:d.ms+v*d.n})).sort((a,b)=>a.score-b.score);
 const best=scores[0],second=scores[1];tracks.forEach((el,i)=>el.classList.toggle('pick',i===best.i));
 document.querySelector('#answer').textContent='按这个假设，「'+best.label+'」得分最低，比「'+second.label+'」少 '+(second.score-best.score).toFixed(2)+' 等效毫秒。这个排序只适用于本次操作节奏。';
 document.querySelector('#ranking').innerHTML=scores.map(r=>'<tr><td>'+r.label+'</td><td>'+r.score.toFixed(2)+'</td></tr>').join('');}
cost.oninput=refresh;refresh();
</script></html>'''


if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    data=json.loads(Path(sys.argv[1]).read_bytes())
    sys.stdout.buffer.write(page(data).encode('utf-8'))
