#include <stdint.h>
#include <string.h>

extern uint32_t __stack, __zero, __end;
extern void SVC_Handler(void), PendSV_Handler(void), SysTick_Handler(void);
extern void lab_start(uint32_t boot);
void Reset_Handler(void);

void lab_fault(void) {
    *(volatile uint32_t *)0xd0000018u = 1u << 25; /* gate off before trap */
    __asm volatile ("cpsid i\n bkpt #42" ::: "memory");
    for (;;) __asm volatile ("wfi");
}

__attribute__((section(".vectors"),used,aligned(256)))
const uintptr_t vectors[48] = {
    [0] = (uintptr_t)&__stack, [1] = (uintptr_t)Reset_Handler,
    [2] = (uintptr_t)lab_fault, [3] = (uintptr_t)lab_fault,
    [11] = (uintptr_t)SVC_Handler, [14] = (uintptr_t)PendSV_Handler,
    [15] = (uintptr_t)SysTick_Handler,
    [16 ... 47] = (uintptr_t)lab_fault
};

void Reset_Handler(void) {
    __asm volatile ("cpsid i" ::: "memory");
    *(volatile uint32_t *)0xe000ed08u = (uint32_t)vectors;
    for (volatile uint32_t *p = &__zero; (uintptr_t)p < (uintptr_t)&__end; ++p) *p = 0;
    lab_start(*(volatile uint32_t *)0x20040000u);
    lab_fault();
}

void vApplicationIdleHook(void) { __asm volatile ("wfi" ::: "memory"); }

void *memset(void *s, int c, size_t n) {
    volatile unsigned char *p = s;
    while (n--) *p++ = (unsigned char)c;
    return s;
}
void *memcpy(void *d, const void *s, size_t n) {
    volatile unsigned char *p = d;
    const unsigned char *q = s;
    while (n--) *p++ = *q++;
    return d;
}
void __aeabi_memclr(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memclr4(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memcpy(void *d, const void *s, size_t n) { memcpy(d, s, n); }
void __aeabi_memcpy4(void *d, const void *s, size_t n) { memcpy(d, s, n); }
