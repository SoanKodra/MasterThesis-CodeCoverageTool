#include "coverage.h"
#ifndef COV_DISABLED

/* Interrupt-sicherer Zugriff auf die Bitmap */
#if defined(__AVR__)
#include <util/atomic.h>
#define COV_ATOMIC_BEGIN { ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
#define COV_ATOMIC_END   } }
#elif defined(__arm__)
#define COV_ATOMIC_BEGIN { uint32_t cov_pm_; \
    __asm volatile("mrs %0, primask\n cpsid i" : "=r"(cov_pm_) :: "memory");
#define COV_ATOMIC_END \
    __asm volatile("msr primask, %0" :: "r"(cov_pm_) : "memory"); }
#else
#define COV_ATOMIC_BEGIN {
#define COV_ATOMIC_END   }
#endif

static uint8_t bitmap[(COV_NUM_PROBES + 7) / 8 + 1];
static volatile unsigned int covered;    /* Anzahl gesetzter Bits */
static volatile uint8_t new_since_poll;  /* seit letztem Poll neuer Marker? */

static uint32_t start_ms;
static uint32_t last_new_ms;
static uint8_t  threshold_reached;
static uint8_t  finished;

void cov_init(void)
{
    unsigned int i;
    for (i = 0; i < sizeof(bitmap); i++) bitmap[i] = 0;
    covered = 0;
    new_since_poll = 0;
    threshold_reached = 0;
    finished = 0;
    start_ms = cov_platform_millis();
    last_new_ms = start_ms;
}

void cov_mark(unsigned int id)
{
    uint8_t mask = (uint8_t)(1u << (id % 8));
    if (id >= COV_NUM_PROBES) return;
    COV_ATOMIC_BEGIN
        if (!(bitmap[id / 8] & mask)) {   /* nur wenn neu */
            bitmap[id / 8] |= mask;
            covered++;
            new_since_poll = 1;
        }
    COV_ATOMIC_END
}

int cov_is_covered(unsigned int id)
{
    if (id >= COV_NUM_PROBES) return 0;
    return (bitmap[id / 8] >> (id % 8)) & 1u;
}

unsigned int cov_count(void)
{
    unsigned int c;
    COV_ATOMIC_BEGIN
        c = covered;
    COV_ATOMIC_END
    return c;
}

static void put_str(const char *s)
{
    while (*s) cov_platform_putc(*s++);
}

static void put_uint(unsigned int v)
{
    char buf[6];
    int n = 0;
    do { buf[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) cov_platform_putc(buf[--n]);
}
static void put_u32(uint32_t v)
{
    char buf[11];
    int n = 0;
    do { buf[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) cov_platform_putc(buf[--n]);
}

void cov_dump(void)
{
    unsigned int id;
    put_str("=== coverage dump start ===\r\n");
    put_str("# time_ms=");
    put_u32(cov_platform_millis() - start_ms);
    put_str("\r\n");
    for (id = 0; id < COV_NUM_PROBES; id++) {
        if (cov_is_covered(id)) {
            put_uint(id);
            put_str("\r\n");
        }
    }
    put_str("=== coverage dump end ===\r\n");
}

int cov_poll(void)
{
    uint32_t now;
    uint8_t is_new;

    if (finished) return 1;
    now = cov_platform_millis();

    COV_ATOMIC_BEGIN
        is_new = new_since_poll;
        new_since_poll = 0;
    COV_ATOMIC_END
    if (is_new) last_new_ms = now;

    if (!threshold_reached &&
        (uint32_t)cov_count() * 100UL >=
            (uint32_t)COV_NUM_PROBES * COV_THRESHOLD_PERCENT) {
        threshold_reached = 1;
        last_new_ms = now;          /* Fenster startet jetzt */
    }

    if (threshold_reached && (uint32_t)(now - last_new_ms) >= COV_QUIET_MS)
        finished = 1;
#if COV_MAX_MS > 0
    if ((uint32_t)(now - start_ms) >= COV_MAX_MS)
        finished = 1;
#endif
    if (finished)
        cov_dump();
    return finished;
}
#endif
