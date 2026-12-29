/* Simulation adapter: outputs are policy requests, never physical rail controls. */
#include "FreeRTOS.h"
#include "task.h"
#include "power.h"
#include "pins.h"
#include "wire.h"

#define FAST PIN(19)
#define HOST PIN(20)
#define BUZZ PIN(21)
#define ALL (FAST|HOST|BUZZ|BEAT|PERMIT)
#define SETTINGS REG(0x20040004u)
#define REPORT REG(0x20040008u)

static Power state;
static StaticTask_t task;
static StackType_t stack[512];
static Receiver rx;
static uint8_t queue[128], rd, wr;
static bool failed;

static void enqueue(const uint8_t *p) {
    uint8_t bytes[MAX_WIRE];
    unsigned n=wire_pack(p,bytes);
    if (failed || n>((rd+127u-wr)&127u)) {
        failed=true;
        CLR=ALL;
        return;
    }
    for (unsigned i=0;i<n;i++) {
        queue[wr]=bytes[i];
        wr=(wr+1u)&127u;
    }
}
static const uint8_t *input_frame(void) {
    for (unsigned n=0;n<24 && !(UART(0x18)&0x10u);++n) {
        uint32_t v=UART(0);
        if (v&0xf00u) { rx=(Receiver){0}; UART(4)=0; }
        else if (wire_feed(&rx,(uint8_t)v)) return rx.bytes;
    }
    return NULL;
}
static void flush(void) {
    for (unsigned n=0;n<8 && rd!=wr && !(UART(0x18)&0x20u);++n) {
        UART(0)=queue[rd];
        rd=(rd+1u)&127u;
    }
}
static Inputs read_inputs(bool stalled) {
    uint32_t v=INPUT;
    return (Inputs){.fit=!failed && !stalled && (v&WEAR)==WEAR,
        .tap=!!(v&BUTTON), .local=!!(v&PIN(6)), .fast=!!(v&PIN(7)),
        .hot=!!(v&PIN(8)), .low=!!(v&PIN(9)), .critical=!!(v&PIN(10))};
}
static void run(void *arg) {
    (void)arg;
    uint64_t prev=micros();
    uint32_t now=0, rem=0, beat=0;
    bool active=false;
    for (;;) {
        uint64_t t=micros(), gap=t-prev;
        prev=t;
        bool stalled=gap > MAX_GAP_MS*1000u;
        Inputs in=read_inputs(stalled);
        if (!in.fit || in.critical) { CLR=ALL; active=false; }
        if (stalled) {
            rem=0; rx=(Receiver){0}; rd=wr;
        } else {
            rem+=(uint32_t)gap;
            while (rem>=1000u) { ++now; rem-=1000u; }
        }
        const uint8_t *reply=input_frame();
        power_step(&state,now,in,reply,enqueue);
        Inputs final=read_inputs(stalled);
        if (final.hot || final.low || final.critical) power_limit(&state,now);
        if ((!final.fit || final.critical) && in.fit && !in.critical) {
            CLR=ALL;
            power_step(&state,now,final,NULL,enqueue);
        }
        if (failed) {
            CLR=ALL;
            active=false;
        } else {
            if (hold(&state)) SET=HOST;
            if (!guard_gate(&state.g)) {
                CLR=FAST|PERMIT|BEAT;
                active=false;
            } else {
                if (!active) { SET=PERMIT|BEAT; beat=now; active=true; }
                else if (now-beat>=10u) { beat=now; TOGGLE=BEAT; }
                if (state.fast_on && !final.hot && !final.low) SET=FAST;
                else CLR=FAST;
            }
            if (state.local_on) SET=BUZZ; else CLR=BUZZ;
            if (!hold(&state)) CLR=HOST;
            flush();
        }
        /* Observer-only scratch register; the test driver never writes it. */
        REPORT=(uint32_t)state.demand | ((uint32_t)state.link<<8) |
               ((uint32_t)state.capped<<16) | ((uint32_t)failed<<17);
        vTaskDelay(1);
    }
}
void lab_start(uint32_t boot) {
    prepare_io();
    CLR=ALL;
    for (unsigned k=6;k<=10;k++) { PAD(k)=0x56; FUNC(k)=5; }
    FUNC(19)=5; FUNC(20)=5; FUNC(21)=5;
    OUT_ENABLE=FAST|HOST|BUZZ;
    uint32_t tail=SETTINGS;
    configASSERT(tail<=2000u);
    power_init(&state,boot,tail);
    configASSERT(xTaskCreateStatic(run,"cf.power",512,NULL,2,stack,&task));
    vTaskStartScheduler();
    lab_fault();
}
