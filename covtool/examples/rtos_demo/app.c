#include "FreeRTOS.h"
#include "task.h"
#define MS_TO_TICKS(ms) ((TickType_t)(((uint32_t)(ms) * configTICK_RATE_HZ) / 1000UL))

static int compute(int x)
{
    if (x % 2 == 0) {
        return x / 2;
    }
    return 3 * x + 1;
}

static int filter(int x)
{
    if (x > 50) {
        return 50;
    }
    return x;
}

static int late_path(int x)
{
    return x + 1000;
}

static int never_called(void)
{
    return -1;
}

static void task_fast(void *arg)
{
    int v = 1;
    (void)arg;
    for (;;) {
        v = filter(compute(v));
        vTaskDelay(MS_TO_TICKS(100));
    }
}

static void task_slow(void *arg)
{
    int v = 7;
    (void)arg;
    for (;;) {
        v = compute(v) + 1;
        vTaskDelay(MS_TO_TICKS(250));
    }
}

static void task_late(void *arg)
{
    volatile int v;
    (void)arg;
    vTaskDelay(MS_TO_TICKS(3000));
    v = late_path(5);
    (void)v;
    vTaskDelete(NULL);
}

int main(void)
{
    xTaskCreate(task_fast, "fast", 160, NULL, 2, NULL);
    xTaskCreate(task_slow, "slow", 160, NULL, 1, NULL);
    xTaskCreate(task_late, "late", 160, NULL, 1, NULL);

    vTaskStartScheduler();

    for (;;) {
        (void)never_called;
    }
}
