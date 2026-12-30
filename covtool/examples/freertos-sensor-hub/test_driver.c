/* Rahmen fuer die eigenen Tests von freertos-sensor-hub (von "covtool init" erzeugt).
   Das main der Tests wird mit -D main=freertos_sensor_hub_test_main umbenannt,
   hier holen wir main fuer den Rahmen zurueck. */
#undef main
#include <stdio.h>
#include <stdint.h>
#include "coverage.h"

int freertos_sensor_hub_test_main(void);

/* Tests, die sich mit exit() beenden (zum Beispiel nach einem fehlgeschlagenen
   CHECK), sollen trotzdem einen Bericht liefern. Diese exit() ersetzt die der
   Bibliothek: Sie meldet den Code und wartet auf das Ende der Messung. */
#include <stdlib.h>
void exit(int code)
{
    printf("# exit(%d)\r\n", code);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}

#ifdef __AVR__
static int uart_put(char c, FILE *f)
{
    (void)f;
    cov_platform_putc(c);
    return 0;
}
static FILE uartout = FDEV_SETUP_STREAM(uart_put, NULL, _FDEV_SETUP_WRITE);
#else
int _write(int fd, char *buf, int len)
{
    int i;
    (void)fd;
    for (i = 0; i < len; i++) {
        cov_platform_putc(buf[i]);
    }
    return len;
}
#endif

int main(void)
{
    cov_platform_init();
    cov_init();
#ifdef __AVR__
    stdout = &uartout;
    stderr = &uartout;
#else
    setvbuf(stdout, NULL, _IONBF, 0);
#endif
    freertos_sensor_hub_test_main();
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
