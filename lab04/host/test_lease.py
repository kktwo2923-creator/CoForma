"""Run directly on Linux. Exercises only local software and private pipes."""
import json
import os
import select
import signal
import time

from lease import Lease

NS = 1_000_000_000
TTL = 25_000_000
try:
    time.clock_gettime_ns(time.CLOCK_BOOTTIME)
except (AttributeError, OSError, ValueError):
    clock, now = 'monotonic', time.monotonic_ns
else:
    clock = 'CLOCK_BOOTTIME'

    def now():
        return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def check(ok):
    if not ok:
        raise AssertionError('lease test failed')


def logic():
    a = Lease()
    check(not a.active and a.deadline is None and not a.pulse(0, 1, 1))
    for bad in (0, -1, True, 1.0, None):
        check(not a.start(0, bad))
    check(a.start(0, 1) and a.active and a.deadline == TTL)
    check(not a.start(1, 1) and not a.start(2, 2))
    check(a.pulse(3, 1, 2))
    for bad in (0, -1, True, 3.0, None, 1, 2):
        check(not a.pulse(4, 1, bad))
    check(not a.pulse(4, 2, 3) and not a.pulse(4, True, 3))
    for f, args in ((a.start, (3,)), (a.pulse, (1, 3)),
                    (a.advance, ()), (a.cancel, ())):
        for bad in (3, -1, True, 5.0, None):
            try:
                f(bad, *args)
            except ValueError:
                continue
            raise AssertionError('accepted invalid time')
    d = TTL + 3
    check(a.deadline == d and not a.pulse(d, 1, 3))
    check(not a.active and not a.start(d, 1) and a.start(d, 2))
    check(not a.pulse(d, 1, 4) and a.pulse(d, 2, 1))
    a.cancel(d + 1)
    a.cancel(d + 2)
    check(not a.start(d + 2, 2) and not a.start(d + 2, 1))
    check(a.edges == [[0, 1, 'grant'], [d, 0, 'timeout'],
                      [d, 1, 'grant'], [d + 1, 0, 'cancel']])
    b = Lease()
    check(b.start(0, 1))
    b.advance(NS)
    check(b.edges[-1] == [TTL, 0, 'timeout'] and b.observed_ns[-1] == NS)
    check(b.start(NS, 2))
    b.cancel(NS + TTL)
    check(b.edges[-1] == [NS + TTL, 0, 'timeout'])
    c = Lease()
    check(c.start(7, 1))
    for i in range(1, 100):
        t = 7 + i * 10_000_000
        check(c.pulse(t, 1, i) and c.deadline == min(t + TTL, 7 + NS))
    check(not c.pulse(7 + NS, 1, 100) and not c.active)
    check(c.edges == [[7, 1, 'grant'], [7 + NS, 0, 'cap']])
    short = Lease(ttl_ns=100, cap_ns=10)
    check(short.start(1, 1) and short.start(11, 2))
    check(short.edges[1] == [11, 0, 'cap'])


def producer(gate, tx):
    os.write(tx, b'R')
    check(os.read(gate, 1) == b'G')
    for serial in range(1, 256):
        os.write(tx, bytes([serial]))
        # Normal heartbeat cadence; an early gate closure ends production.
        if select.select([gate], [], [], 0.010)[0]:
            return


def judge(gate, rx, events):
    check(select.select([rx], [], [], 2)[0] and os.read(rx, 1) == b'R')
    a = Lease()
    check(a.start(now(), 1))
    os.write(gate, b'G')
    last = None
    while a.active:
        remaining = max(0, a.deadline - now())
        readable = select.select([rx], [], [], remaining / NS)[0]
        if not readable:
            a.advance(now())
            continue
        msg = os.read(rx, 1)
        t = now()  # No timestamp or duration is trusted to the sender.
        check(msg and a.pulse(t, 1, msg[0]))
        if msg[0] == 2:  # Observe a real renewal before injecting the stop.
            os.write(events, b'A')
        last = t
    check(not select.select([rx], [], [], 0)[0])  # No data and no EOF.
    check(last is not None and a.edges[-1] == [last + TTL, 0, 'timeout'])
    event = [last, a.deadline, a.edges[-1], a.observed_ns[-1]]
    os.write(events, json.dumps(event).encode())


def run():
    children, fds = [], []

    def pipe():
        pair = os.pipe()
        fds.extend(pair)
        return pair

    def spawn(fn, *args):
        pid = os.fork()
        if pid:
            children.append(pid)
            return pid
        try:
            for fd in fds:
                if fd not in args:
                    os.close(fd)
            fn(*args)
        except BaseException:
            os._exit(1)
        os._exit(0)

    try:
        rx, tx = pipe()
        gate_r, gate_w = pipe()
        events, output = pipe()
        sender = spawn(producer, gate_r, tx)
        spawn(judge, gate_w, rx, output)
        for fd in (rx, tx, gate_r, gate_w, output):
            os.close(fd)
            fds.remove(fd)
        signal.alarm(4)
        check(os.read(events, 1) == b'A')
        os.kill(sender, signal.SIGSTOP)
        # Leave children unreaped until cleanup so their PIDs cannot be reused.
        state = os.waitid(os.P_PID, sender, os.WSTOPPED | os.WEXITED | os.WNOWAIT)
        stopped = now()
        check(state.si_code == os.CLD_STOPPED and state.si_status == signal.SIGSTOP)
        last, deadline, edge, observed = json.loads(os.read(events, 512))
        check(deadline is None and edge == [last + TTL, 0, 'timeout'])
        check(last <= stopped < last + TTL <= observed)
        elapsed = observed - last
        return dict(elapsed_ns=elapsed, ttl_ns=TTL, late_ns=elapsed - TTL,
                    producer_stopped=True)
    finally:
        signal.alarm(0)
        for pid in children:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        for pid in children:
            os.waitpid(pid, 0)
        for fd in fds:
            os.close(fd)


def abort(signum, frame):
    raise TimeoutError('child watchdog')


if __name__ == '__main__':
    logic()
    signal.signal(signal.SIGALRM, abort)
    print(json.dumps(dict(clock=clock, runs=[run() for _ in range(5)])))
