const $=id=>document.getElementById(id),canvas=$('hud'),ctx=canvas.getContext('2d');
const names={nav:'导航',captions:'双语字幕',prompt:'提词',ai:'识别样例'};
const routes=[['120','右转进入滨江路','12 分钟','2.4 km'],['80','左转至观景步道','8 分钟','1.5 km'],['300','沿绿道直行','5 分钟','680 m'],['0','已到达江边公园','已抵达','终点']];
const lines=[['The river is on your right.','江面就在你的右手边。'],['Shall we walk to the pier?','我们去码头散散步吧。'],['The last ferry leaves at eight.','最后一班渡轮八点出发。']];
const objects=[['人行步道','前方沿江通行'],['跨江大桥','远处可见桥塔'],['城市天际线','楼宇灯光已亮']];
let prompts=[],scene='nav',idx=0,up=false,fault='',unit,photoURL=null;
const color='#89ffc0',pale='#c5ffde';
function text(s,x,y,size,weight=600,align='left',max=476){
  ctx.fillStyle=weight>=680?pale:color;ctx.font=`${weight} ${size}px system-ui,sans-serif`;ctx.textAlign=align;ctx.textBaseline='middle';ctx.fillText(s,x,y,max);
}
function path(d,w=3){ctx.strokeStyle=color;ctx.lineCap='round';ctx.lineJoin='round';ctx.lineWidth=w;ctx.stroke(new Path2D(d))}
function size(){
  const [w,h]=$('profile').value.split('x').map(Number);canvas.width=w;canvas.height=h;
  const box=$('viewport');const s=Math.min(box.clientWidth/w,box.clientHeight/h);
  canvas.style.width=w*s+'px';canvas.style.height=h*s+'px';$('res').textContent=`${w} × ${h}`;
}
function draw(){
  const w=canvas.width,h=canvas.height;
  ctx.clearRect(0,0,w,h);if(!unit||!unit.visible||fault)return;
  ctx.save();const s=Math.min(w/500,h/220);ctx.translate((w-500*s)/2,(h-220*s)/2);ctx.scale(s,s);
  ctx.shadowColor='#073829';ctx.shadowBlur=5;
  if(up){
    const d=new Date();text([d.getHours(),d.getMinutes()].map(n=>String(n).padStart(2,'0')).join(':'),25,75,79,710);
    text('状态看板',28,149,25);path('M290 35V178',2);
    text(unit.heat?'热量限制':'佩戴稳定',325,64,30,700);text(`主机请求 ${unit.hostCalls} 次`,326,117,21);text('离线模拟',326,155,21);
  }else if(scene==='nav'){
    const [m,title,time,distance]=routes[idx];
    if(idx===0)path('M53 127V78Q53 56 75 56H142M113 27L143 56L113 85',15);
    if(idx===1)path('M133 127V78Q133 56 111 56H44M73 27L43 56L73 85',15);
    if(idx===2)path('M94 131V29M58 65L94 29L130 65',15);
    if(idx===3)path('M49 83L82 116L145 43',15);
    if(idx!==3){text(m,193,62,75,740);text('m',197+ctx.measureText(m).width,77,38)}else text('目的地',194,65,52,720);
    text(title,193,124,30,660,'left',292);path('M32 161H470',1.6);text('步行导航',32,193,22);text(`${distance}    ${time}`,464,193,22,680,'right');
  }else if(scene==='captions'){
    path('M31 42V58M40 32V68M49 38V62M58 44V56',5);text('EN    /    中文',78,51,21);text(`${idx+1} / ${lines.length}`,470,52,22,550,'right');
    text(lines[idx][1],250,113,33,710,'center',456);text(lines[idx][0],250,168,23,550,'center',452);
  }else if(scene==='prompt'){
    text('提词',26,37,22);text(`${idx+1} / ${prompts.length}`,471,38,22,650,'right');path('M28 69H472',1.6);
    text(prompts[idx],28,120,33,700,'left',444);
    text(idx+1<prompts.length?prompts[idx+1]:'已到最后一页',28,179,23,500,'left',444);
  }else{
    path('M68 39H30V77M30 136V175H68M132 39H170V77M170 136V175H132',5);
    path('M88 107H112M100 95V119',3);
    text('场景识别 · 示例',210,49,22);text(objects[idx][0],209,106,38,720);text(objects[idx][1],211,159,23);
  }
  ctx.restore();
}
function set(id,x){$(id).textContent=x}
function note(x){set('note',x)}
function diag(x){set('diagnostic',x)}
function loadScript(){const all=$('draft').value.split(/\n+/).map(x=>x.trim()).filter(Boolean);prompts=all.flatMap(x=>{const a=Array.from(x),out=[];for(let i=0;i<a.length;i+=15)out.push(a.slice(i,i+15).join(''));return out});if(!prompts.length)prompts=['请输入提词内容'];idx=0}
function update(){
 const t=unit,enabled=t.visible&&!fault;
 $('stage').classList.toggle('disabled',!enabled);$('screenInfo').hidden=enabled;
 set('screenInfo',!t.worn?'眼镜已摘下':fault?'保护关闭 · 等待恢复':'待机 · 点击打开应用');
 set('state',fault?'保护中':!t.worn?'未佩戴':enabled?(t.heat?'热量限制':'已佩戴'):'待机');
 set('viewName',up?'抬头看板':names[scene]+' · 模拟');
 set('health',fault?'故障注入':t.heat?'降档中':'FreeRTOS · ARM');$('health').classList.toggle('bad',!!fault);
 set('hostState',t.level[20]?(fault==='halt'?'卡高':(t.state>>8&255)===4?'短时保留':'已请求'):'已释放');
 set('gateState',enabled?'开启':'关闭');set('fastState',t.fast?'短时有效':t.level[19]?'已撤销':'无');
 const kind=scene==='ai'?'recognition':scene==='nav'?'navigation':'graphics';
 const routing=routeTable[kind][t.fast?'fast':'normal'];
 set('route',enabled?`任务建议：${routing.target}${routing.status==='degraded'?' · 降级':''}（离线模型）`:t.level[21]?'任务建议：RT · 本地反馈':'当前没有显示任务');
 set('ticks','节拍 '+t.ticks);set('ops',t.count.toLocaleString('en-US')+' 条指令');
 set('wear',t.worn?'摘下':'戴上');set('tap',fault?'恢复控制器':enabled?'结束应用':'打开应用');$('tap').disabled=!t.worn&&!fault;set('head',up?'返回应用':'抬头看板');
 set('qDash',up?'返回':enabled?'抬头':fault?'恢复':'打开');
 $('editor').hidden=scene!=='prompt';set('next',scene==='nav'?'下一步':'下一页');
 for(const el of document.querySelectorAll('[data-scene]'))el.setAttribute('aria-pressed',String(el.dataset.scene===scene));
 for(const id of ['head','next','qNext','qPrev'])$(id).disabled=!enabled;
 $('wear').disabled=!!fault;$('local').disabled=!!fault||!t.worn;$('time').disabled=!!fault;
 $('heat').disabled=!!fault;set('heat',t.heat?'解除过热':'模拟过热');$('heat').setAttribute('aria-pressed',String(t.heat));
 for(const id of ['loss','freeze'])$(id).disabled=!enabled;
 $('history').replaceChildren(...t.events.slice(0,8).map(([n,v])=>{const e=document.createElement('li'),at=document.createElement('span');at.textContent=(n/U).toFixed(1)+' ms';e.append(at,v);return e}));
 draw();
}
function enter(k){
 if(fault){note('先恢复控制器，再打开应用。');return}
 if(unit.visible)unit.end();scene=k;idx=0;up=false;
 if(!unit.worn){note('已选择'+names[k]+'，请戴上后再打开。');return}
 if(!unit.open(k==='ai'))throw Error('没有获得显示许可');
 note(({nav:'向左滑动切换路口，轻点视野查看抬头看板。',captions:'双语字幕示例 · 左右滑动查看上下句。',prompt:'可在下方输入自己的提词，左右滑动翻页。',ai:'预设识别结果，不联网、不读取相机。'})[k]);
 diag(k==='ai'?'可试试模拟过热、控制器停机，或推进时间观察授权过期。下方为虚拟时钟。':'选择“识别”后模拟停机，可观察原始请求与主机授权的区别。');
}
function page(d){if(!unit.visible||fault)return;up=false;const n=({nav:routes,captions:lines,prompt:prompts,ai:objects})[scene].length;idx=(idx+d+n)%n;unit.step(30);note(names[scene]+' · '+(idx+1)+' / '+n+'　左右滑动可翻页。')}
function dashboard(){if(unit.visible&&!fault){up=!up;unit.step(25);note(up?'正在查看抬头看板，轻点视野返回。':'已返回'+names[scene]+'。')}}
function begin(){
 fault='';up=false;unit=new PreviewBoard();loadScript();unit.wear(true);enter('nav');
 diag('切换到“识别”后模拟控制器停机，对比原始请求和主机授权。');
}
function tap(){
 if(fault){unit.recover();fault='';up=false;note('已恢复，旧内容不会自动重开。');diag('主机和实时侧已恢复。请重新打开应用。')}
 else if(!unit.worn){unit.wear(true);note('已戴稳，点击“打开应用”主动开启。')}
 else if(unit.visible){unit.end();up=false;note('已关显示。可用“推进 100 ms”观察主机释放。')}
 else enter(scene);
}
function act(f){try{f();update()}catch(e){console.error(e);canvas.width=canvas.width;set('state','启动异常');note('模型异常，请重置：'+e.message);set('health','运行异常');$('health').classList.add('bad')}}
function on(id,f){$(id).onclick=()=>act(f)}
on('reset',()=>{clearPhoto();$('profile').selectedIndex=0;$('light').value=100;canvas.style.opacity=1;$('bg').value='city';$('stage').classList.remove('black');size();begin()});
for(const el of document.querySelectorAll('[data-scene]'))el.onclick=()=>act(()=>enter(el.dataset.scene));
on('wear',()=>{up=false;unit.wear(!unit.worn);note(unit.worn?'佩戴稳定。需要主动打开应用。':'已摘下：许可关闭，主机请求已撤销。')});
on('head',dashboard);on('tap',tap);on('next',()=>page(1));on('qNext',()=>page(1));on('qPrev',()=>page(-1));on('qDash',()=>unit.visible?dashboard():tap());
on('time',()=>{unit.step(100);note('虚拟时间已推进至 '+Math.round(unit.now/U)+' ms。')});
on('apply',()=>{loadScript();up=false;note('本页临时提词已更新，共 '+prompts.length+' 页。')});
on('local',()=>{
 if(unit.visible)unit.end();up=false;unit.step(280);const before=unit.hostCalls;unit.touch();
 if(!unit.level[21]||unit.hostCalls!==before)throw Error('轻反馈异常');
 diag('轻反馈引脚已拉高，主机新增请求 0 次。推进时间可看到它自动结束。');note('实时侧独立反馈 · 无需打开 Linux 会话。');
});
on('heat',()=>{unit.setHeat(!unit.heat);diag(unit.heat?'温控信号生效，高性能许可撤销，识别降级为 CPU 策略。':'限制已解除。等待 500 ms 冷却并重新发起识别，才有机会再次提速。')});
on('freeze',()=>{const before=unit.now,original=unit.fast;const a=unit.freeze();fault='halt';up=false;
 diag(`ARM 停止 ${Math.round((unit.now-before)/U)} ms，原始显示请求${a.permit?'仍为高':'已低'}。${original&&a.raw?'性能引脚仍高，主机已独立撤销授权。':'保护模型已关闭显示。'} 点“恢复控制器”复位会话。`);note('控制器停机 · 已关闭显示。');
});
on('loss',()=>{unit.lose();fault='loss';up=false;diag('停止主机应答，虚拟时钟推进 450 ms。到期后由实时侧关闭显示，不能靠旧应答重开。');note('主机失联，点击恢复后重新打开应用。')});
function resize(){size();draw()}
function immerse(){const active=document.body.classList.toggle('immersive');$('expand').lastElementChild.textContent=active?'退出':'沉浸';$('expand').setAttribute('aria-pressed',String(active));resize();requestAnimationFrame(resize)}
on('expand',immerse);
window.addEventListener('resize',resize);document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&document.body.classList.contains('immersive'))immerse();
 if(['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName))return;
 if(e.key==='ArrowRight')act(()=>page(1));if(e.key==='ArrowLeft')act(()=>page(-1));
});
let touch=null;const stage=$('stage');
stage.addEventListener('pointerdown',e=>{if(e.target.closest('button'))return;touch=[e.clientX,e.clientY,e.pointerId];stage.setPointerCapture(e.pointerId)});
stage.addEventListener('pointercancel',()=>touch=null);
stage.addEventListener('pointerup',e=>{if(!touch||touch[2]!==e.pointerId)return;const dx=e.clientX-touch[0],dy=e.clientY-touch[1];touch=null;
 if(Math.abs(dx)>32&&Math.abs(dx)>Math.abs(dy))act(()=>page(dx<0?1:-1));
 else if(Math.hypot(dx,dy)<13)act(()=>unit.visible?dashboard():tap());
});
$('profile').onchange=resize;$('light').oninput=()=>canvas.style.opacity=$('light').value/100;
function clearPhoto(){const p=$('photo');p.hidden=true;p.removeAttribute('src');if(photoURL)URL.revokeObjectURL(photoURL);photoURL=null;$('choose').value='';$('town').style.visibility='visible'}
$('bg').onchange=()=>{clearPhoto();stage.classList.toggle('black',$('bg').value==='dark')};
on('clearPhoto',()=>{clearPhoto();$('bg').value='city';stage.classList.remove('black')});
$('choose').onchange=()=>{const f=$('choose').files[0];if(!f)return;
 if(!['image/jpeg','image/png','image/webp'].includes(f.type)||f.size>12*1024*1024){note('请使用小于 12 MB 的 JPG、PNG 或 WebP。');return}
 clearPhoto();$('bg').value='city';stage.classList.remove('black');const p=$('photo');
 p.onerror=()=>{clearPhoto();note('此浏览器无法读取所选图片。')};p.onload=()=>{p.hidden=false;$('town').style.visibility='hidden';note('仅在本页临时显示所选背景。')};photoURL=URL.createObjectURL(f);p.src=photoURL;
};
let camSession=null,token=0,asking=false;
function stopCamera(msg){
 const had=!!camSession||asking;token++;asking=false;
 if(camSession)for(const t of camSession.getTracks())t.stop();
 camSession=null;$('live').srcObject=null;$('live').hidden=true;$('stopCam').hidden=true;
 set('cam','开启后置相机背景');
 if(had||msg)set('camInfo',msg||'相机已停止，未保存任何画面。');
}
$('stopCam').onclick=()=>stopCamera();
$('cam').onclick=async()=>{
 if(camSession||asking){stopCamera();return}
 if(!unit?.worn||fault){set('camInfo','先恢复控制器并模拟戴上眼镜，再开启相机。');return}
 if(!navigator.mediaDevices?.getUserMedia){stopCamera('当前浏览器未提供相机接口，仍可使用本地照片。');return}
 const id=++token;asking=true;set('cam','取消相机请求');set('camInfo','正在等待相机授权…');
 try {
  const feed=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{exact:'environment'},width:{ideal:1280},height:{ideal:720}}});
  if(id!==token||document.hidden||!unit.worn||fault){
   feed.getTracks().forEach(t=>t.stop());
   if(id===token)stopCamera('页面不在前台或已摘下，相机请求已取消。');return;
  }
  camSession=feed;asking=false;stage.classList.remove('black');clearPhoto();$('bg').value='city';
  const v=$('live');v.muted=true;v.srcObject=feed;v.hidden=false;$('stopCam').hidden=false;
  feed.getTracks().forEach(t=>t.onended=()=>{if(id===token)stopCamera('相机已中断，已恢复插画。')});
  set('cam','关闭相机');set('camInfo','相机已开启，仅本地显示。导航、识别等内容仍是预设示例。');await v.play();
 } catch(e) {if(id===token)stopCamera('无法使用相机或未获授权。可以选本地照片，或继续使用插画。')}
};
for(const id of ['reset','clearPhoto','wear','loss','freeze','local','tap'])$(id).addEventListener('click',()=>stopCamera(),true);
$('choose').addEventListener('change',()=>stopCamera(),true);$('bg').addEventListener('change',()=>stopCamera(),true);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopCamera()});
window.addEventListener('pagehide',()=>{stopCamera();clearPhoto()});
act(()=>{size();begin()});
