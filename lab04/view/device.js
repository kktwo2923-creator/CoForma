// CoForma preview: ARM actually runs. Host, HUD and external timer are JS models.
const BOOT=0x12347e7d, U=1000000;
function crc16(a){let c=65535;for(const x of a){c^=x<<8;for(let i=0;i<8;i++)c=((c<<1)^((c&32768)?4129:0))&65535}return c}
function encode(op,seq,n=0){
  const raw=new Uint8Array(16),v=new DataView(raw.buffer);raw.set([71,76,1,op]);
  v.setUint32(4,BOOT,true);v.setUint32(8,seq,true);v.setUint32(12,n,true);
  const c=crc16(raw),out=[126];for(const x of [...raw,c>>8,c&255]){if(x===126||x===125)out.push(125,x^32);else out.push(x)}
  return out.concat(126);
}
class PreviewBoard {
  constructor(){
    const rp=this.rp=new RP2040();this.c=rp.core;this.clock=rp.clock;
    this.events=[];this.edgeLog=[];this.ticks=0;this.switches=0;this.count=0;
    this.link=true;this.worn=false;this.heat=false;this.hostState='idle';this.generation=0;this.pulse=0;
    this.frame=null;this.esc=false;this.hostCalls=0;this.invalid=0;this.pending=[];
    this.level={19:0,20:0,21:0,22:0,25:0};this.panelUntil=0;this.perfUntil=0;this.used=0;
    rp.logger={debug(){},info(){},warn(...args){throw Error(args.join(' '))},error(...args){throw Error(args.join(' '))}};
    rp.onBreak=code=>{throw Error('ARM break '+code)};
    rp.sram.set(rom);rp.sramView.setUint32(0x40000,BOOT,true);rp.sramView.setUint32(0x40004,250,true);
    this.c.VTOR=0x20000000;this.c.reset();
    const irq=this.c.exceptionEntry.bind(this.c);
    this.c.exceptionEntry=n=>{if(n===15)this.ticks++;if(n===14)this.switches++;return irq(n)};
    for(const p of [19,20,21,22,25])rp.gpio[p].addListener(v=>{if(v<2)this.edge(p,v)});
    rp.uart[0].onByte=x=>this.byte(x);
    this.step(5);if(!this.ticks||!this.switches)throw Error('RTOS not running');
  }
  get now(){return this.clock.nanos}
  get visible(){return !!(this.worn&&this.level[25]&&this.panelUntil>this.now)}
  get fast(){return !!(this.visible&&this.level[19]&&this.perfUntil>this.now)}
  get state(){return this.rp.sramView.getUint32(0x40008,true)}
  log(text,ns=this.now){this.events.unshift([ns,text]);this.events.length=Math.min(this.events.length,32)}
  expire(t){
    if(this.perfUntil&&t>=this.perfUntil){this.log('主机撤销性能许可',this.perfUntil);this.perfUntil=0}
    if(this.panelUntil&&t>=this.panelUntil){this.log('保护计时到期，显示关闭',this.panelUntil);this.panelUntil=0}
  }
  edge(p,v){
    const n=this.now;this.expire(n);if(this.level[p]===v)return;this.level[p]=v;
    this.edgeLog.push([n,p,v]);if(this.edgeLog.length>1024)this.edgeLog.shift();
    if(p===20){if(v)this.hostCalls++;else this.perfUntil=0;this.log(v?'RT 请求主机':'RT 释放主机')}
    if(p===21&&v)this.log('RT 独立轻反馈');
    if(p===25){this.panelUntil=v?n+25*U:0;if(!v)this.perfUntil=0;this.log(v?'显示许可开启':'显示许可关闭')}
    if(p===19){
      if(!v){this.perfUntil=0;this.log('性能请求结束')}
      else if(this.hostState==='app'&&this.level[20]&&this.visible&&this.generation>this.used){
        this.used=this.generation;this.cap=n+1000*U;this.perfUntil=n+25*U;this.log('主机授予短时性能许可');
      }
    }
    if(p===22){if(this.panelUntil)this.panelUntil=n+25*U;if(this.perfUntil)this.perfUntil=Math.min(this.cap,n+25*U)}
  }
  byte(x){
    if(x===126){const a=this.frame;this.frame=[];const skip=this.esc;this.esc=false;
      if(a&&a.length===18&&!skip&&crc16(a.slice(0,16))===(a[16]<<8|a[17]))this.receive(new Uint8Array(a));
      else if(a&&a.length)this.invalid++;
    }else if(this.frame){
      if(this.frame.length>=18){this.frame=null;this.invalid++}
      else if(this.esc){if(x===93||x===94)this.frame.push(x^32);else this.frame=null;this.esc=false}
      else if(x===125)this.esc=true;else this.frame.push(x);
    }
  }
  receive(a){
    if(!this.link)return;
    const d=new DataView(a.buffer),op=a[3],seq=d.getUint32(8,true),n=d.getUint32(12,true);
    if(a[0]!==71||a[1]!==76||a[2]!==1||d.getUint32(4,true)!==BOOT||!seq)return;
    if(op===7&&seq>this.generation&&!n){this.generation=seq;this.hostState='awake';this.pulse=0;this.pending.push(encode(8,seq));this.log('WAKE · 主机已应答')}
    else if(seq===this.generation){
      if(op===1&&this.hostState==='awake'&&!n){this.hostState='app';this.pending.push(encode(2,seq));this.log('OPEN · 内容已准备')}
      if(op===6&&this.hostState==='app'&&n===this.pulse+1){this.pulse=n;this.pending.push(encode(3,seq,n))}
      if(op===5&&!n){this.hostState='idle';this.log('DROP · 旧会话结束')}
    }
  }
  step(ms,halt=false){
    if(!Number.isInteger(ms)||ms<=0||ms>1200)throw RangeError('step');
    const end=this.now+ms*U,c=this.c,clk=this.clock,uart=this.rp.uart[0];
    if(halt){clk.tick(ms*U);this.expire(this.now);return}
    let budget=3500000;
    while(this.now<end){
      if(--budget<0)throw Error('ARM stalled');
      if(this.pending.length&&uart.rxFIFO.empty){
        for(const x of this.pending.shift()){if(uart.rxFIFO.full)throw Error('UART overflow');uart.feedByte(x)}
      }
      if(c.waiting){
        if(c.interruptsUpdated&&c.checkForInterrupts())c.waiting=false;
        if(c.waiting){clk.tick(Math.min(clk.nanosToNextAlarm,end-this.now));continue}
      }
      if(c.PC<0x20000000||c.PC>=0x20000000+rom.length)throw Error('Bad PC');
      const n=c.executeInstruction();clk.tick(8*n);this.count++;
    }
    this.expire(this.now);
    if(this.state&0x20000)throw Error('UART queue full');
  }
  pin(n,v){this.rp.gpio[n].setInputValue(!!v)}
  wear(v){this.worn=v;for(const n of [2,3,5])this.pin(n,v);this.pin(4,false);this.pin(6,false);this.pin(7,false);this.step(v?95:7);this.log(v?'佩戴稳定':'已摘下')}
  touch(){this.pin(6,true);this.step(5);this.pin(6,false);this.step(22)}
  open(high=false){this.pin(7,high);this.pin(4,false);this.step(25);this.pin(4,true);this.step(5);this.pin(4,false);this.step(14);return this.visible}
  end(){if(this.link&&this.hostState==='app'){this.pending.push(encode(4,this.generation));this.hostState='idle';this.pin(7,false);this.step(6)}}
  setHeat(v){this.heat=v;this.pin(8,v);this.step(4);this.log(v?'过热 · 禁止提速':'告警解除 · 冷却 500 ms')}
  freeze(){this.log('停止执行 ARM 指令');this.step(55,true);return {raw:!!this.level[19],fast:this.fast,gate:this.visible,permit:!!this.level[25]}}
  lose(){this.log('主机停止应答');this.link=false;this.pending=[];this.step(450);this.log('失联测试结束')}
  recover(){this.link=true;this.hostState='idle';this.pending=[];this.step(115);this.log('链路恢复，需主动重开')}
}
