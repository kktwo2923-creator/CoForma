#include "wire.h"

/* CRC-16/CCITT-FALSE, for accidental line errors only. */
static uint16_t check(const uint8_t *p) {
    uint16_t crc = 0xffff;
    for (unsigned i=0; i<FRAME_SIZE; ++i) {
        crc ^= (uint16_t)p[i] << 8;
        for (unsigned j=0; j<8; ++j)
            crc = (uint16_t)((crc << 1) ^ ((crc & 0x8000) ? 0x1021 : 0));
    }
    return crc;
}

unsigned wire_pack(const uint8_t data[FRAME_SIZE], uint8_t out[MAX_WIRE]) {
    unsigned n = 0;
    uint16_t crc = check(data);
    out[n++] = FLAG;
    for (unsigned i=0; i<BODY; ++i) {
        uint8_t b = (i<FRAME_SIZE) ? data[i] : (i==FRAME_SIZE ? (crc>>8) : (crc&0xff));
        if (b==ESC || b==FLAG) {
            out[n++] = ESC;
            b ^= 0x20;
        }
        out[n++] = b;
    }
    out[n++] = FLAG;
    return n;
}

bool wire_feed(Receiver *r, uint8_t b) {
    if (b == FLAG) {
        bool ok = r->inside && !r->escape && r->used == BODY &&
            check(r->bytes) == ((uint16_t)r->bytes[FRAME_SIZE]<<8 | r->bytes[FRAME_SIZE+1]);
        r->used = 0;
        r->inside = true;
        r->escape = false;
        return ok;
    }
    if (!r->inside) return false;
    if (r->escape) {
        if (b != (ESC ^ 0x20) && b != (FLAG ^ 0x20)) {
            r->inside = false;
            return false;
        }
        b ^= 0x20;
        r->escape = false;
    } else if (b == ESC) {
        r->escape = true;
        return false;
    }
    if (r->used >= BODY) r->inside = false;
    else r->bytes[r->used++] = b;
    return false;
}
