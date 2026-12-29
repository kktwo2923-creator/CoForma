#ifndef COFORMA_POWER_H
#define COFORMA_POWER_H
#include "guard.h"

/* Demand is not a physical Linux power state. Link is an orthogonal lease. */
enum Demand { ABSENT, STANDBY, LIGHT, APP, PERFORMANCE };
enum Link { DOWN, STARTING, PREPARING, SERVING, GRACE };
enum { WAKE=7, AWAKE=8, WAKE_MS=300, RELEASE_MS=20, LOCAL_MS=80,
       COOL_MS=500, BURST_MS=1000, DEFAULT_GRACE_MS=250, MAX_GAP_MS=10 };

typedef struct {
    bool fit, tap, local, fast, hot, low, critical;
} Inputs;

typedef struct {
    Guard g;
    enum Link link;
    enum Demand demand;
    uint32_t grace_ms, tail_at, last_limit, fast_at, local_at, up_at[2];
    bool released[2], local_on, capped, fast_on, burst_used;
} Power;

/* A single owner calls step once per sample. Outputs are requests, not power cuts. */
typedef void (*Emit)(const uint8_t *frame);
void power_init(Power *p, uint32_t boot, uint32_t grace_ms);
void power_step(Power *p, uint32_t now, Inputs in, const uint8_t *reply, Emit emit);
/* A restriction seen on a final read must survive the next tick. */
void power_limit(Power *p, uint32_t now);
static inline bool hold(const Power *p) { return p->link != DOWN; }
#endif
