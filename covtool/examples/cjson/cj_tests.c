/* Treiber fuer test.c von cJSON. Das main von test.c wird mit
   -D main=cj_test_main umbenannt, hier holen wir main zurueck. */
#undef main
#include <stdio.h>
#include <stdint.h>
#include "coverage.h"

int cj_test_main(void);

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
#else
    setvbuf(stdout, NULL, _IONBF, 0);
#endif
    cj_test_main();
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
