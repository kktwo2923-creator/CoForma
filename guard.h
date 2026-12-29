#ifndef GLASS_GUARD_H
#define GLASS_GUARD_H

/* Policy only. No OS, transport, driver, or allocation dependency. */
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

enum { FIT_MS = 60, ACK_MS = 700, PING_MS = 100, LEASE_MS = 400, FRAME_SIZE = 16 };
enum Phase { AWAY, FITTING, IDLE, WAIT_READY, VISIBLE };
enum Why { BOOT, REMOVED, NO_READY, LEASE_LOST, APP_DONE, LINK_LOST };
enum Op { OPEN = 1, READY, KEEP, DONE, DROP, PING };

typedef struct {
    enum Phase phase;
    enum Why why;  /* last stop, not the current phase */
    uint32_t boot, seq, since, pulse, rejected, sent;
    bool outstanding;
} Guard;

/* At most one unanswered ping. Only its exact echo may renew the lease. */
bool guard_ping(Guard *g, uint32_t now, uint8_t out[FRAME_SIZE]);

/* One owner per guard. Call poll before processing events at a given time.
 * Use monotonic ms (mod 2^32); service well before a clock wrap. */
void guard_init(Guard *g, uint32_t boot);
void guard_poll(Guard *g, uint32_t now);
void guard_fit(Guard *g, uint32_t now, bool worn);
bool guard_request(Guard *g, uint32_t now);
void guard_offline(Guard *g);
bool guard_reply(Guard *g, uint32_t now, const uint8_t *data, size_t size);
void guard_encode(const Guard *g, enum Op op, uint8_t out[FRAME_SIZE]);
static inline bool guard_gate(const Guard *g) { return g->phase == VISIBLE; }
static inline bool guard_live(const Guard *g) {
    return g->phase == WAIT_READY || guard_gate(g);
}
static inline void put32(uint8_t *p, uint32_t v) {
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(v >> (8u*i));
}
#endif
