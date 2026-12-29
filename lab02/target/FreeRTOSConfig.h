#ifndef COFORMA_02_FREERTOS_CONFIG_H
#define COFORMA_02_FREERTOS_CONFIG_H
/* RP2040 instruction model, core 0 only, preconfigured 125 MHz system clock. */
#define configCPU_CLOCK_HZ                   125000000UL
#define configTICK_RATE_HZ                   1000U
#define configTICK_TYPE_WIDTH_IN_BITS        TICK_TYPE_WIDTH_32_BITS
#define configENABLE_MPU                     0
#define configCHECK_HANDLER_INSTALLATION     1
#define configMAX_PRIORITIES                 3
#define configMAX_TASK_NAME_LEN              12
#define configMINIMAL_STACK_SIZE             256U
#define configSUPPORT_STATIC_ALLOCATION      1
#define configSUPPORT_DYNAMIC_ALLOCATION     0
#define configKERNEL_PROVIDED_STATIC_MEMORY   1
#define configUSE_PREEMPTION                 1
#define configUSE_IDLE_HOOK                  1
#define configUSE_TICK_HOOK                  0
#define configUSE_TIMERS                     0
#define configUSE_MUTEXES                    0
#define INCLUDE_vTaskDelay                   1
void lab_fault(void) __attribute__((noreturn));
#define configASSERT(x) do { if (!(x)) lab_fault(); } while (0)
#endif
