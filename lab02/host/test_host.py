"""Local-only stream, subprocess and pseudo-terminal checks."""
import os
import select
import signal
import subprocess
import sys
import termios
import time

import serial_host as sh
from linux_service import OPEN, READY, KEEP, DONE, DROP, PING, encode

BOOT = 0x12347e7d
SEQ = 2268
# Fixed vectors exercise both payload escapes and escaped CRC bytes.
REQUEST = bytes.fromhex('7e474c01017d5d7d5e3412dc080000000000007d5ed87e')
REPLY = bytes.fromhex('7e474c01027d5d7d5e3412dc08000000000000b17d5d7e')


def wire(op, pulse=0, seq=SEQ, boot=BOOT):
    return sh.frame(encode(op, (boot, seq), pulse))


def test_frames():
    assert sh.crc(b'123456789') == b'\x29\xb1'
    assert wire(OPEN) == REQUEST and wire(READY) == REPLY
    for i in range(len(REQUEST) + 1):
        host = sh.Host()
        assert host.feed(REQUEST[:i]) + host.feed(REQUEST[i:]) == REPLY
    for i in range(len(REQUEST)):
        host = sh.Host()
        assert not host.feed(REQUEST[:i] + REQUEST[i + 1:])
        assert host.card is None
        # A lost end flag can legitimately be supplied by the next frame.
        assert host.feed(REQUEST) == REPLY
    host = sh.Host()
    # Noncanonical escape for 'G', dangling escape, wrong CRC, extra data.
    for bad in (REQUEST[1:], b'\x7e\x7d\x67' + REQUEST[2:],
                REQUEST[:-1] + b'\x7d\x7e', REQUEST[:-2] + b'\xd9\x7e',
                REQUEST[:-1] + b'x\x7e', b'\x7e' + b'X' * 1000000):
        assert host.feed(bad) == b'' and host.boot is None
    assert host.body is None
    stream = REQUEST + wire(PING, 1)[1:] + wire(PING, 2)
    assert host.feed(stream) == REPLY + wire(KEEP, 1) + wire(KEEP, 2)


def test_sessions():
    h = sh.Host()
    raw = encode(OPEN, (17, 99))
    for packet in (sh.frame(b'GX' + raw[2:]), sh.frame(b'GL\x02' + raw[3:]),
                   wire(OPEN, boot=0), wire(OPEN, seq=0), wire(OPEN, 1, boot=17),
                   wire(PING, 1), wire(DROP), wire(READY), wire(DONE), wire(KEEP, 1), wire(255)):
        assert not h.feed(packet) and h.boot is None
    assert h.feed(REQUEST) == REPLY
    assert h.card == {'turn': 'right', 'distance_m': 120, 'session': [BOOT, SEQ]}
    assert not h.feed(wire(PING, 0) + wire(PING, 2) + wire(PING, 1, boot=17))
    assert h.feed(wire(PING, 1)) == wire(KEEP, 1)
    assert not h.feed(REQUEST + wire(OPEN, seq=1) + wire(PING, 1) + wire(DROP, 1))
    assert h.feed(wire(PING, 2)) == wire(KEEP, 2)
    nxt = SEQ + 1
    assert h.feed(wire(OPEN, seq=nxt)) == wire(READY, seq=nxt)
    assert not h.feed(wire(DROP) + wire(PING, 3) + wire(PING, 3, nxt))
    assert h.feed(wire(PING, 1, nxt)) == wire(KEEP, 1, nxt)
    assert not h.feed(wire(DROP, seq=nxt) + wire(PING, 2, nxt) + wire(OPEN, seq=nxt))
    assert h.card is None and not h.feed(wire(OPEN, seq=nxt + 1, boot=17))
    assert h.feed(wire(OPEN, seq=0xffffffff)) == wire(READY, seq=0xffffffff)
    assert not h.feed(wire(OPEN, seq=1))


def test_long_stream():
    host = sh.Host()
    data, expected = bytearray(REQUEST), bytearray(REPLY)
    for pulse in range(1, 4097):
        msg = wire(PING, pulse)
        data.extend(b'\x00\xff\x7e\x7d' + msg[:4] + msg[5:] + msg + msg)
        expected.extend(wire(KEEP, pulse))
    actual = bytearray()
    pos = 0
    while pos < len(data):
        size = 1 + pos % 197
        actual.extend(host.feed(data[pos:pos + size]))
        pos += size
    assert actual == expected and host.beat == 4096


LIMIT = 5


def start(*args):
    return subprocess.Popen([sys.executable, '-B', sh.__file__, *args],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)


def stop(p):
    if p.poll() is None:
        p.kill()
        p.wait(timeout=LIMIT)
    p.stdin.close()
    p.stdout.close()


def expect(fd, expected):
    deadline = time.monotonic() + LIMIT
    buf = bytearray()
    while len(buf) < len(expected):
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            raise TimeoutError('missing response: ' + repr(buf))
        data = os.read(fd, 4096)
        assert data, 'unexpected EOF'
        buf.extend(data)
    assert buf == expected, (buf, expected)


def test_bridge():
    other = wire(OPEN, seq=SEQ + 1, boot=17)
    p = start('--bridge')
    try:
        # Wait for each newline before sending another, verifying flush.
        for chunk, result in [(REQUEST[:6], b''), (b'', b''), (REQUEST[6:], REPLY),
                              (REQUEST, b''), (wire(PING, 1) + wire(PING, 2),
                                               wire(KEEP, 1) + wire(KEEP, 2)),
                              (wire(DROP) + wire(PING, 3) + other, b'')]:
            p.stdin.write(chunk.hex().encode() + b'\n')
            expect(p.stdout.fileno(), (result.hex() or '-').encode() + b'\n')
        p.stdin.close()
        assert p.wait(timeout=LIMIT) == 0 and p.stdout.read() == b''
    finally:
        stop(p)
    # A different boot requires an explicit restart.
    p = start('--bridge')
    try:
        out, _ = p.communicate(other.hex().encode() + b'\n', timeout=LIMIT)
        assert p.returncode == 0 and out == wire(READY, seq=SEQ + 1, boot=17).hex().encode() + b'\n'
    finally:
        stop(p)


def test_tty():
    master, slave = os.openpty()
    try:
        old = termios.tcgetattr(slave)
        p = start('--tty', os.ttyname(slave))
        try:
            deadline = time.monotonic() + LIMIT
            while termios.tcgetattr(slave) == old:
                assert p.poll() is None, 'tty process exited early'
                if time.monotonic() >= deadline:
                    raise TimeoutError('tty not configured')
                select.select([p.stdout], [], [], 0.01)
            i, o, c, l, rx, tx, cc = termios.tcgetattr(slave)
            assert i == o == l == 0 and rx == tx == termios.B115200
            assert (c & termios.CSIZE) == termios.CS8 and c & termios.CREAD
            assert not c & (termios.CSTOPB | termios.PARENB | getattr(termios, 'CRTSCTS', 0))
            os.set_blocking(master, False)
            sh.write_all(master, b'\x11\x13\x0a\x0d' + REQUEST[:6])
            sh.write_all(master, REQUEST[6:] + wire(PING, 1))
            expect(master, REPLY + wire(KEEP, 1))
            # Valid final request serves as a barrier after invalid traffic.
            sh.write_all(master, wire(PING, 3) + wire(DROP) + wire(PING, 2)
                         + wire(OPEN, seq=SEQ + 1))
            expect(master, wire(READY, seq=SEQ + 1))
            p.send_signal(signal.SIGINT)
            assert p.wait(timeout=LIMIT) == 0
            assert termios.tcgetattr(slave) == old and p.stdout.read() == b''
        finally:
            stop(p)
    finally:
        os.close(slave)
        os.close(master)


if __name__ == '__main__':
    if not __debug__:
        sys.exit('run without -O')
    for case in (test_frames, test_sessions, test_long_stream, test_bridge, test_tty):
        case()
        print('PASS', case.__name__)
