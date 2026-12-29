#ifndef GLASS_LAB_FREERTOS_CONFIG_H
#define GLASS_LAB_FREERTOS_CONFIG_H

/* Settings for the upstream Posix port only. Not an MCU board config. */
#include <stdlib.h>
#if defined(__TINYC__) && defined(__aarch64__)
/* The POSIX port needs only a compiler barrier. TinyCC/AArch64 lacks inline asm. */
#include <stdatomic.h>
#include "portmacro.h"
#undef portMEMORY_BARRIER
#define portMEMORY_BARRIER() atomic_signal_fence(memory_order_seq_cst)
#endif
#define configUSE_PREEMPTION              1
#define configUSE_IDLE_HOOK               0
#define configUSE_TICK_HOOK               0
#define configTICK_RATE_HZ                100
#define configMAX_PRIORITIES              4
#define configMINIMAL_STACK_SIZE          1024
#define configTOTAL_HEAP_SIZE             (128 * 1024)
#define configUSE_16_BIT_TICKS            0
#define configUSE_TIMERS                  0
#define configUSE_MUTEXES                 0
#define configSUPPORT_DYNAMIC_ALLOCATION  1
#define INCLUDE_xTaskGetCurrentTaskHandle 1
#define INCLUDE_vTaskDelay                1
#define configASSERT(test)                do { if (!(test)) abort(); } while (0)
#endif
