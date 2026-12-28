/* Treiber fuer vier FreeRTOS Minimal-Demos (fremder Code, unveraendert) */
#include <stddef.h>
#include <stdint.h>
#include "FreeRTOS.h"
#include "task.h"
#include "coverage.h"
#include "integer.h"
#include "PollQ.h"
#include "BlockQ.h"
#include "semtest.h"

/* 32 Bit rechnen, sonst laeuft pdMS_TO_TICKS bei 16 Bit Ticks ueber */
#define MS_TO_TICKS(ms) ((TickType_t)(((uint32_t)(ms) * configTICK_RATE_HZ) / 1000UL))

static void vCheckTask(void *pvParameters)
{
    (void)pvParameters;
    for (;;) {
        vTaskDelay(MS_TO_TICKS(3000));
        if (xAreIntegerMathsTaskStillRunning() != pdPASS ||
            xArePollingQueuesStillRunning() != pdPASS ||
            xAreBlockingQueuesStillRunning() != pdPASS ||
            xAreSemaphoreTasksStillRunning() != pdPASS) {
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
    vStartBlockingQueueTasks(tskIDLE_PRIORITY + 1);
    vStartSemaphoreTasks(tskIDLE_PRIORITY + 1);
    xTaskCreate(vCheckTask, "check", configMINIMAL_STACK_SIZE, NULL,
                tskIDLE_PRIORITY + 2, NULL);

    vTaskStartScheduler();
    for (;;) { }
}
