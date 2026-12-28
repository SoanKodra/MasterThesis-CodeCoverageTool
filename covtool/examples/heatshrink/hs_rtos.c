/* Messeffekt bei RTOS: periodischer Task mit Frist, heatshrink instrumentiert */
#include <stdint.h>
#include <stddef.h>
#define main hs_selftest_main
#include "hs_main.c"
#undef main
#include "FreeRTOS.h"
#include "task.h"

#ifndef PERIOD_MS
#define PERIOD_MS 20u
#endif
#ifndef RUNS
#define RUNS 500u
#endif

#define MS_TO_TICKS(ms) ((TickType_t)(((uint32_t)(ms) * configTICK_RATE_HZ) / 1000UL))

#if defined(COV_DISABLED)
#define RT_MARKER "off"
#elif defined(COV_FAST)
#define RT_MARKER "fast"
#else
#define RT_MARKER "bit"
#endif

static void rp_str(const char *s)
{
    while (*s) cov_platform_putc(*s++);
}

static void rp_num(uint32_t v)
{
    char b[11];
    int n = 0;
    do { b[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) cov_platform_putc(b[--n]);
}

static void work_task(void *pv)
{
    uint8_t in[96];
    unsigned k = 0;
    size_t len;
    uint32_t i, misses = 0, max_exec = 0, sum_exec = 0;
    TickType_t last, t0, t1;
    (void)pv;

    last = xTaskGetTickCount();
    for (i = 0; i < RUNS; i++) {
        t0 = xTaskGetTickCount();
        len = make_input(k++, in);
        if (!roundtrip(in, len)) {
            for (;;) { }                 /* Rundlauf falsch: stehen bleiben */
        }
        t1 = xTaskGetTickCount();
        sum_exec += (uint32_t)(t1 - t0);
        if ((uint32_t)(t1 - t0) > max_exec) max_exec = (uint32_t)(t1 - t0);
        if ((uint32_t)(t1 - last) >= (uint32_t)MS_TO_TICKS(PERIOD_MS)) misses++;
        vTaskDelayUntil(&last, MS_TO_TICKS(PERIOD_MS));
    }

    for (;;) {
        rp_str("RT marker=" RT_MARKER " build=" __TIME__ " period_ms=");
        rp_num(PERIOD_MS);
        rp_str(" runs=");      rp_num(RUNS);
        rp_str(" misses=");    rp_num(misses);
        rp_str(" max_ticks="); rp_num(max_exec);
        rp_str(" sum_ticks="); rp_num(sum_exec);
        rp_str(" tick_hz=");   rp_num((uint32_t)configTICK_RATE_HZ);
        rp_str("\r\n");
        vTaskDelay(MS_TO_TICKS(1000));
    }
}

int main(void)
{
    cov_platform_init();
    cov_init();
    xTaskCreate(work_task, "work", 600, NULL, tskIDLE_PRIORITY + 1, NULL);
    vTaskStartScheduler();
    for (;;) { }
}

