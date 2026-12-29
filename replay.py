"""python3 replay.py [trace.json ...] > replay.html"""
import json
from pathlib import Path
import sys

base = Path(__file__).resolve().parent
paths = list(map(Path, sys.argv[1:])) or sorted((base/'evidence').glob('trace-*.json'))
if not paths:
    raise SystemExit('No input traces')
traces = [json.loads(path.read_text(encoding='utf-8')) for path in paths]
for run in traces:
    if run['format'] != 1 or len(run['cases']) != 8:
        raise SystemExit('Need complete v1 traces')
raw = json.dumps(traces, separators=(',', ':'), allow_nan=False).replace('<', r'\u003c')
tpl = (base/'view.template.html').read_text(encoding='utf-8')
sys.stdout.buffer.write(tpl.replace('__TRACE_DATA__', raw).encode('utf-8'))
