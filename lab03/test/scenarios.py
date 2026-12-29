"""Test-only stimuli. GPIO inputs are synthetic, not measured temperatures."""
from rig import (ON, OFF, packet, WAKE, AWAKE, OPEN, READY, PING, DROP, KEEP,
                 ABSENT, STANDBY, LIGHT, APP, PERFORMANCE, STARTING, PREPARING,
                 SERVING, GRACE, DOWN, BOOT)


def local(t):
    assert not t.step('short_feedback',6,level={6:1})
    assert t.s['demand']==LIGHT and t.s['buzz'] and not t.s['gate']
    assert not t.step('release',94,level={6:0})
    assert not t.s['buzz'] and t.s['demand']==STANDBY


def renew(t,ms,level=None):
    t.beat+=1
    msg=t.step('wait_ping',ms,level=level)
    assert msg==packet(PING,t.seq,t.beat), (msg,t.seq,t.beat)
    echo=t.answer(msg)
    assert echo==packet(KEEP,t.seq,t.beat)
    assert not t.step('keep',5,rx=echo)
    assert t.s['link']==SERVING and t.mon.high


def idle_feedback(t):
    t.idle(900)
    t.fit()
    for _ in range(8):local(t)
    t.idle(1100)
    assert t.transitions==[[0,'stopped']]
    assert not any(v for _,p,v in t.edges if p in (19,20,25))
    assert not any(r['tx'] for r in t.steps)


def mixed(t):
    # Same exact external inputs, total observation time and application work
    # for all policies. No made-up power values or measured cold boot costs.
    t.idle(900)
    t.fit()
    for _ in range(4):local(t)
    t.idle(600)
    for i,gap in enumerate((75,150,460,1200,90,800,120,1450)):
        t.open(fast=i in (2,6))
        assert t.s['demand']==(PERFORMANCE if i in (2,6) else APP)
        renew(t,110)
        t.idle(30,'reading')
        t.finish()
        t.idle(gap,'between_apps')
    assert not t.step('unwear',10,level=OFF)
    planned_us=sum(r['cmd']['us'] for r in t.steps)
    assert planned_us % 1000 == 0 and planned_us < 10_000_000
    t.idle(10000-planned_us//1000,'away')
    # An instruction crossing a step boundary runs to completion. Preserve
    # the raw clock; all pins have gone low before the 10-second cutoff.
    assert sum(r['cmd']['us'] for r in t.steps)==10_000_000
    assert 10_000_000_000 <= t.now <= 10_000_000_000+2000*len(t.steps)
    assert t.edges[-1][0] < 10_000_000_000 and not any(t.level.values())
    assert set(s['demand'] for s in t.steps)=={ABSENT,STANDBY,LIGHT,APP,PERFORMANCE}


def no_wake(t):
    t.fit()
    late=t.answer(t.tap())
    assert t.step('wait_awake',310,level={4:0})==packet(DROP)
    assert not t.step('late_awake',6,rx=late)
    assert t.s['link']==DOWN and t.stopped
    assert not any(v for _,p,v in t.edges if p==25)


def total_budget(t):
    t.fit()
    ack=t.answer(t.tap())
    t.idle(270)
    msg=t.step('almost_late',8,level={4:0},rx=ack)
    assert msg==packet(OPEN)
    late=t.answer(msg)
    assert t.step('no_extension',430)==packet(DROP)
    assert not t.step('late_ready',6,rx=late)
    assert not any(v for _,p,v in t.edges if p==25)


def premature(t):
    t.fit()
    ack=t.answer(t.tap())
    for data in (packet(READY),packet(AWAKE,2),packet(AWAKE,boot=BOOT+1),
                 packet(AWAKE,pulse=1),ack[:-2]+bytes([ack[-2]^1,126])):
        assert not t.step('unmatched',5,rx=data)
        assert t.s['link']==STARTING
    assert not any(v for _,p,v in t.edges if p==25)
    assert t.step('valid',6,level={4:0},rx=ack)==packet(OPEN)
    assert t.s['link']==PREPARING and not t.s['gate']
    assert t.step('unwear',6,level=OFF)==packet(DROP)
    assert t.stopped and not t.s['host']


def cancel_restart(t):
    t.fit()
    old=t.answer(t.tap())
    assert t.step('remove_on_ack',8,level=OFF,rx=old)==packet(DROP)
    assert not t.s['gate'] and t.stopped
    t.fit()
    nxt=t.answer(t.tap())
    assert not t.step('stale_after_refit',5,level={4:0},rx=old)
    assert t.s['link']==STARTING and not t.s['gate']
    assert not any(v for _,p,v in t.edges if p==25)
    msg=t.step('new_generation',7,rx=nxt)
    assert msg==packet(OPEN,2)
    assert not t.step('new_card',4,rx=t.answer(msg))
    assert t.s['gate'] and t.status()['cards']==1
    assert t.step('unwear',6,level=OFF)==packet(DROP,2)
    assert t.stopped and t.s['demand']==ABSENT


def thermal(t):
    t.fit();t.open(True)
    assert t.s['fast']
    assert not t.step('hot',5,level={8:1})
    assert t.s['capped'] and t.s['demand']==APP and t.s['gate']
    for i in range(6):renew(t,105 if i==0 else 95,level={8:0})
    assert not t.s['capped'] and not t.s['fast']  # no burst restart
    t.finish();t.idle(300)


def battery(t):
    t.fit()
    assert not t.step('low',5,level={9:1})
    t.open(True)
    assert t.s['demand']==APP and t.s['capped']
    t.finish()
    assert t.stopped and not t.s['host']
    assert not any(v for _,p,v in t.edges if p==19)
    assert not t.step('recovered',490,level={9:0})
    assert t.s['capped']
    t.idle(20); assert not t.s['capped']
    t.open(True);assert t.s['fast']
    assert t.step('critical',6,level={10:1})==packet(DROP,2)
    assert t.stopped and not t.s['gate'] and not t.s['fast']
    assert not t.step('return',120,level={10:0})
    assert t.stopped and t.s['demand']==STANDBY


def burst_limit(t):
    t.fit();t.open(True)
    for i in range(10):
        renew(t,110 if i==0 else 95)
        assert t.s['fast']==(i<9)
    assert t.s['demand']==APP
    t.idle(30)
    assert not t.s['fast'] and t.s['gate']
    t.finish();t.idle(300)


def no_renewal(t):
    t.fit();t.open(True)
    data=t.step('host_silent',130)
    assert data==packet(PING,pulse=1)
    late=t.answer(data)
    assert t.step('expired',280)==packet(DROP)
    assert not t.s['host'] and not t.s['gate'] and t.stopped
    assert not t.step('late_keep',5,rx=late)
    assert t.stopped


def grace_cancel(t):
    t.fit();t.open();t.finish()
    assert t.s['link']==GRACE and t.s['host'] and not t.s['gate']
    assert not t.step('remove_in_grace',6,level=OFF)
    assert t.stopped and t.s['link']==DOWN


def freeze(t):
    t.fit();t.open(True)
    assert not t.step('running',36)
    assert t.mon.high
    assert not t.step('halt',55,halt=True)
    # These raw outputs really stick during a halt. The external monitor only
    # covers display, not the separate host/fast request lines.
    assert t.s['gate'] and t.s['host'] and t.s['fast'] and not t.mon.high
    assert t.mon.edges[-1][2]=='timeout'
    assert t.step('reset_after_gap',8)==packet(DROP)
    assert not t.s['host'] and not t.s['gate'] and t.stopped
    t.idle(150)
    assert t.s['demand']==STANDBY


def held_buttons(t):
    assert not t.step('button_held',130,level={**ON,4:1,6:1})
    assert not t.step('chatter',7,level={4:0,6:0})
    assert not t.step('too_early',25,level={4:1,6:1})
    assert not t.step('folded',60,level={5:0,4:0,6:0})
    assert not t.step('bad_fit',140,level={5:1,2:0,3:1,4:1})
    assert not any(v for _,p,v in t.edges if p in (20,21,25))
    assert t.stopped


FAULTS=(idle_feedback,no_wake,total_budget,premature,cancel_restart,thermal,
        battery,burst_limit,no_renewal,grace_cancel,freeze,held_buttons)
