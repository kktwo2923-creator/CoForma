"""CoForma offline card service over a byte stream, not a wake/display driver."""
import binascii
import errno
import os
import select
import sys
import termios
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..')))
from linux_service import FRAME, OPEN, READY, PING, KEEP, DROP, encode

FLAG, ESC = 0x7e, 0x7d
SIZE = FRAME.size + 2


def crc(data):
    # crc_hqx: MSB-first 0x1021, no final XOR.
    return binascii.crc_hqx(data, 0xffff).to_bytes(2, 'big')


def frame(message):
    if len(message) != FRAME.size:
        raise ValueError('invalid message length')
    body = message + crc(message)
    body = body.replace(b'\x7d', b'\x7d\x5d').replace(b'\x7e', b'\x7d\x5e')
    return b'\x7e' + body + b'\x7e'


class Host:
    def __init__(self):
        self.body = None     # Ignore input until the first or next flag.
        self.escaped = False
        self.boot = None
        self.latest = self.beat = 0
        self.card = None

    def handle(self, message):
        magic, version, op, boot, seq, pulse = FRAME.unpack(message)
        if (magic, version) != (b'GL', 1) or not boot or not seq:
            return
        session = boot, seq
        if op == OPEN and not pulse and seq > self.latest and self.boot in (None, boot):
            self.card = {'turn': 'right', 'distance_m': 120, 'session': list(session)}
            self.boot, self.latest = session
            self.beat = 0
            return encode(READY, session)
        if self.card is None or session != (self.boot, self.latest):
            return
        if op == DROP and not pulse:
            self.card = None  # Retain boot and high-water mark after DROP.
        elif op == PING and pulse == self.beat + 1:
            self.beat = pulse
            return encode(KEEP, session, pulse)

    def feed(self, chunk):
        replies = bytearray()
        for byte in chunk:
            buf = self.body
            if byte == FLAG:
                if buf is not None and not self.escaped and len(buf) == SIZE:
                    if crc(buf[:-2]) == buf[-2:]:
                        reply = self.handle(buf[:-2])
                        if reply:
                            replies.extend(frame(reply))
                # A delimiter also starts a new candidate, even after an error.
                self.body, self.escaped = bytearray(), False
            elif buf is not None:
                if len(buf) >= SIZE:
                    self.body = None
                elif self.escaped:
                    self.escaped = False
                    if byte in (FLAG ^ 0x20, ESC ^ 0x20):
                        buf.append(byte ^ 0x20)
                    else:
                        self.body = None
                elif byte == ESC:
                    self.escaped = True
                else:
                    buf.append(byte)
        return bytes(replies)


def bridge(host):
    for line in sys.stdin.buffer:
        try:
            data = binascii.unhexlify(line.rstrip(b'\r\n'))
        except binascii.Error:
            data = b''
        print(host.feed(data).hex() or '-', flush=True)


def write_all(fd, data):
    pending = memoryview(data)
    deadline = time.monotonic() + 5
    while pending:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([], [fd], [], remaining)[1]:
            raise TimeoutError('serial write timeout')
        try:
            n = os.write(fd, pending)
        except BlockingIOError:
            continue
        if not n:
            raise OSError('serial write returned zero')
        pending = pending[n:]


def tty(host, path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        old = termios.tcgetattr(fd)
        cc = old[6][:]
        cc[termios.VMIN], cc[termios.VTIME] = 1, 0
        mode = termios.CS8 | termios.CREAD | termios.CLOCAL
        speed = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, [0, 0, mode, 0, speed, speed, cc])
        try:
            while True:
                if not select.select([fd], [], [], 1)[0]:
                    continue  # Idle is not a protocol event.
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    continue
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                write_all(fd, host.feed(chunk))
        finally:
            try:
                termios.tcsetattr(fd, termios.TCSANOW, old)
            except termios.error as exc:
                if exc.args[0] != errno.EIO:  # PTY peer already gone
                    raise
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['--bridge']:
            bridge(Host())
        elif len(sys.argv) == 3 and sys.argv[1] == '--tty' and sys.argv[2]:
            tty(Host(), sys.argv[2])
        else:
            sys.exit('usage: serial_host.py --bridge | --tty PATH')
    except KeyboardInterrupt:
        pass
    except (OSError, termios.error) as error:
        sys.exit(str(error))
