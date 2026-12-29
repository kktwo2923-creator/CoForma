"""Ideal external interlock. Runs on the test timebase, NOT in MCU firmware.

PERMIT and the MCU heartbeat are the only inputs. Latch off on timeout;
require a low request before rearming. Protects against a stopped CPU, not
against software that continues to emit plausible but incorrect signals.
"""


class Interlock:
    def __init__(self, window_ns=25_000_000):
        self.window = window_ns
        self.now = 0
        self.level = {22: 0, 25: 0}  # external pull-downs
        self.deadline = None
        self.latched = False
        self.edges = []
        self.high = False

    def _change(self, ns, on, reason):
        if self.high != on:
            self.edges.append([ns, int(on), reason])
            self.high = on

    def advance(self, ns):
        if ns < self.now:
            raise ValueError('non-monotonic trace')
        if self.deadline is not None and ns >= self.deadline:
            self._change(self.deadline, False, 'timeout')
            self.latched = True
            self.deadline = None
        self.now = ns

    def edge(self, ns, pin, level):
        self.advance(ns)  # timeout wins ties, even at the exact deadline
        if pin not in self.level or level not in (0, 1):
            raise ValueError('unexpected pin')
        old = self.level[pin]
        self.level[pin] = level
        if pin == 25 and not level:
            self._change(ns, False, 'request_low')
            self.latched = False
            self.deadline = None
        elif old != level and self.level[25] and not self.latched:
            self.deadline = ns + self.window
            self._change(ns, True, 'request_high')


def self_test():
    m = Interlock(25)
    m.edge(0, 22, 1)
    assert not m.high
    m.edge(10, 25, 1)
    m.edge(34, 22, 0)
    m.advance(58)
    assert m.high
    m.edge(59, 22, 1)
    assert not m.high and m.latched and m.edges[-1] == [59, 0, 'timeout']
    m.edge(61, 22, 0)
    m.edge(65, 25, 1)
    assert not m.high
    m.edge(71, 25, 0)
    m.edge(72, 25, 1)
    assert m.high
    m.edge(73, 25, 0)
    m.advance(120)
    assert not m.high and not m.latched and m.edges[-1][2] == 'request_low'
