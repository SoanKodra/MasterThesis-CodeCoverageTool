#include "coverage.h"
#ifndef COV_DISABLED

#ifdef COV_FAST
/* Schneller Marker: ein Byte pro Marker, geschrieben vom Makro in coverage.h */
volatile uint8_t cov_flags[COV_NUM_PROBES + 1];
static unsigned int covered;       /* Stand beim letzten Durchzaehlen */
static uint32_t last_scan_ms;
#else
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
#endif

static uint32_t start_ms;
static uint32_t last_new_ms;
static uint8_t  threshold_reached;
static uint8_t  finished;

void cov_init(void)
{
    unsigned int i;
#ifdef COV_FAST
    for (i = 0; i < COV_NUM_PROBES + 1; i++) cov_flags[i] = 0;
#else
    for (i = 0; i < sizeof(bitmap); i++) bitmap[i] = 0;
    new_since_poll = 0;
#endif
    covered = 0;
    threshold_reached = 0;
    finished = 0;
    start_ms = cov_platform_millis();
    last_new_ms = start_ms;
#ifdef COV_FAST
    last_scan_ms = start_ms;
#endif
}

#ifndef COV_FAST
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
#endif

int cov_is_covered(unsigned int id)
{
    if (id >= COV_NUM_PROBES) return 0;
#ifdef COV_FAST
    return cov_flags[id] != 0;
#else
    return (bitmap[id / 8] >> (id % 8)) & 1u;
#endif
}

unsigned int cov_count(void)
{
#ifdef COV_FAST
    unsigned int i, c = 0;
    for (i = 0; i < COV_NUM_PROBES; i++) {
        if (cov_flags[i]) c++;
    }
    return c;
#else
    unsigned int c;
    COV_ATOMIC_BEGIN
        c = covered;
    COV_ATOMIC_END
    return c;
#endif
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

/* Fortschrittszeile alle COV_PROGRESS_MS ms, 0 = aus */
#ifndef COV_PROGRESS_MS
#define COV_PROGRESS_MS 15000UL
#endif

int cov_poll(void)
{
    uint32_t now;
    uint8_t is_new = 0;
    unsigned int cnt;

    if (finished) return 1;
    now = cov_platform_millis();

#ifdef COV_FAST
    if ((uint32_t)(now - last_scan_ms) >= COV_SCAN_MS) {
        unsigned int c = cov_count();
        last_scan_ms = now;
        if (c != covered) is_new = 1;
        covered = c;
    }
    cnt = covered;
#else
    COV_ATOMIC_BEGIN
        is_new = new_since_poll;
        new_since_poll = 0;
    COV_ATOMIC_END
    cnt = cov_count();
#endif
    if (is_new) last_new_ms = now;

    if (!threshold_reached &&
        (uint32_t)cnt * 100UL >=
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
    if (finished) {
        cov_dump();
    }
#if COV_PROGRESS_MS > 0
    else {
        static uint32_t progress_n;
        uint32_t el = now - start_ms;
        if (el >= (progress_n + 1UL) * COV_PROGRESS_MS) {
            progress_n = el / COV_PROGRESS_MS;
            put_str("# progress=");
            put_uint(cnt);
            put_str("/");
            put_uint((unsigned int)COV_NUM_PROBES);
            put_str(" t=");
            put_u32(el);
            put_str("\r\n");
        }
    }
#endif
    return finished;
}
#endif
