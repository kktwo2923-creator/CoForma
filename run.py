"""Linux host lab. Only signals child processes created by this test."""
import collections
import contextlib
import json
import os
from pathlib import Path
import secrets
import select
import signal
import socket
import struct
import subprocess as sp
import sys
import time
from linux_service import encode, OPEN, READY, KEEP, DROP, PING, DONE

ROOT = Path(__file__).resolve().parent
OUT = Path(os.environ.get('OUT', ROOT / 'build'))
PREFIX = sys.argv[1:]  # optional host loader and arguments as separate words
Snap = collections.namedtuple('Snap', 'phase why link gate boot seq pulse rejected tick')
WIRE = struct.Struct('<4B5I')
AWAY, FITTING, IDLE, WAIT, VISIBLE = range(5)
NO_READY, LEASE_LOST, APP_DONE, LINK_LOST = 2, 3, 4, 5


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def reap(child):
    if child is not None and child.poll() is None:
        child.kill()
        child.wait(timeout=2)


def stop_child(child):
    child.send_signal(signal.SIGSTOP)
    end = time.monotonic() + 1
    while True:
        pid, status = os.waitpid(child.pid, os.WUNTRACED | os.WNOHANG)
        if pid:
            require(os.WIFSTOPPED(status) and os.WSTOPSIG(status) == signal.SIGSTOP, status)
            return
        require(time.monotonic() < end, 'failed to stop child')
        select.select([], [], [], 0.002)


class Lab:
    def __init__(self, with_service):
        self.app = self.rt = None
        self.events = []
        self.probe, monitor = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.link, device = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.probe.settimeout(2)
        self.link.settimeout(2)
        self.boot = secrets.randbelow(0xffffffff) + 1
        try:
            if with_service:
                fd = self.link.fileno()
                self.link.setblocking(True)
                self.app = sp.Popen([sys.executable, '-B', str(ROOT/'linux_service.py'), str(fd)],
                                    pass_fds=(fd,), stdout=sp.PIPE)
                self.link.close()
            args = (monitor.fileno(), device.fileno())
            self.rt = sp.Popen(PREFIX + [str(OUT/'rt-side'), str(self.boot), *map(str, args)],
                               pass_fds=args)
        except BaseException:
            reap(self.app)
            raise
        finally:
            monitor.close()
            device.close()
        self.t0 = time.monotonic_ns()

    def read(self, action='?'):
        self.probe.sendall(action.encode('ascii'))
        raw = self.probe.recv(64)
        require(len(raw) == WIRE.size, f'probe length {len(raw)}; rt={self.rt.poll()}')
        s = Snap(*WIRE.unpack(raw))
        require(s.boot == self.boot and s.gate == (s.phase == VISIBLE), s)
        return s

    def wait(self, predicate, timeout=2):
        end = time.monotonic() + timeout
        while True:
            s = self.read()
            if predicate(s):
                return s
            require(time.monotonic() < end, f'timeout: {s}')

    def mark(self, label, s):
        self.events.append(dict(ms=round((time.monotonic_ns()-self.t0)/1e6, 2),
                                event=label, **s._asdict()))
        return s

    def fit(self):
        self.mark('wear', self.read('W'))
        s = self.mark('stable', self.wait(lambda v: v.phase == IDLE))
        require(s.link and not s.gate, s)

    def request(self):
        s = self.mark('request', self.read('T'))
        require(s.phase == WAIT and not s.gate, s)
        if not self.app:
            self.receive(OPEN, s.seq)
        return self.boot, s.seq

    def receive(self, op, seq, pulse=0):
        pkt = self.link.recv(64)
        require(pkt == encode(op, (self.boot, seq), pulse), (op, seq, pulse, pkt))

    def card(self, session):
        s = self.mark('ready', self.wait(lambda v: v.gate))
        require(select.select([self.app.stdout], [], [], 1)[0], 'card not written')
        card = json.loads(self.app.stdout.readline())
        require(card == dict(turn='right', distance_m=120, session=list(session)), card)
        self.events[-1]['card'] = card
        return s

    def freeze(self):
        # Verify the OS observed the stop; do not infer it from an ACK timeout.
        stop_child(self.app)
        return self.mark('linux_stop', self.read())

    def resume(self):
        self.app.send_signal(signal.SIGCONT)
        return self.mark('linux_resume', self.read())

    def close(self):
        try:
            if self.rt.poll() is None:
                self.probe.sendall(b'Q')
            require(self.rt.wait(timeout=2) == 0, 'RT process exited abnormally')
            if self.app:
                if self.app.poll() is None:
                    self.app.send_signal(signal.SIGCONT)
                expected = getattr(self, 'expected_exit', 0)
                require(self.app.wait(timeout=2) == expected, 'unexpected service exit')
        finally:
            reap(self.rt)
            reap(self.app)
            self.probe.close()
            self.link.close()
            if self.app:
                self.app.stdout.close()


def daily(d):
    s = d.mark('off_face_tap', d.read('T'))
    require(s.phase == AWAY and s.seq == 0, s)
    d.fit()
    session = d.request()
    d.card(session)
    s = d.mark('repeat_tap', d.read('T'))
    require(s.gate and (s.boot, s.seq) == session, s)
    s = d.mark('renewed', d.wait(lambda v: v.pulse >= 5))
    require(s.gate, s)
    s = d.mark('removed', d.read('R'))
    require(s.phase == AWAY and not s.gate, s)
    d.fit()
    require(d.read().seq == session[1], 'wearing alone restarted the app')
    second = d.request()
    require(second[1] == session[1]+1, second)
    d.card(second)
    require(not d.mark('removed', d.read('R')).gate, 'still visible')


def stopped(d):
    d.fit()
    session = d.request()
    d.card(session)
    d.mark('renewed', d.wait(lambda v: v.pulse >= 2))
    before = d.freeze()
    require(before.gate, before)
    after = d.mark('lease_expired', d.wait(lambda v: v.phase == IDLE))
    require(after.why == LEASE_LOST and after.tick > before.tick and after.link, after)
    d.resume()
    s = d.mark('stale_echo', d.wait(lambda v: v.rejected > after.rejected))
    require(not s.gate and s.seq == session[1], s)
    d.card(d.request())
    d.mark('removed', d.read('R'))


def no_ready(d):
    d.fit()
    d.freeze()
    d.request()
    s = d.mark('open_expired', d.wait(lambda v: v.phase == IDLE))
    require(s.why == NO_READY and not s.gate and s.link, s)
    d.resume()
    s = d.mark('stale_ready', d.wait(lambda v: v.rejected > 0))
    require(not s.gate and s.phase == IDLE, s)


def removal_while_frozen(d):
    d.fit()
    d.card(d.request())
    require(d.freeze().gate, 'gate unexpectedly closed before removal')
    s = d.mark('removed', d.read('R'))
    require(not s.gate and s.phase == AWAY and s.why == 1, s)
    d.resume()
    require(d.read().phase == AWAY, 'resumed after removal')


def crash(d):
    d.fit()
    d.card(d.request())
    d.expected_exit = -signal.SIGKILL
    d.app.kill()
    require(d.app.wait(timeout=2) == d.expected_exit, 'app was not killed')
    s = d.mark('service_exit', d.wait(lambda v: not v.link))
    require(not s.gate and s.why == LINK_LOST, s)
    s = d.mark('offline_tap', d.read('T'))
    require(s.phase == IDLE and s.seq == 1, s)


def out_of_order(d):
    d.fit()
    old = d.request()
    d.mark('removed', d.read('R'))
    d.receive(DROP, old[1])
    d.fit()
    live = d.request()
    good = encode(READY, live)
    bad = [encode(READY, old), good[:8], good+b'Z', b'bad', encode(KEEP, live, 1),
           encode(READY, (live[0] ^ 1, live[1])), encode(DROP, live)]
    for pkt in bad:
        d.link.sendall(pkt)
    s = d.mark('wrong_session', d.wait(lambda v: v.rejected == len(bad)))
    require(s.phase == WAIT and not s.gate, s)
    d.link.sendall(good)
    d.mark('ready', d.wait(lambda v: v.gate))
    d.link.sendall(encode(DONE, live))
    s = d.mark('done', d.wait(lambda v: v.phase == IDLE))
    require(s.why == APP_DONE and not s.gate, s)


def stale_keep(d):
    d.fit()
    session = d.request()
    d.link.sendall(encode(READY, session))
    d.mark('ready', d.wait(lambda v: v.gate))
    d.receive(PING, session[1], 1)
    d.link.sendall(encode(KEEP, session, 1))
    d.mark('renewed', d.wait(lambda v: v.pulse == 1))
    d.receive(PING, session[1], 2)
    for n in [1, 3, 4, 5, 6, 1, 0, 1]:
        d.link.sendall(encode(KEEP, session, n))
    s = d.mark('wrong_pulses', d.wait(lambda v: v.rejected == 8))
    require(s.gate and s.pulse == 1, s)
    d.receive(DROP, session[1])
    d.link.sendall(encode(KEEP, session, 2))
    s = d.mark('late_keep', d.wait(lambda v: v.rejected == 9))
    require(not s.gate and s.why == LEASE_LOST, s)


def rt_pause(d):
    d.fit()
    session = d.request()
    d.link.sendall(encode(READY, session))
    d.mark('ready', d.wait(lambda v: v.gate))
    d.receive(PING, session[1], 1)
    stop_child(d.rt)
    d.link.sendall(encode(KEEP, session, 1))
    # Deliberate timing stimulus, not an estimate of real MCU suspend behavior.
    select.select([], [], [], 0.45)
    d.rt.send_signal(signal.SIGCONT)
    s = d.mark('rt_resume', d.wait(lambda v: v.rejected == 1))
    require(s.phase == IDLE and s.why == LEASE_LOST and not s.gate, s)
    d.receive(DROP, session[1])


if __name__ == '__main__':
    required = [daily, stopped, no_ready, removal_while_frozen, crash]
    cases = required + [out_of_order, stale_keep, rt_pause]
    reports = {}
    tests = sp.check_output(PREFIX+[str(OUT/'check')], timeout=5, text=True).strip()
    print(tests, flush=True)
    for fn in cases:
        with contextlib.closing(Lab(fn in required)) as lab:
            fn(lab)
            reports[fn.__name__] = lab.events
        print('PASS', fn.__name__, len(lab.events), 'snapshots', flush=True)
    data = dict(format=1, host=[os.uname().sysname, os.uname().machine],
                kernel='FreeRTOS-Kernel V11.2.0 POSIX', checks=tests, cases=reports)
    (OUT/'trace.json').write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8')
    print('PASS', len(cases), 'scenarios;', sum(map(len, reports.values())), 'snapshots')
