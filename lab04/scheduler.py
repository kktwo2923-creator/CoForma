"""Offline admission model. All costs are invented milliseconds, not measurements."""

WAKE_MS = 15
LOW_PCT = 20
# Ordered (target, service_ms). Graphics on CPU means a static card.
# CLOUD includes a hypothetical round trip. No local complex QA model.
COSTS = {
    'feedback': (('RT', 2),),
    'navigation': (('CPU', 9),),
    'graphics': (('GPU', 6), ('CPU', 11)),
    'recognition': (('NPU', 10), ('CPU', 32)),
    'qa': (('CLOUD', 90),),
}


def route(kind, deadline_ms, *, now_ms=0, asleep=False, fast_allowed=False,
          hot=False, battery_pct=100, cloud_allowed=False, online=False,
          sensitive=True):
    """Absolute times. Caller supplies fresh GPU/NPU clearance for the job.

    This function neither grants nor extends a lease. Only explicit booleans
    can authorize cloud use; sensitive data may still run locally.
    """
    def reject(reason):
        return dict(status='reject', target=None, reason=reason)

    if not isinstance(kind, str) or kind not in COSTS:
        return reject('unknown_task')
    if (type(deadline_ms) is not int or type(now_ms) is not int or now_ms < 0
            or type(battery_pct) is not int or not 0 <= battery_pct <= 100
            or type(asleep) is not bool or type(hot) is not bool):
        return reject('invalid_state')
    if deadline_ms <= now_ms:
        return reject('expired')
    if not battery_pct:
        return reject('empty_battery')

    limit = 'hot' if hot else 'low_battery' if battery_pct <= LOW_PCT else None
    if kind == 'qa':
        if sensitive is not False:
            return reject('sensitive')
        if cloud_allowed is not True:
            return reject('no_consent')
        if online is not True:
            return reject('offline')
        if limit:
            return reject(limit)

    reason = None
    for target, service in COSTS[kind]:
        if target in ('GPU', 'NPU') and (limit or fast_allowed is not True):
            reason = limit or 'fast_not_allowed'
            continue
        wake = WAKE_MS if asleep and target != 'RT' else 0
        finish = now_ms + wake + service
        if finish <= deadline_ms:
            return dict(status='degraded' if reason else 'ok', target=target,
                        reason=reason, wake_ms=wake, finish_ms=finish)
    return reject('deadline')


def simulate(jobs, policy='edf', *, asleep=False, **state):
    """All (kind, deadline_ms) ready at 0. One nonpreemptive queue.

    Fixed external conditions except for one host wake. Both policies skip
    infeasible jobs at zero cost. Ties preserve original input order.
    """
    queue = list(enumerate(jobs))
    if policy == 'edf':
        queue.sort(key=lambda item: item[1][1])
    elif policy != 'fifo':
        raise ValueError('expected edf or fifo')
    now = done = 0
    trace = []
    for i, (kind, deadline) in queue:
        result = route(kind, deadline, now_ms=now, asleep=asleep, **state)
        trace.append(dict(index=i, start_ms=now, **result))
        if result['target'] is not None:
            now = result['finish_ms']
            done += 1
            if result['wake_ms']:
                asleep = False
    return dict(on_time=done, rejected=len(queue)-done, elapsed_ms=now, trace=trace)
