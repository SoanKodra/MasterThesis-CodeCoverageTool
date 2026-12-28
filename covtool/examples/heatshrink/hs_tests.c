/* Treiber fuer die eigenen Tests von heatshrink (greatest).
   Der Test hat sein eigenes main, es wird mit -D main=hs_test_main
   umbenannt. Hier holen wir main fuer den Treiber zurueck. */
#undef main
#include <stdio.h>
#include <stdint.h>
#include "coverage.h"

int hs_test_main(int argc, char **argv);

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
    char *argv[2] = { "hs_test", 0 };

    cov_platform_init();
    cov_init();
#ifdef __AVR__
    stdout = &uartout;
#else
    setvbuf(stdout, NULL, _IONBF, 0);
#endif
    hs_test_main(1, argv);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
