"""Linux demo service: prepare an offline card, NOT a display driver."""
import json
import socket
import struct
import sys

FRAME = struct.Struct('<2sBBIII')
OPEN, READY, KEEP, DONE, DROP, PING = range(1, 7)


def encode(op, session, pulse=0):
    return FRAME.pack(b'GL', 1, op, *session, pulse)


def serve(link):
    active = None
    latest = 0
    epoch = None
    beat = 0
    while True:
        data = link.recv(FRAME.size + 1)
        if not data:
            return
        if len(data) != FRAME.size:
            continue
        magic, version, op, boot, seq, value = FRAME.unpack(data)
        if (magic, version) != (b'GL', 1) or not boot or not seq:
            continue
        session = boot, seq
        if op == DROP and active == session and not value:
            active = None
        elif op == OPEN and not value and seq > latest and epoch in (None, boot):
            epoch, latest = session
            active, beat = session, 0
            # Mock payload only. No network, GNSS, account or user location.
            card = {'turn': 'right', 'distance_m': 120, 'session': list(session)}
            print(json.dumps(card), flush=True)
            link.sendall(encode(READY, active))
        elif op == PING and active == session and value == beat + 1:
            beat = value
            link.sendall(encode(KEEP, active, beat))


if __name__ == '__main__':
    try:
        with socket.socket(fileno=int(sys.argv[1])) as sock:
            serve(sock)
    except (BrokenPipeError, ConnectionResetError):
        pass
