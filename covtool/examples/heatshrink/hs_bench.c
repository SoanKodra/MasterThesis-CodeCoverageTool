/* Zeitmessung: derselbe Rundlauf wie hs_main.c, aber gemessen */
#include <stdint.h>
#include <stddef.h>
#define main hs_selftest_main
#include "hs_main.c"
#undef main

#ifndef BENCH_ROUNDS
#define BENCH_ROUNDS 500u
#endif

#ifdef COV_DISABLED
#define BENCH_MARKER "0"
#else
#define BENCH_MARKER "1"
#endif

static void bp_str(const char *s)
{
    while (*s) cov_platform_putc(*s++);
}

static void bp_u32(uint32_t v)
{
    char buf[11];
    int n = 0;
    do { buf[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) cov_platform_putc(buf[--n]);
}

int main(void)
{
    uint8_t in[96];
    uint32_t r, t0, t1, w;
    unsigned k;
    size_t len;
    int ok = 1;

    cov_platform_init();
    cov_init();

    t0 = cov_platform_millis();
    for (r = 0; r < BENCH_ROUNDS; r++) {
        for (k = 0; k < 5; k++) {
            len = make_input(k, in);
            if (!roundtrip(in, len)) ok = 0;
        }
    }
    t1 = cov_platform_millis();

    for (;;) {
        bp_str("BENCH marker=" BENCH_MARKER " build=" __TIME__ " rounds=");
        bp_u32(BENCH_ROUNDS);
        bp_str(" ms=");
        bp_u32(t1 - t0);
        bp_str(" ok=");
        bp_u32((uint32_t)ok);
        bp_str("\r\n");
        w = cov_platform_millis();
        while ((uint32_t)(cov_platform_millis() - w) < 1000u) { }
    }
}
