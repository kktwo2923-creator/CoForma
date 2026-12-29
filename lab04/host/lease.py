"""Single-owner software lease; no hardware or authentication here.

The trusted host serializes calls, approves each start and supplies its own
local receipt times in ns. A pulse is a new message, never a sampled level.
The owner must also wake at deadline even if the sender goes silent.
"""


def _positive(n):
    return type(n) is int and n > 0


class Lease:
    def __init__(self, ttl_ns=25_000_000, cap_ns=1_000_000_000):
        if not (_positive(ttl_ns) and _positive(cap_ns)):
            raise ValueError('positive integer durations required')
        self._ttl, self._cap = ttl_ns, cap_ns
        self._last = self._generation = self._serial = 0
        self._limit = self.deadline = None
        self.edges = []
        self.observed_ns = []  # Actual host observations, aligned with edges.

    @property
    def active(self):
        return self.deadline is not None

    def _end(self, end_ns, reason):
        self.deadline = None
        self.edges.append([end_ns, 0, reason])
        self.observed_ns.append(self._last)

    def advance(self, now_ns):
        if type(now_ns) is not int or now_ns < self._last:
            raise ValueError('expected nondecreasing nonnegative integer ns')
        self._last = now_ns
        if self.active and now_ns >= self.deadline:
            reason = 'cap' if self.deadline == self._limit else 'timeout'
            self._end(self.deadline, reason)

    def start(self, now_ns, generation):
        self.advance(now_ns)
        if self.active or not _positive(generation) or generation <= self._generation:
            return False
        self._generation, self._serial = generation, 0
        self._limit = now_ns + self._cap
        self.deadline = min(now_ns + self._ttl, self._limit)
        self.edges.append([now_ns, 1, 'grant'])
        self.observed_ns.append(now_ns)
        return True

    def pulse(self, now_ns, generation, serial):
        self.advance(now_ns)
        if (not self.active or not _positive(generation) or
                generation != self._generation or not _positive(serial) or
                serial <= self._serial):
            return False
        self._serial = serial
        self.deadline = min(now_ns + self._ttl, self._limit)
        return True

    def cancel(self, now_ns):
        self.advance(now_ns)
        if self.active:
            self._end(now_ns, 'cancel')
