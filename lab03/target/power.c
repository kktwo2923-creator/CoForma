#include "power.h"

static void send(const Power *p, unsigned opcode, Emit emit) {
    uint8_t data[FRAME_SIZE];
    guard_encode(&p->g, (enum Op)opcode, data);
    emit(data);
}

static bool awake_matches(const Power *p, const uint8_t *b) {
    uint8_t expected[FRAME_SIZE];
    guard_encode(&p->g, (enum Op)AWAKE, expected);
    for (unsigned i=0;i<FRAME_SIZE;i++) if (expected[i]!=b[i]) return false;
    return true;
}

void power_init(Power *p, uint32_t boot, uint32_t grace_ms) {
    *p=(Power){.grace_ms=grace_ms};
    guard_init(&p->g,boot);
}

/* A held button across fitting/wake/cancellation is not a fresh request. */
static bool press(Power *p, unsigned k, bool down, uint32_t now) {
    if (!down) {
        if (!p->released[k]) p->up_at[k]=now;
        p->released[k]=true;
        return false;
    }
    bool fired=p->released[k] && now-p->up_at[k]>=RELEASE_MS;
    p->released[k]=false;
    return fired;
}

static void finish(Power *p, uint32_t now, bool normal, Emit emit) {
    if (!normal) send(p,DROP,emit);
    guard_offline(&p->g);
    p->link=normal && p->grace_ms ? GRACE : DOWN;
    p->tail_at=now;
    p->fast_on=p->local_on=false;
    p->released[0]=p->released[1]=false;
}

void power_limit(Power *p, uint32_t now) {
    p->capped=true;
    p->last_limit=now;
    p->fast_on=false;
    if (p->demand==PERFORMANCE) p->demand=APP;
    if (p->link==GRACE) p->link=DOWN;
}

void power_step(Power *p, uint32_t now, Inputs in, const uint8_t *b, Emit emit) {
    Guard *g=&p->g;
    bool limited=in.hot || in.low || in.critical;
    if (limited) power_limit(p,now);
    else if (p->capped && now-p->last_limit>=COOL_MS) p->capped=false;

    /* Order: withdrawal / expiry, current reply, new intent, policy. */
    bool live=guard_live(g);
    guard_fit(g,now,in.fit && !in.critical);
    if (g->phase==AWAY || g->phase==FITTING) {
        if (live) finish(p,now,false,emit);
        p->link=DOWN;
        p->local_on=p->fast_on=false;
        p->released[0]=p->released[1]=false;
        p->demand=ABSENT;
        return;
    }
    if (live && (!guard_live(g) || (p->link==STARTING && now-g->since>=WAKE_MS))) {
        finish(p,now,false,emit);
    } else if (b && p->link==STARTING) {
        if (awake_matches(p,b)) {
            p->link=PREPARING;
            send(p,OPEN,emit); /* keep original request deadline, never extend */
        }
    } else if (b && ((p->link==PREPARING && b[3]==READY) || p->link==SERVING)) {
        if (guard_reply(g,now,b,FRAME_SIZE)) {
            if (g->phase==IDLE) finish(p,now,true,emit);
            else if (guard_gate(g)) p->link=SERVING;
        }
    }
    if (p->link==GRACE && (p->capped || now-p->tail_at>=p->grace_ms)) p->link=DOWN;
    if (p->local_on && now-p->local_at>=LOCAL_MS) p->local_on=false;
    if (g->phase==IDLE) {
        bool local=press(p,1,in.local,now);
        if (press(p,0,in.tap,now) && guard_request(g,now)) {
            p->link=STARTING;
            p->local_on=p->fast_on=p->burst_used=false;
            send(p,WAKE,emit);
        } else if (local) {
            p->local_on=true;
            p->local_at=now;
        }
    } else {
        p->released[0]=p->released[1]=false;
    }
    uint8_t ping[FRAME_SIZE];
    if (guard_ping(g,now,ping)) emit(ping);
    if (p->link==SERVING) {
        if (p->capped || !in.fast || now-p->fast_at>=BURST_MS) p->fast_on=false;
        if (!p->burst_used && in.fast && !p->capped) {
            p->burst_used=p->fast_on=true;
            p->fast_at=now;
        }
        p->demand=p->fast_on ? PERFORMANCE : APP;
    } else {
        p->demand=(p->local_on || guard_live(g)) ? LIGHT : STANDBY;
    }
}
