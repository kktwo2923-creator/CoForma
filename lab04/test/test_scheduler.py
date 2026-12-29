"""Deterministic Lab 04 routing evidence; no devices or network."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scheduler import COSTS, LOW_PCT, WAKE_MS, route, simulate


def main():
    counts = dict(positive=0, negative=0, degraded=0)

    def check(kind, deadline, target, reason=None, finish=None, wake=0, **state):
        actual = route(kind, deadline, **state)
        expected = dict(status='reject', target=target, reason=reason)
        if target:
            expected.update(status='degraded' if reason else 'ok',
                            finish_ms=finish, wake_ms=wake)
        if actual != expected:
            raise AssertionError((kind, deadline, state, expected, actual))
        counts['positive' if target else 'negative'] += 1
        counts['degraded'] += actual['status'] == 'degraded'

    check('feedback', 2, 'RT', finish=2, asleep=True, hot=True, battery_pct=1)
    check('feedback', 1, None, 'deadline')
    check('navigation', 9, 'CPU', finish=9, fast_allowed=True)
    check('navigation', 24, 'CPU', finish=24, wake=15, asleep=True)
    check('navigation', 23, None, 'deadline', asleep=True)
    check('navigation', 24, None, 'expired', now_ms=24)
    check('navigation', 24, None, 'expired', now_ms=25)
    check('navigation', 24, None, 'empty_battery', battery_pct=0)
    check('unknown', 99, None, 'unknown_task')
    check('graphics', 6, 'GPU', finish=6, fast_allowed=True)
    check('graphics', 11, 'CPU', 'fast_not_allowed', 11)
    check('graphics', 11, 'CPU', 'hot', 11, fast_allowed=True, hot=True)
    check('graphics', 6, None, 'deadline', fast_allowed=False)
    check('graphics', 6, None, 'deadline', fast_allowed='yes')
    check('recognition', 10, 'NPU', finish=10, fast_allowed=True, battery_pct=21)
    check('recognition', 32, 'CPU', 'low_battery', 32, fast_allowed=True,
          battery_pct=20, sensitive=True)
    check('recognition', 42, 'CPU', 'fast_not_allowed', 42, now_ms=10)
    check('recognition', 31, None, 'deadline')
    check('recognition', 32, None, 'invalid_state', battery_pct=-1)

    cloud = dict(online=True, cloud_allowed=True, sensitive=False)
    check('qa', 90, 'CLOUD', finish=90, **cloud)
    check('qa', 89, None, 'deadline', **cloud)
    check('qa', 90, None, 'deadline', asleep=True, **cloud)
    check('qa', 100, None, 'hot', hot=True, **cloud)
    check('qa', 100, None, 'low_battery', battery_pct=10, **cloud)
    for key, reason in [('sensitive', 'sensitive'), ('cloud_allowed', 'no_consent'),
                        ('online', 'offline')]:
        options = cloud.copy()
        del options[key]
        check('qa', 100, None, reason, **options)
        for bad in (not cloud[key], None, 'false', int(cloud[key])):
            options[key] = bad
            check('qa', 100, None, reason, **options)

    def compare(jobs, fifo, edf):
        data = dict(jobs=jobs)
        for policy, wanted in [('fifo', fifo), ('edf', edf)]:
            run = data[policy] = simulate(jobs, policy)
            if run['on_time'] != wanted or run['rejected'] != len(jobs)-wanted:
                raise AssertionError(data)
        return data

    # Same CPU-only settings; EDF is not optimal for completion counts.
    urgent = compare([('recognition', 52), ('navigation', 9), ('navigation', 18)], 1, 3)
    heavy = compare([('navigation', 33), ('navigation', 34), ('recognition', 32)], 2, 1)
    mixed = simulate([('navigation', 35), ('feedback', 2), ('navigation', 35)],
                     asleep=True)['trace']
    if [(r['index'], r['wake_ms'], r['finish_ms']) for r in mixed] != [
            (1, 0, 2), (0, 15, 26), (2, 0, 35)]:
        raise AssertionError(mixed)
    print(json.dumps(dict(model='synthetic ms, all ready at 0, single queue, skip infeasible',
                          service_ms=COSTS, wake_ms=WAKE_MS, low_pct=LOW_PCT,
                          counts=counts, urgent=urgent, counterexample=heavy), indent=2))


if __name__ == '__main__':
    main()
