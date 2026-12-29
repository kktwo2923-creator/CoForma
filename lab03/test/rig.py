"""Virtual time and a real child, NOT suspend-to-RAM. No power sysfs calls."""
import json
import os
from pathlib import Path
import select
import signal
import sys
import time
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'lab02'/'test'))
from run_model import BOOT, ON, OFF, child, line, packet, Interlock
from linux_service import OPEN, READY, KEEP, DONE, DROP, PING

WAKE, AWAKE = 7, 8
ABSENT, STANDBY, LIGHT, APP, PERFORMANCE = range(5)
DOWN, STARTING, PREPARING, SERVING, GRACE = range(5)
OUTPUTS = {19:'fast', 20:'host', 21:'buzz', 22:'beat', 25:'gate'}


def signal_child(worker, stop):
    """Signal only the child created by run_case and confirm the kernel event."""
    sig = signal.SIGSTOP if stop else signal.SIGCONT
    flag = os.WUNTRACED if stop else os.WCONTINUED
    worker.send_signal(sig)
    end = time.monotonic()+2
    while time.monotonic()<end:
        pid,status=os.waitpid(worker.pid, flag | os.WNOHANG)
        if pid:
            assert pid==worker.pid
            if stop:
                assert os.WIFSTOPPED(status) and os.WSTOPSIG(status)==sig
            else:
                assert os.WIFCONTINUED(status)
            return
        select.select([],[],[],0.001)
    raise TimeoutError('no kernel acknowledgement for '+str(sig))


@contextmanager
def run_case(board, tail=250, always=False):
    with child([sys.executable,'-B',str(ROOT/'lab03/host/power_host.py')]) as host:
        case=Rig(board,host,tail,always)
        try:
            yield case
        finally:
            if case.stopped:
                signal_child(host,False)  # allow a clean exit; outside observation window


class Rig:
    def __init__(self,board,host,tail,always):
        self.host=host
        self.board=board
        self.always=always
        self.tail=tail
        self.stopped=False
        self.steps=[]
        self.edges=[]
        self.mon=Interlock()
        self.level={pin:0 for pin in OUTPUTS}
        self.now=0
        self.seq=0
        self.beat=0
        self.transitions=[]
        self.pending_drop=False
        self.drop_checks=[]
        assert self.status()['state']=='idle'
        if not always:self.switch(True)
        assert not self.step('boot',5,boot=BOOT,tail=tail)
        assert self.s['irq']['svc']==1 and self.s['irq']['pend']>0
        assert self.s['irq']['tick']>=4 and self.s['demand']==ABSENT

    def switch(self,stop,ns=0):
        if self.stopped==stop:return
        signal_child(self.host,stop)
        self.stopped=stop
        self.transitions.append([ns,'stopped' if stop else 'continued'])
        if not stop:self.drain('next_wake')

    def drain(self,when):
        if not self.pending_drop:return
        assert not self.answer(self.pending_drop)
        status=self.status()
        assert status['state']=='idle' and status['beat']==0
        self.drop_checks.append([self.pending_drop.hex(),when,status])
        self.pending_drop=False

    def request(self,command):
        assert not self.stopped
        return line(self.host,command)

    def status(self):
        return json.loads(self.request(b'status'))

    def answer(self,raw):
        arg=b'done' if raw=='done' else raw.hex().encode()
        data=self.request(arg)
        return bytes.fromhex(data.decode()) if data!=b'-' else b''

    def step(self,label,ms,level=None,rx=b'',halt=False,**extra):
        q={'us':ms*1000,**extra}
        if level:q['level']=level
        if rx:q['rx']=rx.hex()
        if halt:q['halt']=True
        start=self.now
        s=json.loads(line(self.board,json.dumps(q).encode()))
        edges=[]
        while 'edge' in s:
            ns,high=s['edge'];edges.append([ns,high])
            if not self.always:self.switch(not high,ns)
            s=json.loads(line(self.board,b'{"ack":true}'))
        observed=[ [t,v] for t,p,v in s['pins'] if p==20 and (v or t>1000000) ]
        assert observed==edges
        self.now=s['ns']
        assert start+ms*1000000<=self.now<=start+ms*1000000+2000
        if halt:assert s['count']==self.s['count'] and not s['pins']
        for ns,pin,val in s['pins']:
            self.level[pin]=val
            if pin in (22,25):self.mon.edge(ns,pin,val)
            self.edges.append([ns,pin,val])
        self.mon.advance(self.now)
        assert all(self.level[i]==s[key] for i,key in OUTPUTS.items()),s
        assert not s['failed'] and s['host']==(s['link']!=DOWN)
        assert s['gate']==(s['link']==SERVING) and s['fast']==(s['demand']==PERFORMANCE)
        assert not s['gate'] or s['host']
        assert not s['buzz'] or (s['demand']==LIGHT and not s['gate'])
        assert not s['fast'] or (s['gate'] and not s['capped'])
        if not halt:assert s['gate']==self.mon.high
        self.s=s
        assert self.always or self.stopped!=bool(s['host'])
        raw=bytes.fromhex(s['tx'])
        if raw and raw==packet(DROP,self.seq):
            assert not self.pending_drop
            self.pending_drop=raw
            if not self.stopped:self.drain('immediate')
        self.steps.append(dict(label=label,begin=start,cmd=q,protected=int(self.mon.high),
                               worker_stopped=int(self.stopped),**s))
        return bytes.fromhex(s['tx'])

    def idle(self,ms,label='idle'):
        while ms:
            n=min(ms,1000)
            assert not self.step(label,n)
            ms-=n

    def fit(self):
        assert not self.step('wear',95,level={**ON,4:0,6:0})
        assert self.s['demand']==STANDBY and not self.s['host']

    def tap(self):
        self.seq+=1
        out=self.step('tap',6,level={4:1})
        assert out==packet(WAKE,self.seq) and self.s['link']==STARTING
        assert not self.s['gate'] and not self.stopped
        return out

    def open(self,fast=False):
        before=self.seq
        reply=self.answer(self.tap())
        assert reply==packet(AWAKE,self.seq)
        state=self.status()
        assert state['cards']==before and state['state']=='awake'
        req=self.step('service_up',6,level={4:0,7:int(fast)},rx=reply)
        assert req==packet(OPEN,self.seq) and self.s['link']==PREPARING
        assert not self.s['gate'] and not self.s['fast']
        ready=self.answer(req)
        assert ready==packet(READY,self.seq)
        assert not self.step('card',4,rx=ready)
        assert self.status()['cards']==self.seq and self.s['link']==SERVING
        self.beat=0

    def finish(self):
        reply=self.answer('done')
        assert reply==packet(DONE,self.seq)
        assert not self.step('done',5,rx=reply,level={7:0})
        assert not self.s['gate'] and not self.s['fast']

    def result(self):
        assert not self.s['host'] and not self.s['gate'] and not self.mon.high
        if self.pending_drop:
            assert self.stopped
            signal_child(self.host,False)  # audit only, outside model interval
            self.stopped=False
            self.drain('after_window')
        return dict(tail_ms=self.tail,always_running=self.always,events=self.steps,
                    confirmed_signals=self.transitions,protection=self.mon.edges,
                    drops=self.drop_checks)
