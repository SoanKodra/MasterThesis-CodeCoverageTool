#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "coverage.h"
#include "heatshrink_encoder.h"
#include "heatshrink_decoder.h"

#define MAXC 136
#define MAXO 104

static heatshrink_encoder enc;
static heatshrink_decoder dec;

static size_t drain_enc(uint8_t *comp, size_t comp_len)
{
    size_t n;
    HSE_poll_res pr;
    do {
        pr = heatshrink_encoder_poll(&enc, &comp[comp_len], MAXC - comp_len, &n);
        comp_len += n;
    } while (pr == HSER_POLL_MORE && comp_len < MAXC);
    return comp_len;
}

static size_t drain_dec(uint8_t *out, size_t out_len)
{
    size_t n;
    HSD_poll_res pr;
    do {
        pr = heatshrink_decoder_poll(&dec, &out[out_len], MAXO - out_len, &n);
        out_len += n;
    } while (pr == HSDR_POLL_MORE && out_len < MAXO);
    return out_len;
}

/* 1 = Rundlauf stimmt, 0 = Fehler */
static int roundtrip(const uint8_t *in, size_t in_len)
{
    uint8_t comp[MAXC];
    uint8_t out[MAXO];
    size_t n, sunk = 0, comp_len = 0, fed = 0, out_len = 0;
    unsigned guard = 0;

    heatshrink_encoder_reset(&enc);
    heatshrink_decoder_reset(&dec);

    while (sunk < in_len) {
        if (++guard > 1000) return 0;
        heatshrink_encoder_sink(&enc, (uint8_t *)&in[sunk], in_len - sunk, &n);
        sunk += n;
        comp_len = drain_enc(comp, comp_len);
    }
    while (heatshrink_encoder_finish(&enc) == HSER_FINISH_MORE) {
        if (++guard > 1000) return 0;
        comp_len = drain_enc(comp, comp_len);
    }

    while (fed < comp_len) {
        if (++guard > 1000) return 0;
        heatshrink_decoder_sink(&dec, &comp[fed], comp_len - fed, &n);
        fed += n;
        out_len = drain_dec(out, out_len);
    }
    while (heatshrink_decoder_finish(&dec) == HSDR_FINISH_MORE) {
        if (++guard > 1000) return 0;
        out_len = drain_dec(out, out_len);
    }

    return out_len == in_len && memcmp(in, out, in_len) == 0;
}

static size_t make_input(unsigned kind, uint8_t *buf)
{
    size_t i, len = 0;
    uint32_t x = 12345;
    static const char text[] = "the quick brown fox jumps over the lazy dog, "
                               "the quick brown fox jumps over the lazy cat";

    switch (kind % 5) {
    case 0:                                   /* ein einzelnes Byte */
        buf[0] = 'x';
        len = 1;
        break;
    case 1:                                   /* lange Wiederholung */
        for (i = 0; i < 80; i++) buf[i] = 'a';
        len = 80;
        break;
    case 2:                                   /* kurzes Muster */
        for (i = 0; i < 90; i++) buf[i] = (uint8_t)"abcabcabd"[i % 9];
        len = 90;
        break;
    case 3:                                   /* Pseudozufall, kaum komprimierbar */
        for (i = 0; i < 96; i++) {
            x = x * 1103515245u + 12345u;
            buf[i] = (uint8_t)(x >> 16);
        }
        len = 96;
        break;
    default:                                  /* Text mit Wiederholungen */
        len = sizeof text - 1;
        memcpy(buf, text, len);
        break;
    }
    return len;
}

int main(void)
{
    uint8_t in[96];
    unsigned kind = 0;
    size_t len;

    cov_platform_init();
    cov_init();

    for (;;) {
        len = make_input(kind++, in);
        if (!roundtrip(in, len)) {
            for (;;) { }        /* Fehler: stehen bleiben, kein Dump */
        }
        cov_poll();
    }
}
