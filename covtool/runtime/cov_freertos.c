#include "FreeRTOS.h"
#include "task.h"
#include "coverage.h"

/* FreeRTOS ruft diese Funktion auf, wenn der Idle-Task läuft, also wenn
   kein anderer Task etwas zu tun hat. Voraussetzung in FreeRTOSConfig.h:
   configUSE_IDLE_HOOK = 1. Der Hook ist kurz, nur der Dump selbst dauert. */
void vApplicationIdleHook(void)
{
    cov_poll();
}
