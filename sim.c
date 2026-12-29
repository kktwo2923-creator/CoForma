/* Host-only adapter. The test probe and the Linux service have distinct FDs.
 * Only the guard task changes policy state. Never wait for the Linux peer. */
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <time.h>
#include "FreeRTOS.h"
#include "task.h"
#include "guard.h"

static int probe_fd, app_fd;
static bool connected = true;
static Guard state;

static uint32_t millis(void) {
    struct timespec ts;
    configASSERT(clock_gettime(CLOCK_MONOTONIC, &ts) == 0);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000 + (uint64_t)ts.tv_nsec / 1000000);
}

/* -1 = no message; 0 = disconnected / transport fault. A zero-length packet
 * also closes this lab link. One extra byte detects any oversized packet. */
static ssize_t take(int fd, uint8_t *out, size_t capacity) {
    ssize_t n = recv(fd, out, capacity, MSG_DONTWAIT);
    if (n >= 0) return n;
    if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) return -1;
    return 0;
}

static bool post(int fd, const uint8_t *p, size_t n) {
    return send(fd, p, n, MSG_DONTWAIT | MSG_NOSIGNAL) == (ssize_t)n;
}

static void offline(void) {
    connected = false;
    guard_offline(&state);
}

static void signal_app(enum Op op) {
    uint8_t bytes[FRAME_SIZE];
    guard_encode(&state, op, bytes);
    if (!post(app_fd, bytes, sizeof bytes)) offline();
}

/* Test instrumentation only: five little-endian u32 after four bytes. */
static bool snapshot(void) {
    uint8_t p[24] = { state.phase, state.why, connected, guard_gate(&state) };
    put32(p+4, state.boot);
    put32(p+8, state.seq);
    put32(p+12, state.pulse);
    put32(p+16, state.rejected);
    put32(p+20, (uint32_t)xTaskGetTickCount());
    return post(probe_fd, p, sizeof p);
}

static uint32_t refresh(void) {
    uint32_t now = millis();
    bool live = guard_live(&state);
    guard_poll(&state, now);
    if (connected && live && !guard_live(&state)) signal_app(DROP);
    return now;
}

static void run_guard(void *arg) {
    (void)arg;
    for (;;) {
        uint8_t cmd[2] = {0};
        ssize_t nc = take(probe_fd, cmd, sizeof cmd);
        if (nc == 0 || nc > 1 || cmd[0] == 'Q') break;
        /* The probe uses stop-and-wait: no pipelined samples. */
        uint32_t now = refresh();
        if (cmd[0] == 'R') {
            bool live = guard_live(&state);
            guard_fit(&state, now, false);
            if (live && connected) signal_app(DROP);
        }
        if (cmd[0] == 'W') guard_fit(&state, now, true);
        /* At most four packets per pass; a busy peer cannot starve expiry. */
        for (int i = 0; connected && i < 4; i++) {
            uint8_t bytes[FRAME_SIZE + 1];
            ssize_t n = take(app_fd, bytes, sizeof bytes);
            if (n < 0) break;
            if (n == 0) { offline(); break; }
            now = refresh();
            if (connected) guard_reply(&state, now, bytes, (size_t)n);
        }
        now = refresh();
        if (connected && cmd[0] == 'T' && guard_request(&state, now)) signal_app(OPEN);
        uint8_t ping[FRAME_SIZE];
        now = refresh();
        if (connected && guard_ping(&state, now, ping) && !post(app_fd, ping, sizeof ping))
            offline();
        refresh();
        if (nc > 0 && !snapshot()) break;
        vTaskDelay(1);
    }
    guard_offline(&state);
    vTaskEndScheduler();
    abort();
}

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    char *end;
    unsigned long boot = strtoul(argv[1], &end, 10);
    if (!boot || *end || boot > UINT32_MAX) return 2;
    probe_fd = atoi(argv[2]);
    app_fd = atoi(argv[3]);
    if (probe_fd < 3 || app_fd < 3 || app_fd == probe_fd) return 2;
    guard_init(&state, (uint32_t)boot);
    if (xTaskCreate(run_guard, "glass.guard", 2048, NULL, 2, NULL) != pdPASS) return 3;
    vTaskStartScheduler();
    return 0;
}
