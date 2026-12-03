#include "coverage.h"

/* Funktionen aus examples/demo/demo.c (instrumentiert) */
int clamp(int x, int lo, int hi);
int sum(int n);

int main(void)
{
    volatile int r;
    int late_done = 0;

    cov_platform_init();
    cov_init();

    r = clamp(5, 0, 10);     /* deckt "x innerhalb" ab */
    r = clamp(-1, 0, 10);    /* deckt "x < lo" ab */
    r = sum(5);              /* deckt for-Schleife ab, while nicht */

    while (1) {
        /* nach 3 s noch ein neuer Pfad: Fenster startet neu */
        if (!late_done && cov_platform_millis() >= 3000) {
            r = clamp(20, 0, 10);
            late_done = 1;
        }
        if (cov_poll()) {
            break;           /* Dump wurde gesendet */
        }
    }
    (void)r;
    while (1) { }            /* fertig, stehen bleiben */
}
