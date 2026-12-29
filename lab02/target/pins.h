#ifndef CF_PINS_H
#define CF_PINS_H
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define PIN(i) (1u << (i))
#define PAD(i) REG(0x4001c004u + 4u*(i))
#define FUNC(i) REG(0x40014004u + 8u*(i))
#define INPUT REG(0xd0000004u)
#define SET REG(0xd0000014u)
#define CLR REG(0xd0000018u)
#define TOGGLE REG(0xd000001cu)
#define OUT_ENABLE REG(0xd0000024u)
/* RP2040: reading TIMELR latches the matching high word in TIMEHR. */
static inline uint64_t micros(void) {
    uint32_t lo = REG(0x4005400cu);
    uint32_t hi = REG(0x40054008u);
    return ((uint64_t)hi << 32) | lo;
}
#define UART(offset) REG(0x40034000u + (offset))
#define WEAR (PIN(2)|PIN(3)|PIN(5)) /* proximity, contact, valid/open frame */
#define BUTTON PIN(4)
#define PERMIT PIN(25)
#define BEAT PIN(22)

static inline void prepare_io(void) {
    /* Emulator precondition: resets released, 125 MHz peripheral clock,
     * hardware microsecond timer running. Not boot code for a physical board. */
    CLR = PERMIT | BEAT;
    FUNC(25) = 5; FUNC(22) = 5;
    OUT_ENABLE = PERMIT | BEAT;
    for (unsigned i=2; i<=5; i++) {
        PAD(i) = 0x56;   /* input enabled, pull-down, Schmitt */
        FUNC(i) = 5;
    }
    FUNC(0) = 2; FUNC(1) = 2; PAD(1) = 0x5a;
    UART(0x30) = 0;
    UART(0x24) = 67; UART(0x28) = 52; /* 125 MHz / 16 / (67+52/64) */
    UART(0x2c) = 0x70; /* 8N1, FIFO */
    UART(0x30) = 0x301;
}
#endif
