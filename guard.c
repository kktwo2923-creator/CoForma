#include "guard.h"

static uint32_t get32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 |
           (uint32_t)p[3] << 24;
}

void guard_init(Guard *g, uint32_t boot) {
    *g = (Guard){ .phase = AWAY, .why = BOOT, .boot = boot };
}

static void stop(Guard *g, enum Why why) {
    g->phase = IDLE;
    g->why = why;
    g->pulse = 0;
    g->outstanding = false;
}

void guard_poll(Guard *g, uint32_t now) {
    const uint32_t age = now - g->since;
    if (g->phase == FITTING && age >= FIT_MS) g->phase = IDLE;
    else if (g->phase == WAIT_READY && age >= ACK_MS) stop(g, NO_READY);
    else if (g->phase == VISIBLE && age >= LEASE_MS) stop(g, LEASE_LOST);
}

void guard_fit(Guard *g, uint32_t now, bool worn) {
    guard_poll(g, now);
    if (!worn) {  /* Never debounce removal. */
        stop(g, REMOVED);
        g->phase = AWAY;
    } else if (g->phase == AWAY) {
        g->phase = FITTING;
        g->since = now;
    }
}

bool guard_request(Guard *g, uint32_t now) {
    guard_poll(g, now);
    if (g->phase != IDLE || g->boot == 0 || g->seq == UINT32_MAX) return false;
    ++g->seq;
    g->phase = WAIT_READY;
    g->since = now;
    return true;
}

void guard_offline(Guard *g) {
    if (guard_live(g)) stop(g, LINK_LOST);
}

/* Exactly one packet per message. Endpoints are trusted, not authenticated. */
void guard_encode(const Guard *g, enum Op op, uint8_t p[FRAME_SIZE]) {
    p[0] = 'G'; p[1] = 'L'; p[2] = 1; p[3] = (uint8_t)op;
    put32(p+4, g->boot);
    put32(p+8, g->seq);
    put32(p+12, 0);
}

bool guard_ping(Guard *g, uint32_t now, uint8_t out[FRAME_SIZE]) {
    guard_poll(g, now);
    if (!guard_gate(g) || g->outstanding || g->pulse == UINT32_MAX ||
        now - g->since < PING_MS) return false;
    guard_encode(g, PING, out);
    put32(out+12, g->pulse + 1u);
    g->outstanding = true;
    g->sent = now;
    return true;
}

bool guard_reply(Guard *g, uint32_t now, const uint8_t *p, size_t n) {
    guard_poll(g, now);  /* A reply exactly on its deadline has already expired. */
    if (p && n == FRAME_SIZE && p[0] == 'G' && p[1] == 'L' && p[2] == 1 &&
        guard_live(g) && get32(p+4) == g->boot && get32(p+8) == g->seq) {
        uint32_t counter = get32(p+12);
        if (p[3] == READY && !counter && g->phase == WAIT_READY) {
            g->phase = VISIBLE;
            g->since = now;
            return true;
        }
        if (p[3] == KEEP && guard_gate(g) && g->outstanding &&
            counter == g->pulse + 1u) {
            g->pulse = counter;
            g->outstanding = false;
            g->since = g->sent;  /* queued replies can't buy extra time */
            return true;
        }
        if (p[3] == DONE && !counter) {
            stop(g, APP_DONE);
            return true;
        }
    }
    ++g->rejected;
    return false;
}
