#include <stdio.h>
#include <stdlib.h>
#include "power.h"

static unsigned n, frames;
#define TEST(t) do { ++n; if (!(t)) { fprintf(stderr,"failure line %d: %s\n",__LINE__,#t); exit(1); } } while (0)
static Power p;
static Inputs in;
static uint8_t last[FRAME_SIZE];
static void capture(const uint8_t *pkt) {
    for (unsigned i=0;i<FRAME_SIZE;i++) last[i]=pkt[i];
    ++frames;
}
static void sample(uint32_t t, const uint8_t *reply) {
    frames=0;
    power_step(&p,t,in,reply,capture);
    TEST(guard_gate(&p.g)==(p.link==SERVING));
    TEST((p.demand==APP || p.demand==PERFORMANCE)==guard_gate(&p.g));
    TEST(!p.fast_on || (p.demand==PERFORMANCE && !p.capped && in.fast));
    TEST(!p.local_on || (p.demand==LIGHT && !guard_live(&p.g)));
    TEST((in.fit && !in.critical) || (!hold(&p) && !p.local_on));
    TEST(frames<=1);
}
static void advance(uint32_t t) { sample(t,NULL); }
static void reply(uint32_t t, unsigned op, uint32_t arg) {
    uint8_t msg[FRAME_SIZE];
    guard_encode(&p.g,(enum Op)op,msg);
    put32(msg+12,arg);
    sample(t,msg);
}
static void init(uint32_t t, uint32_t tail) {
    power_init(&p,33,tail);
    in=(Inputs){.fit=true};
    advance(t-80u); advance(t-21u);
    TEST(p.demand==ABSENT);
    advance(t-20u);
    TEST(p.demand==STANDBY);
}
static void start(uint32_t t, uint32_t tail) {
    init(t,tail);
    in.tap=true; advance(t); in.tap=false;
    TEST(p.link==STARTING && hold(&p) && p.demand==LIGHT && frames==1 && last[3]==WAKE);
}
static void visible(uint32_t t, uint32_t tail) {
    start(t-2u,tail);
    reply(t-1u,AWAKE,0);
    TEST(p.link==PREPARING && frames==1 && last[3]==OPEN && !guard_gate(&p.g));
    reply(t,READY,0);
    TEST(p.demand==APP && !frames);
}

static void bounds(uint32_t t) {
    init(t,250); in.local=true; advance(t); TEST(p.local_on && !hold(&p));
    advance(t+79); TEST(p.local_on); advance(t+80); TEST(!p.local_on);
    advance(t+81); TEST(!p.local_on && !hold(&p));
    start(t,250);reply(t+1,READY,0);TEST(p.link==STARTING && !frames);
    reply(t+2,AWAKE,1);TEST(p.link==STARTING && !frames);
    reply(t+299,AWAKE,0);TEST(p.link==PREPARING && frames==1);
    reply(t+350,DONE,0); TEST(p.link==PREPARING);
    reply(t+699,READY,0);TEST(p.demand==APP);
    start(t,250);reply(t+300,AWAKE,0);TEST(!hold(&p) && frames==1 && last[3]==DROP);
    reply(t+301,READY,0);TEST(!hold(&p));
    start(t,250);reply(t+299,AWAKE,0);reply(t+700,READY,0);TEST(!hold(&p));
    visible(t,250);advance(t+100);TEST(last[3]==PING && frames==1);
    reply(t+400,KEEP,1);TEST(!hold(&p) && last[3]==DROP);
    visible(t,250);reply(t+1,DONE,0);TEST(p.link==GRACE);
    advance(t+250);TEST(p.link==GRACE);advance(t+251);TEST(p.link==DOWN);
    visible(t,0);reply(t+1,DONE,0);TEST(!hold(&p));
    visible(t,250);in.hot=true;reply(t+1,DONE,0);TEST(!hold(&p));
    visible(t,250);in.low=true;in.fast=true;advance(t+1);TEST(p.capped && !p.fast_on);
    in.low=false;
    for (unsigned i=1;i<=5;i++) {
        advance(t+100*i); TEST(p.capped && !p.fast_on);
        reply(t+100*i+1,KEEP,i);
    }
    TEST(!p.capped && p.fast_on);
    in.hot=true; advance(t+502);TEST(!p.fast_on && p.demand==APP);
    in.hot=false; advance(t+503);TEST(!p.fast_on);
    visible(t,250);in.fast=true;advance(t+1);
    for(unsigned i=1;i<=10;i++) {
        advance(t+100*i); TEST(p.fast_on); reply(t+100*i+1,KEEP,i);
    }
    TEST(!p.fast_on && p.demand==APP);
    in.fast=false;advance(t+1002);in.fast=true;advance(t+1003);TEST(!p.fast_on);
    in.critical=true;advance(t+1004); TEST(!hold(&p) && last[3]==DROP);
    visible(t,250);reply(t+10,DONE,0);in.fit=false;advance(t+11);TEST(!hold(&p));
    visible(t,250);in.fast=true;advance(t+1);TEST(p.fast_on);
    power_limit(&p,t+1); /* hot only at the final output sample */
    TEST(!p.fast_on && p.capped && p.demand==APP);
    advance(t+2);TEST(!p.fast_on && p.capped && p.burst_used);
    reply(t+99,DONE,0);power_limit(&p,t+99);TEST(!hold(&p));
    advance(t+598);TEST(p.capped);advance(t+599);TEST(!p.capped);
    visible(t,250);reply(t+1,DONE,0);TEST(p.link==GRACE);
    power_limit(&p,t+1);TEST(!hold(&p));
    init(t,250);in.tap=true;in.local=true;advance(t); TEST(!p.local_on && p.link==STARTING);
    in.fit=false; reply(t+1,AWAKE,0); TEST(!hold(&p) && last[3]==DROP);
}

/* Replay a reproducible mixture; invariants above are checked on every step. */
static void interleave(void) {
    uint32_t seed=93, t=UINT32_MAX-1000;
    power_init(&p,93,250);
    for(unsigned i=0;i<20000;i++) {
        seed=seed*1664525u+1013904223u;
        t+=1+(seed>>28);
        in=(Inputs){.fit=(seed&127u)!=0, .tap=!!(seed&256u), .local=!!(seed&512u),
            .low=(seed%71u)==0,.fast=(seed%9u)!=0, .hot=(seed%67u)==0,
            .critical=(seed%257u)==0};
        if (p.link==STARTING && seed%5u) reply(t,AWAKE,0);
        else if (p.link==PREPARING && seed%7u) reply(t,READY,0);
        else if (p.link==SERVING && seed%25u==0) reply(t,DONE,0);
        else if (p.g.outstanding) reply(t,KEEP,p.g.pulse+1);
        else advance(t);
    }
}
int main(void) {
    bounds(2000); bounds(31); bounds(UINT32_MAX-50); bounds(UINT32_MAX-280);
    printf("PASS deterministic boundary assertions: %u\n",n);
    n=0; interleave();
    printf("PASS 20000 interleaved samples: %u invariants\n",n);
    return 0;
}
