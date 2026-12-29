"""CoForma Lab 03: application handshake over a line-based serial bridge."""
import json
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..')))
from lab02.host.serial_host import Host as SerialHost, frame
from linux_service import FRAME, OPEN, READY, KEEP, DONE, DROP, PING, encode

WAKE, AWAKE = 7, 8


class Host(SerialHost):
    def __init__(self):
        super().__init__()
        self.state = 'idle'
        self.cards = 0

    def status(self):
        return dict(boot=self.boot or 0, seq=self.latest, beat=self.beat,
                    state=self.state, cards=self.cards)

    def _clear(self, state='idle'):
        # Keep the boot binding and high-water mark even when idle.
        self.card = None
        self.beat = 0
        self.state = state

    def handle(self, message):
        magic, version, op, boot, seq, value = FRAME.unpack(message)
        if (magic, version) != (b'GL', 1) or not boot or not seq:
            return
        session = boot, seq
        if op == WAKE:
            if value or self.boot not in (None, boot) or seq <= self.latest:
                return
            self.boot, self.latest = session
            self._clear('awake')
            return encode(AWAKE, session)

        if session != (self.boot, self.latest) or self.state == 'idle':
            return
        if op == DROP and not value:
            self._clear()
        elif op == OPEN and not value and self.state == 'awake':
            self.card = {'turn': 'right', 'distance_m': 120, 'session': list(session)}
            self.cards += 1
            self.state = 'app'
            return encode(READY, session)
        elif op == PING and self.state == 'app' and value == self.beat + 1:
            self.beat = value
            return encode(KEEP, session, value)

    def done(self):
        if self.state != 'app':
            return b''
        reply = frame(encode(DONE, (self.boot, self.latest)))
        self._clear()
        return reply


def bridge():
    host = Host()
    for raw in sys.stdin.buffer:
        line = raw.rstrip(b'\r\n')
        if line == b'status':
            print(json.dumps(host.status(), separators=(',', ':')), flush=True)
            continue
        if line == b'done':
            reply = host.done()
        else:
            try:
                chunk = bytes.fromhex(line.decode('ascii'))
            except ValueError:
                chunk = b''
            reply = host.feed(chunk)
        print(reply.hex() or '-', flush=True)


if __name__ == '__main__':
    if len(sys.argv) != 1:
        sys.exit('usage: power_host.py')
    bridge()
