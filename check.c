#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "guard.h"

static unsigned checks;
#define CHECK(x) do { ++checks; if (!(x)) { \
    fprintf(stderr, "fail line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

static Guard start(uint32_t boot, uint32_t now) {
    Guard g;
    guard_init(&g, boot);
    guard_fit(&g, now - FIT_MS, true);
    CHECK(guard_request(&g, now));
    return g;
}

static void wear_tests(void) {
    Guard g;
    guard_init(&g, 42);
    CHECK(!guard_gate(&g) && !guard_request(&g, 0));
    guard_fit(&g, 10, true);
    guard_fit(&g, 20, false);
    guard_fit(&g, 50, true);
    guard_fit(&g, 70, true);  /* redundant on-sample */
    CHECK(!guard_request(&g, 109));
    CHECK(guard_request(&g, 110));
    CHECK(!guard_request(&g, 120) && g.seq == 1);
    uint8_t p[FRAME_SIZE];
    guard_encode(&g, READY, p);
    guard_fit(&g, 130, false);
    CHECK(!guard_reply(&g, 130, p, sizeof p));
    CHECK(!guard_request(&g, 900));
    guard_fit(&g, 1000, true);
    CHECK(guard_request(&g, 1060) && g.seq == 2);
    CHECK(!guard_reply(&g, 1061, p, sizeof p) && !guard_gate(&g));
    guard_encode(&g, READY, p);
    CHECK(guard_reply(&g, 1062, p, sizeof p));
    CHECK(!guard_request(&g, 1070));
    guard_fit(&g, 1100, false);
    CHECK(!guard_gate(&g) && g.phase == AWAY);
    guard_init(&g, 0);
    guard_fit(&g, 0, true);
    CHECK(!guard_request(&g, 60));
    guard_init(&g, 1);
    guard_fit(&g, 0, true);
    g.seq = UINT32_MAX;
    CHECK(!guard_request(&g, 60));
}

static void protocol_tests(void) {
    Guard g = start(0x11223344u, 300);
    uint8_t p[FRAME_SIZE + 1] = {0};
    guard_encode(&g, OPEN, p);
    uint8_t sample[] = {71,76,1,1,68,51,34,17,1,0,0,0,0,0,0,0};
    CHECK(!memcmp(p, sample, sizeof sample));
    CHECK(!guard_reply(&g, 301, p, FRAME_SIZE));
    CHECK(!guard_reply(&g, 301, NULL, FRAME_SIZE));
    guard_encode(&g, READY, p);
    for (size_t n=0; n<=FRAME_SIZE+1; n++)
        if (n != FRAME_SIZE) CHECK(!guard_reply(&g, 301, p, n));
    for (unsigned i=0; i<FRAME_SIZE; ++i) {
        p[i] ^= 0x80;
        CHECK(!guard_reply(&g, 302, p, FRAME_SIZE));
        p[i] ^= 0x80;
    }
    CHECK(!guard_gate(&g));
    guard_encode(&g, KEEP, p); put32(p+12, 1);
    CHECK(!guard_reply(&g, 303, p, FRAME_SIZE));
    guard_encode(&g, READY, p);
    CHECK(guard_reply(&g, 304, p, FRAME_SIZE));
    CHECK(!guard_reply(&g, 305, p, FRAME_SIZE) && g.since == 304);
    guard_encode(&g, KEEP, p); put32(p+12, 1);
    CHECK(!guard_reply(&g, 306, p, FRAME_SIZE));
    CHECK(!guard_ping(&g, 403, p));
    CHECK(guard_ping(&g, 404, p) && p[3] == PING && p[12] == 1);
    CHECK(!guard_ping(&g, 505, p));
    p[3] = KEEP; put32(p+12, 2);
    CHECK(!guard_reply(&g, 506, p, FRAME_SIZE));
    put32(p+12, 1);
    CHECK(guard_reply(&g, 520, p, FRAME_SIZE) && g.since == 404);
    CHECK(!guard_reply(&g, 521, p, FRAME_SIZE) && g.since == 404);
    CHECK(guard_ping(&g, 522, p));
    p[3] = KEEP; put32(p+12, 1);
    CHECK(!guard_reply(&g, 523, p, FRAME_SIZE));
    guard_encode(&g, DONE, p);
    CHECK(guard_reply(&g, 524, p, FRAME_SIZE));
    CHECK(!guard_live(&g) && g.why == APP_DONE);
    g = start(1, 320);
    guard_encode(&g, READY, p);
    g = start(2, 350);
    CHECK(!guard_reply(&g, 351, p, FRAME_SIZE));
    guard_offline(&g);
    CHECK(!guard_live(&g) && g.why == LINK_LOST);
}

static void limits(uint32_t now) {
    uint8_t p[FRAME_SIZE];
    Guard g = start(99, now);
    guard_encode(&g, READY, p);
    Guard before = g, late = g;
    CHECK(guard_reply(&before, now+ACK_MS-1u, p, sizeof p));
    CHECK(!guard_reply(&late, now+ACK_MS, p, sizeof p) && late.why == NO_READY);
    CHECK(!guard_reply(&late, now+ACK_MS+1u, p, sizeof p));
    CHECK(guard_reply(&g, now, p, sizeof p));
    CHECK(guard_ping(&g, now+PING_MS, p));
    p[3] = KEEP;
    late = g;
    CHECK(!guard_reply(&late, now+LEASE_MS, p, sizeof p));
    CHECK(!guard_gate(&late) && late.why == LEASE_LOST);
    CHECK(guard_reply(&g, now+LEASE_MS-1u, p, sizeof p));
    guard_poll(&g, now+PING_MS+LEASE_MS-1u);
    CHECK(guard_gate(&g));
    guard_poll(&g, now+PING_MS+LEASE_MS);
    CHECK(!guard_gate(&g) && !g.outstanding);
    CHECK(!guard_reply(&g, now+PING_MS+LEASE_MS+1u, p, sizeof p));
    g = start(99, now);
    guard_encode(&g, READY, p);
    CHECK(guard_reply(&g, now, p, sizeof p));
    g.pulse = UINT32_MAX;
    CHECK(!guard_ping(&g, now+100u, p));
    guard_poll(&g, now+LEASE_MS);
    CHECK(!guard_gate(&g));
}

int main(void) {
    wear_tests();
    protocol_tests();
    limits(4000);
    limits(30);                   /* fit across wrap */
    limits(UINT32_MAX - 50u);      /* ping across wrap */
    limits(UINT32_MAX - 350u);     /* deadlines across wrap */
    printf("guard: %u assertions passed\n", checks);
    return 0;
}
