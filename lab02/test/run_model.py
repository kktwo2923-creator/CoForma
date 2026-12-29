"""Run a Thumb image under rp2040js with an independent Python service."""
import hashlib
import json
import os
from pathlib import Path
import select
import struct
import subprocess as sp
import sys
import termios
import time
import signal
from contextlib import contextmanager
from monitor import Interlock, self_test

HERE = Path(__file__).resolve().parent
HOST = HERE.parent / 'host'
sys.path.insert(0, str(HOST))
import serial_host as wire
from linux_service import encode, OPEN, READY, KEEP, DROP, DONE, PING

BOOT = 0x12347e7d    # force both escaped values on every request and response
ON = {2:1, 3:1, 5:1}
OFF = {2:0, 3:0}


@contextmanager
def child(cmd):
    p = sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0)
    try:
        yield p
        p.stdin.close()
        assert p.wait(timeout=4)==0, cmd[0]
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=3)
        p.stdin.close()
        p.stdout.close()


def line(p, data):
    assert p.stdin.write(data+b'\n') == len(data)+1
    if not select.select([p.stdout], [], [], 8)[0]:
        raise TimeoutError('isolated bridge stalled')
    result = p.stdout.readline()
    assert result.endswith(b'\n'), 'bridge stopped unexpectedly'
    return result.strip()


def packet(op, seq=1, pulse=0, boot=BOOT):
    return wire.frame(encode(op, (boot, seq), pulse))


class Test:
    def __init__(self, node, host, boot=BOOT):
        self.node, self.host = node, host
        self.record = []
        self.monitor = Interlock()
        self.now = 0
        self.level = {}
        self.step('reset', 5000, boot=boot)
        assert self.last['irq']['svc']==1 and self.last['irq']['tick']>=4
        assert self.last['irq']['pend'] and 115000 < self.last['baud'] < 115400
        assert self.last['gate']==0 and self.last['beat']==0

    def step(self, name, us, rx=b'', level=None, halt=False, boot=None):
        args = {'us':us}
        if rx: args['rx'] = rx.hex()
        if level: args['level'] = level
        if halt: args['halt'] = True
        if boot is not None: args['boot'] = boot
        start = self.now
        s=json.loads(line(self.node, json.dumps(args).encode()))
        for ns,pin,value in s['pins']:
            self.monitor.edge(ns,pin,value)
        self.monitor.advance(s['ns'])
        assert self.monitor.level[25] == s['gate'] and self.monitor.level[22] == s['beat']
        assert start+us*1000 <= s['ns'] <= start+us*1000+2000, name
        if halt:
            assert s['count']==self.last['count'] and not s['pins']
        self.now, self.last = s['ns'],s
        self.record.append(dict(event=name, start_ns=start, command=args, **s,
                                protected=int(self.monitor.high)))
        self.level.update(level or {})
        return bytes.fromhex(s['tx'])

    def off(self):
        assert not self.last['gate'] and not self.monitor.high, self.record[-1]

    def lit(self):
        assert self.last['gate'] and self.monitor.high, self.record[-1]

    def quiet(self, since):
        assert not any(pin==25 and value for r in self.record[since:] for ns,pin,value in r['pins'])
        self.off()

    def fit(self):
        assert not self.step('fit',95000,level={**ON,4:0})
        self.off()

    def ask(self, seq=1, boot=BOOT):
        out = self.step('click',6000,level={4:1})
        assert out == packet(OPEN,seq,boot=boot), out.hex()
        self.off()
        return out

    def respond(self, request):
        replies=b''
        # Split across the escape in the boot ID and forward to a real subprocess.
        for piece in (request[:6],request[6:]):
            text = line(self.host, piece.hex().encode())
            if text != b'-': replies+=bytes.fromhex(text.decode())
        return replies

    def feed(self, name, data):
        tx=b''
        for pos in range(0,len(data),8):
            tx += self.step(name,1500,data[pos:pos+8],{4:0})
        assert not tx,tx.hex()

    def start(self):
        self.fit()
        ready=self.respond(self.ask())
        assert ready==packet(READY)
        self.feed('ready_fragment', ready)
        self.lit()
        return ready

    def remove(self):
        out=self.step('remove',5000,level=OFF)
        self.off()
        return out

    def report(self):
        self.off()
        out={'events':self.record, 'external_model':self.monitor.edges}
        if hasattr(self, 'pre_reset'):
            out['before_reset']=self.pre_reset
        return out


def normal(t):
    t.start()
    for i in range(1,6):
        data=b''
        for _ in range(13):
            data+=t.step('live',10000)
            t.lit()
            if data and data.endswith(b'\x7e') and len(data)>1: break
        assert data==packet(PING,pulse=i),data.hex()
        keep=t.respond(data)
        assert keep==packet(KEEP,pulse=i)
        t.feed('keep_fragment',keep)
        t.lit()
    assert t.remove()==packet(DROP)
    assert not t.respond(packet(DROP))
    t.fit()
    t.feed('new_session', t.respond(t.ask(2)))
    t.lit()
    assert t.remove()==packet(DROP,2)


def invalid_inputs(t):
    for pins in ({2:1,3:0,5:1},{2:0,3:1,5:1},{2:1,3:1,5:0}):
        assert not t.step('invalid_fit',93000,level={**pins,4:0})
        assert not t.step('ignored_click',5000,level={4:1})
    assert not t.step('button_held_across_fit',101000,level=ON)
    assert not t.step('release_too_short',5000,level={4:0})
    assert not t.step('bounce',20000,level={4:1})
    t.quiet(0)


def stale_after_wear(t):
    t.fit()
    old=t.respond(t.ask())
    assert t.remove()==packet(DROP)
    t.fit()
    ready=t.respond(t.ask(2))
    assert ready==packet(READY,2)
    t.feed('old_ready',old)
    t.quiet(0)
    t.feed('correct_ready',ready)
    t.lit()
    assert t.step('contact_lost',6000,level={3:0})==packet(DROP,2)
    t.off()


def request_timeout(t):
    t.fit()
    ready=t.respond(t.ask())
    assert t.step('no_ready',706000)==packet(DROP)
    t.feed('late_ready',ready)
    t.quiet(0)


def no_host(t):
    t.start()
    p=t.step('lost_host',140000)
    assert p==packet(PING,pulse=1)
    t.lit()
    assert t.step('no_reply',280000)==packet(DROP)
    t.off()
    start=len(t.record)
    t.feed('late_keep',t.respond(p))
    t.quiet(start)


def line_noise(t):
    t.fit()
    ready=t.respond(t.ask())
    crc_bad=bytearray(ready);crc_bad[-2]^=1
    for bad in [b'\x11\xff\x7e\x7d\x01'+ready[1:], ready[:6]+ready[7:],
                b'\x7e'+b'x'*83+b'\x7e', crc_bad, ready[:-1]+b'\x7d\x7e',
                packet(KEEP,pulse=1),packet(READY,boot=BOOT+1)]:
        t.feed('noise',bad)
    t.quiet(0)
    t.feed('resync',ready)
    t.lit()
    t.feed('done',packet(DONE))
    t.off()


def simultaneous(t):
    t.fit()
    ready=t.respond(t.ask())
    assert t.step('ready_plus_remove',7000,rx=ready,level=OFF)==packet(DROP)
    t.quiet(0)


def wrong_pulse(t):
    t.start()
    p=t.step('ping',117000)
    assert p==packet(PING,pulse=1)
    t.feed('wrong_echo',packet(KEEP,pulse=2))
    assert t.step('stale',302000)==packet(DROP)
    t.off()


def fault(t):
    t.start()
    assert t.step('valid_low',6000,level={5:0})==packet(DROP)
    t.off()
    start=len(t.record)
    assert not t.step('sensor_recovers',150000,level={5:1})
    t.quiet(start)


def cpu_freeze(t):
    t.start()
    assert not t.step('steady',33000)
    t.lit()
    assert not t.step('halt_before_limit',12000,halt=True)
    t.lit()
    assert not t.step('halt_past_limit',45000,halt=True)
    # Key negative control: raw pin remains high, modelled external path trips.
    assert t.last['gate']==1 and not t.monitor.high and t.monitor.latched
    assert t.monitor.edges[-1][2]=='timeout'
    assert t.step('resume',8000)==packet(DROP)
    t.off()
    start=len(t.record)
    assert not t.step('no_auto_restart',115000)
    t.quiet(start)
    t.feed('new_session',t.respond(t.ask(2)))
    t.lit()
    assert t.remove()==packet(DROP,2)


def short_stall(t):
    t.start()
    t.step('short_interruption',12000,halt=True)
    assert t.step('missed_poll',7000)==packet(DROP)
    t.off()
    assert t.monitor.edges[-1][2]=='request_low'


def stale_boot(t):
    t.fit()
    old=t.respond(t.ask())
    t.off()
    # No live permit before reset, so no edge ambiguity in the trace.
    previous = t.report()
    t.__init__(t.node,t.host,BOOT+1)
    t.pre_reset = previous
    t.fit()
    assert not t.respond(t.ask(boot=BOOT+1)), 'host must rebind explicitly'
    t.feed('prior_boot',old)
    assert t.step('expire',713000)==packet(DROP,boot=BOOT+1)
    t.quiet(0)


def pty_roundtrip(t):
    master, slave=os.openpty()
    try:
        original=termios.tcgetattr(slave)
        tty=sp.Popen([sys.executable,'-B',str(HOST/'serial_host.py'),'--tty',os.ttyname(slave)])
        os.set_blocking(master,False)
        def answer(req,expected):
            wire.write_all(master,req)
            received=b''
            until=time.monotonic()+3
            while len(received)<len(expected):
                left=until-time.monotonic()
                if left<=0 or not select.select([master],[],[],left)[0]:
                    raise TimeoutError('tty reply')
                received+=os.read(master,64)
            assert received==expected
            return received
        try:
            deadline=time.monotonic()+3
            while termios.tcgetattr(slave)==original:
                assert time.monotonic()<deadline and tty.poll() is None
                select.select([],[],[],0.005)
            t.fit()
            t.feed('pty_ready',answer(t.ask(),packet(READY)))
            t.lit()
            p=t.step('pty_ping',115000)
            assert p==packet(PING,pulse=1)
            t.feed('pty_keep',answer(p,packet(KEEP,pulse=1)))
            t.lit()
            assert t.step('pty_next',110000)==packet(PING,pulse=2)
            assert t.remove()==packet(DROP)
            tty.send_signal(signal.SIGINT)
            assert tty.wait(timeout=3)==0 and termios.tcgetattr(slave)==original
        finally:
            if tty.poll() is None:
                tty.kill();tty.wait(timeout=3)
    finally:
        os.close(master);os.close(slave)


CASES=[normal, invalid_inputs, stale_after_wear, request_timeout, no_host, line_noise,
       simultaneous, wrong_pulse, fault, cpu_freeze, short_stall, stale_boot, pty_roundtrip]

if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    if len(sys.argv) not in (3,4):sys.exit('run_model.py MODEL.bin RESULT.json [rp2040js directory]')
    image=Path(sys.argv[1]).resolve()
    self_test()
    reports={}
    with child(['node',str(HERE/'board.cjs'),str(image),*sys.argv[3:]]) as node:
        for fn in CASES:
            with child([sys.executable,'-B',str(HOST/'serial_host.py'),'--bridge']) as host:
                lab=Test(node,host)
                fn(lab)
                reports[fn.__name__]=lab.report()
                print('PASS',fn.__name__,lab.last['irq'],'gate',lab.last['gate'],flush=True)
    result=dict(schema=1, clock='virtual-ns', window_ns=25000000,
                model_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),cases=reports)
    Path(sys.argv[2]).write_text(json.dumps(result,separators=(',',':'))+'\n')
    print('PASS',len(reports),'scenarios')
