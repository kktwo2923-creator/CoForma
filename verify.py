"""Check archived snapshots and replay consistency without building or running C."""
from pathlib import Path
import hashlib
import json
import sys

BASE = Path(__file__).resolve().parent


def check(value, label):
    if not value:
        raise SystemExit('FAIL: ' + label)


manifest = (BASE/'vendor/SHA256SUMS').read_text().splitlines()
check(len(manifest) == 30, 'vendor files')
for entry in manifest:
    h, name = entry.split('  ', 1)
    check(hashlib.sha256((BASE/name).read_bytes()).hexdigest() == h, name)
page = (BASE/'replay.html').read_text(encoding='utf-8')
embedded = json.loads(page.split('const runs=', 1)[1].split(';', 1)[0])
check(len(embedded) == 3, 'run count')
all_frames = 0
for i, run in enumerate(embedded, 1):
    actual = json.loads((BASE/f'evidence/trace-{i}.json').read_bytes())
    check(run == actual, 'replay vs trace')
    log = (BASE/f'evidence/run-{i}.txt').read_text().splitlines()
    cases = run['cases']
    check(len(cases) == 8 and run['checks'] == log[0] == 'guard: 133 assertions passed', 'checks')
    check(log[-1] == 'PASS 8 scenarios; 67 snapshots', 'run log')
    check(sum(map(len, cases.values())) == 67, 'snapshots')
    for k, rows in cases.items():
        check(f'PASS {k} {len(rows)} snapshots' in log, k)
        check(all(a['ms'] <= b['ms'] and a['tick'] <= b['tick'] for a,b in zip(rows, rows[1:])), k)
        check(all(bool(x['gate']) == (x['phase'] == 4) for x in rows), 'gate '+k)
        check(not rows[-1]['gate'] and len({x['boot'] for x in rows}) == 1, k)
        all_frames += len(rows)

    def event(k, name):
        return next(x for x in cases[k] if x['event'] == name)

    def gap(k, a, b):
        return event(k, b)['ms'] - event(k, a)['ms']

    off = event('stopped', 'lease_expired')
    check(off['link'] == 1 and off['why'] == 3 and not off['gate'], 'stop')
    check(event('stopped','linux_stop')['tick'] < off['tick'], 'tick')
    check(event('stopped','stale_echo')['rejected'] > off['rejected'], 'late echo')
    check(not any(r['gate'] for r in cases['no_ready']), 'no_ready')
    check(event('removal_while_frozen','removed')['phase'] == 0, 'removal')
    check(event('daily','renewed')['pulse'] >= 5, 'renew')
    check(not event('crash','service_exit')['link'], 'disconnect')
    check(event('out_of_order','wrong_session')['rejected'] == 7, 'malformed')
    check(event('stale_keep','late_keep')['rejected'] == 9, 'stale')
    check(event('rt_pause','rt_resume')['why'] == 3, 'RT pause')
    print('run', i, 'probe intervals (ms): %.2f %.2f %.2f' % (
        gap('stopped','linux_stop','lease_expired'),
        gap('removal_while_frozen','linux_stop','removed'),
        gap('no_ready','request','open_expired')))
print('OK: %d upstream files, %d snapshots, 3 runs, 8 scenarios each' % (len(manifest), all_frames))
