/* Treiber fuer vier FreeRTOS Minimal-Demos (fremder Code, unveraendert) */
#include <stddef.h>
#include <stdint.h>
#include "FreeRTOS.h"
#include "task.h"
#include "coverage.h"
#include "integer.h"
#include "PollQ.h"
#ifndef FM_NO_BLOCKQ
#include "BlockQ.h"
#endif
#include "semtest.h"

/* 32 Bit rechnen, sonst laeuft pdMS_TO_TICKS bei 16 Bit Ticks ueber */
#define MS_TO_TICKS(ms) ((TickType_t)(((uint32_t)(ms) * configTICK_RATE_HZ) / 1000UL))

#ifdef COV_DIAG
/* Diagnose ueber UART, nur mit -D COV_DIAG */
static void dp_str(const char *s)
{
    while (*s) cov_platform_putc(*s++);
}

static void dp_num(long v)
{
    char b[12];
    int n = 0;
    if (v < 0) { cov_platform_putc('-'); v = -v; }
    do { b[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) cov_platform_putc(b[--n]);
}
#endif

#ifdef COV_DIAG_BQ
/* nur mit der Wegwerf-Kopie fm_diag, dort sind diese Funktionen angehaengt */
extern short bq_diag_cons(int i);
extern short bq_diag_prod(int i);
#endif

static void vCheckTask(void *pvParameters)
{
    BaseType_t a, b, c, d;
    (void)pvParameters;
    for (;;) {
#ifdef COV_DIAG_BQ
        {
            int k, i;
            for (k = 0; k < 3; k++) {
                vTaskDelay(MS_TO_TICKS(1000));
                dp_str("BQ c=");
                for (i = 0; i < 3; i++) { dp_num((long)bq_diag_cons(i)); dp_str(" "); }
                dp_str("p=");
                for (i = 0; i < 3; i++) { dp_num((long)bq_diag_prod(i)); dp_str(" "); }
                dp_str("\r\n");
            }
        }
#else
        vTaskDelay(MS_TO_TICKS(3000));
#endif
        a = xAreIntegerMathsTaskStillRunning();
        b = xArePollingQueuesStillRunning();
#ifndef FM_NO_BLOCKQ
        c = xAreBlockingQueuesStillRunning();
#else
        c = pdPASS;
#endif
        d = xAreSemaphoreTasksStillRunning();
#ifdef COV_DIAG
        dp_str("CHECK int=");  dp_num((long)a);
        dp_str(" poll=");      dp_num((long)b);
        dp_str(" blk=");       dp_num((long)c);
        dp_str(" sem=");       dp_num((long)d);
        dp_str("\r\n");
#endif
        if (a != pdPASS || b != pdPASS || c != pdPASS || d != pdPASS) {
            taskDISABLE_INTERRUPTS();
            for (;;) { }            /* Fehler: stehen bleiben, kein Dump */
        }
    }
}

int main(void)
{
    cov_platform_init();
    cov_init();

    vStartIntegerMathTasks(tskIDLE_PRIORITY);
    vStartPolledQueueTasks(tskIDLE_PRIORITY + 1);
#ifndef FM_NO_BLOCKQ
    vStartBlockingQueueTasks(tskIDLE_PRIORITY + 1);
#endif
    vStartSemaphoreTasks(tskIDLE_PRIORITY + 1);
    xTaskCreate(vCheckTask, "check", configMINIMAL_STACK_SIZE, NULL,
                tskIDLE_PRIORITY + 2, NULL);

#ifdef COV_DIAG
    dp_str("BUILD " __TIME__ " ");
#ifdef COV_DISABLED
    dp_str("markers=off ");
#else
    dp_str("markers=on ");
#endif
    dp_str("TASKS=");  dp_num((long)uxTaskGetNumberOfTasks());
    dp_str(" HEAPFREE="); dp_num((long)xPortGetFreeHeapSize());
    dp_str("\r\n");
#endif

    vTaskStartScheduler();
    for (;;) { }
}
