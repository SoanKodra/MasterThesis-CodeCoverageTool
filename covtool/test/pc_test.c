#include <stdio.h>
#include "coverage.h"

static uint32_t fake_ms;
uint32_t cov_platform_millis(void) { return fake_ms; }
void cov_platform_putc(char c) { putchar(c); }

static int check(const char *n, int got, int want)
{
    printf("[%s] %s (got %d, want %d)\n", got == want ? "OK" : "FAIL", n, got, want);
    return got != want;
}

int main(void)
{
    int bad = 0;
    unsigned i;
    cov_init();
    for (i = 0; i < 5; i++) cov_mark(i);          /* 5 von 10 = 50% */
    fake_ms = 100000; bad += check("unter Schwelle: kein Ende", cov_poll(), 0);
    cov_mark(5);                                   /* 6 von 10 = 60% */
    fake_ms = 100100; bad += check("Schwelle erreicht, Fenster startet", cov_poll(), 0);
    fake_ms = 150000; cov_mark(6);
    bad += check("neuer Marker, Fenster neu", cov_poll(), 0);
    fake_ms = 150000 + 59999; bad += check("59,999 s ruhig: noch nicht", cov_poll(), 0);
    fake_ms = 150000 + 60000; printf("--- erwartet: Dump ---\n");
    bad += check("60 s ruhig: Ende", cov_poll(), 1);
    cov_mark(3); bad += check("Wiederholter Marker zaehlt nicht", (int)cov_count(), 7);
    return bad;
}
