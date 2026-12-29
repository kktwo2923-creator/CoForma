/* Lab 02: Cortex-M0+ model. One task owns the guard, UART and two outputs. */
#include "FreeRTOS.h"
#include "task.h"
#include "guard.h"
#include "pins.h"
#include "wire.h"

static Guard guard;
static Receiver rx;
static StaticTask_t control;
static StackType_t stack[512];
static uint8_t tx[128], rd, wr;
static bool tx_failed;

/* Never block local removal on serial flow control. A full queue latches off. */
static void post(const uint8_t *msg) {
    uint8_t buf[MAX_WIRE];
    unsigned n = wire_pack(msg, buf);
    if (tx_failed || n > ((rd + 127u - wr) & 127u)) {
        tx_failed = true;
        guard_offline(&guard);
        CLR = PERMIT | BEAT;
        return;
    }
    for (unsigned i=0; i<n; ++i) {
        tx[wr] = buf[i];
        wr = (wr+1u)&127u;
    }
}
static void notify(enum Op op) {
    uint8_t packet[FRAME_SIZE];
    guard_encode(&guard, op, packet);
    post(packet);
}
static void service_uart(uint32_t now) {
    /* Bounded FIFO consumption. Empty, erroneous or malformed frames never
     * authorize output. A UART fault invalidates the current partial frame. */
    for (unsigned n=0; n<24 && !(UART(0x18)&0x10u); ++n) {
        uint32_t data = UART(0);
        if (data & 0xf00u) {
            rx = (Receiver){0};
            UART(4) = 0;
        } else if (wire_feed(&rx, (uint8_t)data)) {
            guard_reply(&guard, now, rx.bytes, FRAME_SIZE);
        }
    }
}
static void flush(void) {
    for (unsigned n=0; n<8 && rd!=wr && !(UART(0x18)&0x20u); ++n) {
        UART(0) = tx[rd];
        rd = (rd+1u)&127u;
    }
}

static void run(void *arg) {
    (void)arg;
    uint64_t prev = micros();
    uint32_t fraction = 0, now = 0, beat = 0, released = 0;
    bool button_up = false, granted = false;
    for (;;) {
        uint64_t us = micros(), gap = us - prev;
        prev = us;
        unsigned pins = INPUT;
        bool ok = !tx_failed && gap <= 10000u && (pins & WEAR) == WEAR;
        bool was_live = guard_live(&guard);
        if (!ok) {
            CLR = PERMIT | BEAT; /* first action, even before draining the UART */
            granted = false;
            button_up = false;
        }
        /* Drop a stalled session instead of catching up through stale frames.
         * A long gap requires fresh fit and a released button. */
        if (gap > 10000u) {
            rx = (Receiver){0};
            fraction = 0;
        } else {
            fraction += gap;
            while (fraction >= 1000u) { fraction -= 1000u; ++now; }
        }
        guard_fit(&guard, now, ok);
        if (was_live && !guard_live(&guard)) {
            CLR = PERMIT | BEAT;
            granted = false;
            notify(DROP);
        }
        service_uart(now);
        if (!ok || guard.phase != IDLE) button_up = false;
        else if (!(pins & BUTTON)) {
            if (!button_up) released = now;
            button_up = true;
        } else {
            if (button_up && now-released >= 20u && guard_request(&guard, now)) notify(OPEN);
            button_up = false;
        }
        uint8_t ping[FRAME_SIZE];
        if (guard_ping(&guard, now, ping)) post(ping);
        flush();
        if (!guard_gate(&guard) || tx_failed || (INPUT & WEAR) != WEAR) {
            CLR = PERMIT | BEAT;
            granted = false;
            if (guard_gate(&guard)) {
                guard_fit(&guard, now, false);
                notify(DROP);
            }
        } else if (!granted) {
            beat = now;
            SET = PERMIT | BEAT;
            granted = true;
        } else if (now-beat >= 10u) {
            beat = now;
            TOGGLE = BEAT;
        }
        vTaskDelay(1);
    }
}

void lab_start(uint32_t boot) {
    prepare_io();
    guard_init(&guard, boot);
    configASSERT(xTaskCreateStatic(run, "cf.rt", 512, NULL, 2, stack, &control));
    vTaskStartScheduler();
    lab_fault();
}
