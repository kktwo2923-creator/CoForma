'use strict';
// Line-oriented deterministic driver for an unmodified rp2040js model.
// No USB, flash, network, debugger or device access. Time is virtual.
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');
const assert = require('node:assert/strict');
const pkg = process.argv[3] ? path.resolve(process.argv[3]) : 'rp2040js';
if (process.argv[3]) {
  const info=JSON.parse(fs.readFileSync(path.join(pkg, 'package.json'),'utf8'));
  assert.equal(info.name, 'rp2040js');
  assert.equal(info.version, '1.4.4');
}
const {RP2040} = require(pkg);
const image = fs.readFileSync(process.argv[2]);
const BASE = 0x20000000, LIMIT = 0x40000;
assert(image.length > 192 && image.length < LIMIT, 'image size');
assert.equal(image.readUInt32LE(), BASE + LIMIT);
for (const i of [1, 3, 11, 14, 15]) {
  const v = image.readUInt32LE(i*4);
  assert((v & 1) && v >= BASE+192 && v < BASE+image.length, 'bad vector '+i);
}
let rp, core, clock, irq, pins, tx, count, idle, epoch;
let transition=null, deadline=null, hostHigh=false;
function reset(boot) {
  rp = new RP2040(); core = rp.core; clock = rp.clock;
  irq = {svc:0, pend:0, tick:0}; count=0; idle=0; epoch=boot;
  assert(Number.isInteger(boot) && boot>=0 && boot<=0xffffffff);
  rp.logger = {debug(){},info(){},warn(...m){throw Error(m.join(' '))},error(...m){throw Error(m.join(' '))}};
  rp.onBreak = code => { throw Error('firmware break #'+code+' PC='+core.PC.toString(16)) };
  rp.sram.set(image);
  rp.sramView.setUint32(LIMIT, boot, true); // external boot-generation input
  core.VTOR = BASE; core.reset();
  assert.equal(rp.clkSys,125000000);
  const handle = core.exceptionEntry.bind(core);
  core.exceptionEntry = n => {
    const label = {11:'svc',14:'pend',15:'tick'}[n];
    if (!label) throw Error('unexpected exception '+n);
    ++irq[label]; return handle(n);
  };
  for (const pin of [19,20,21,22,25]) rp.gpio[pin].addListener(value=>{
    if (value === 0 || value === 1) {
      pins.push([clock.nanos,pin,value]);
      if (pin===20 && (value===1 || hostHigh)) transition=[clock.nanos,value];
      if (pin===20) hostHigh=!!value;
    }
  });
  rp.uart[0].onByte = b => tx.push(b);
}
function advance(us, halt) {
  assert(Number.isInteger(us) && us>=0 && us<=2000000);
  const until=deadline ?? (clock.nanos+us*1000);
  deadline=until;
  if (halt) { clock.tick(us*1000); return; }
  let budget=5e6;
  while (clock.nanos < until && !transition) {
    if (--budget <= 0) throw Error('no progression: PC='+core.PC.toString(16));
    if (core.waiting) {
      // SysTick in 1.4.4 marks itself pending but doesn't clear waiting like
      // an external IRQ. Use the model's own interrupt arbitration after WFI.
      if (core.interruptsUpdated && core.checkForInterrupts()) core.waiting = false;
      if (core.waiting) {
        const delta=Math.min(clock.nanosToNextAlarm, until-clock.nanos);
        assert(delta>=0 && Number.isFinite(delta));
        clock.tick(delta); idle+=delta;
        continue;
      }
    }
    assert(core.PC>=BASE && core.PC<BASE+image.length,'PC outside image '+core.PC.toString(16));
    const cycles = core.executeInstruction();
    clock.tick(8 * cycles);
    ++count;
  }
}
function begin(q) {
  pins=[];tx=[];
  if ('boot' in q) {
    hostHigh=false;
    assert(Number.isInteger(q.tail) && q.tail>=0 && q.tail<=2000);
    reset(q.boot);
    rp.sramView.setUint32(LIMIT+4, q.tail, true);
  }
  assert(rp,'reset first');
  for (const [n,v] of Object.entries(q.level||{})) {
    assert([2,3,4,5,6,7,8,9,10].includes(+n) && [0,1].includes(v));
    rp.gpio[+n].setInputValue(!!v);
  }
  if(q.rx) {
    const uart=rp.uart[0];
    assert(uart.enabled && uart.rxEnabled && uart.fifosEnabled);
    for (const b of Buffer.from(q.rx,'hex')) {
      assert(!uart.rxFIFO.full,'test driver overran the RX FIFO');
      uart.feedByte(b);
    }
  }
}
function request(q) {
  if (transition) {
    assert(q.ack===true && Object.keys(q).length===1);
    transition=null;
  } else {
    assert(!q.ack && deadline===null);
    begin(q);
  }
  advance(q.us||0,!!q.halt);
  // Stop at the instruction containing the edge. Python observes SIGSTOP or
  // SIGCONT on its own child before acknowledging and finishing the step.
  if (transition) return {edge:transition};
  deadline=null;
  const s=rp.sramView.getUint32(LIMIT+8,true);
  return {ns:clock.nanos,epoch,irq,count,idle,pins,gate:rp.gpio[25].value,beat:rp.gpio[22].value,
          fast:rp.gpio[19].value,host:rp.gpio[20].value,buzz:rp.gpio[21].value,
          demand:s&255,link:(s>>>8)&255,capped:(s>>>16)&1,failed:(s>>>17)&1,
          baud:rp.uart[0].baudRate,tx:Buffer.from(tx).toString('hex')};
}
const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
rl.on('line',line=>{
  try { process.stdout.write(JSON.stringify(request(JSON.parse(line)))+'\n'); }
  catch(e) { console.error(e.stack); process.exit(1); }
});
