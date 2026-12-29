"""Local-only checks for Lab 03. No TTY, network or external services."""
import json
import os
import select
import subprocess
import sys
import time

import power_host as ph
from linux_service import OPEN, READY, KEEP, DONE, DROP, PING, encode

BOOT, SEQ = 0x12347e7d, 2268
WAKE, AWAKE = 7, 8
LIMIT = 5


def wire(op, value=0, seq=SEQ, boot=BOOT):
    return ph.frame(encode(op, (boot, seq), value))


def status(state='idle', cards=0, beat=0, seq=SEQ, boot=BOOT):
    return dict(boot=boot, seq=seq, beat=beat, state=state, cards=cards)


def test_stream():
    wake = bytes.fromhex('7e474c01077d5d7d5e3412dc08000000000000f1b37e')
    awake = bytes.fromhex('7e474c01087d5d7d5e3412dc0800000000000030e17e')
    assert wire(WAKE) == wake and wire(AWAKE) == awake
    # Shared flag, escaped payload and CRC, and a second adjacent frame.
    stream = wake + wire(OPEN)[1:] + wire(PING, 1)
    replies = awake + wire(READY) + wire(KEEP, 1)
    for i in range(len(stream) + 1):
        h = ph.Host()
        first = h.feed(stream[:i])
        if i < len(wake):
            assert not first and h.status() == status(seq=0, boot=0)
        elif i < len(wake) + len(wire(OPEN)) - 1:
            assert first == awake and h.status() == status('awake') and h.card is None
        assert first + h.feed(stream[i:]) == replies
        assert h.status() == status('app', 1, 1)
    h = ph.Host()
    bad = wake[:-2] + b'\xb2\x7e'
    assert not h.feed(b'junk' + bad) and h.boot is None
    assert h.feed(wake) == awake
    assert not h.feed(wire(OPEN)[:-2] + b'\xd9\x7e') and h.card is None
    assert h.feed(wire(OPEN)) == wire(READY)


def test_order():
    h = ph.Host()
    raw = encode(WAKE, (BOOT, SEQ))
    for bad in (ph.frame(b'GX' + raw[2:]), ph.frame(b'GL\x02' + raw[3:]),
                wire(WAKE, boot=0), wire(WAKE, seq=0), wire(WAKE, 1),
                wire(OPEN), wire(PING, 1), wire(DROP), wire(AWAKE)):
        assert not h.feed(bad) and h.status() == status(seq=0, boot=0)
    assert h.feed(wire(WAKE)) == wire(AWAKE)
    assert not h.done()
    for op in (WAKE, READY, DONE, KEEP, 255):
        assert not h.feed(wire(op))
    assert not h.feed(wire(WAKE, 1, seq=SEQ+1) + wire(WAKE, seq=SEQ+1, boot=5))
    assert not h.feed(wire(OPEN, 1) + wire(OPEN, boot=5) + wire(OPEN, seq=SEQ+1)
                      + wire(PING, 1) + wire(DROP, 1) + wire(DROP, boot=5))
    assert h.status() == status('awake') and h.card is None
    assert h.feed(wire(OPEN)) == wire(READY)
    assert h.card == {'turn': 'right', 'distance_m': 120, 'session': [BOOT, SEQ]}
    assert not h.feed(wire(PING) + wire(PING, 2) + wire(PING, 1, boot=5))
    assert h.feed(wire(PING, 1)) == wire(KEEP, 1)
    assert not h.feed(wire(PING, 1) + wire(OPEN) + wire(WAKE) + wire(DONE)
                      + wire(WAKE, seq=SEQ+1, boot=5) + wire(WAKE, seq=1) + wire(DROP, 1))
    assert h.feed(wire(PING, 2)) == wire(KEEP, 2)
    assert h.status() == status('app', 1, 2)
    assert h.done() == wire(DONE) and not h.done()
    assert not h.feed(wire(WAKE) + wire(OPEN) + wire(PING, 3))
    assert h.status() == status(cards=1) and h.card is None


def test_generations():
    h = ph.Host()
    assert h.feed(wire(WAKE) + wire(OPEN) + wire(PING, 1)) == (
        wire(AWAKE) + wire(READY) + wire(KEEP, 1))
    nxt = SEQ + 2
    assert h.feed(wire(WAKE, seq=nxt)) == wire(AWAKE, seq=nxt)
    assert h.status() == status('awake', 1, seq=nxt) and h.card is None
    assert not h.feed(wire(OPEN) + wire(PING, 2) + wire(DROP)) and not h.done()
    assert h.feed(wire(OPEN, seq=nxt)) == wire(READY, seq=nxt)
    assert not h.feed(wire(PING, 1) + wire(DROP) + wire(PING, 2, nxt))
    assert h.feed(wire(PING, 1, nxt)) == wire(KEEP, 1, nxt)
    assert not h.feed(wire(DROP, seq=nxt) + wire(OPEN, seq=nxt) + wire(WAKE, seq=nxt))
    assert h.status() == status(cards=2, seq=nxt) and h.card is None
    last = 0xffffffff
    assert h.feed(wire(WAKE, seq=last)) == wire(AWAKE, seq=last)
    assert not h.feed(wire(DROP, seq=last) + wire(OPEN, seq=last) + wire(WAKE, seq=1))
    assert h.status() == status(cards=2, seq=last)


def exchange(steps):
    p = subprocess.Popen([sys.executable, '-B', ph.__file__],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    try:
        for command, expected in steps:
            line = command + b'\n'
            assert p.stdin.write(line) == len(line)
            # Await a complete reply before writing more or closing stdin.
            deadline = time.monotonic() + LIMIT
            reply = bytearray()
            while b'\n' not in reply:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([p.stdout], [], [], left)[0]:
                    raise TimeoutError('missing reply to ' + repr(command))
                data = os.read(p.stdout.fileno(), 4096)
                assert data and len(reply) + len(data) <= 4096
                reply.extend(data)
            assert reply.count(b'\n') == 1 and reply.endswith(b'\n')
            text = reply[:-1].decode('ascii')
            if command == b'status':
                obj = json.loads(text)
                assert obj == expected, obj
                assert all(type(obj[k]) is int for k in ('boot', 'seq', 'beat', 'cards'))
            else:
                assert text == (expected.hex() or '-'), text
        p.stdin.close()
        assert p.wait(timeout=LIMIT) == 0 and not p.stdout.read()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=LIMIT)
        p.stdin.close()
        p.stdout.close()


def test_cli():
    wake = wire(WAKE).hex().encode()
    other = wire(WAKE, seq=SEQ+1, boot=5).hex().encode()
    initial = status(seq=0, boot=0)
    exchange([
        (b'status', initial), (wire(OPEN).hex().encode(), b''),
        (wake[:12], b''), (b'', b''), (b'xyz', b''), (b'\xff', b''),
        (b'status', initial), (wake[12:], wire(AWAKE)), (b'done', b''),
        (b'status', status('awake')),
        ((wire(OPEN) + wire(PING, 1)).hex().encode(), wire(READY) + wire(KEEP, 1)),
        (b'status', status('app', 1, 1)), (b'done', wire(DONE)), (b'done', b''),
        (wire(OPEN).hex().encode(), b''), (other, b''), (b'status', status(cards=1)),
    ])
    exchange([(b'status', initial), (other, wire(AWAKE, seq=SEQ+1, boot=5)),
              (b'status', status('awake', seq=SEQ+1, boot=5))])


if __name__ == '__main__':
    if not __debug__:
        sys.exit('run without -O')
    for test in (test_stream, test_order, test_generations, test_cli):
        test()
        print('PASS', test.__name__)
