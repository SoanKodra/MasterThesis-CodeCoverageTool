/* Treiber fuer lwrb (Vorlage von "covtool init").
   Rufe hier die Funktionen des Projekts auf und pruefe die Ergebnisse.
   Je mehr Pfade der Treiber durchlaeuft, desto hoeher die Abdeckung. */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "coverage.h"
/* TODO: Header des Projekts einbinden, zum Beispiel #include "xyz.h" */

/* Funktionen aus den Headern (automatisch gelesen, unvollstaendig):
 *   uint8_t lwrb_init(lwrb_t* buff, void* buffdata, lwrb_sz_t size);
 *   void lwrb_free(lwrb_t* buff);
 *   void lwrb_reset(lwrb_t* buff);
 *   void lwrb_set_evt_fn(lwrb_t* buff, lwrb_evt_fn fn);
 *   void lwrb_set_arg(lwrb_t* buff, void* arg);
 *   uint8_t lwrb_is_ready(lwrb_t* buff);
 *   void* lwrb_get_arg(lwrb_t* buff);
 *   lwrb_sz_t lwrb_get_free(const lwrb_t* buff);
 *   lwrb_sz_t lwrb_get_full(const lwrb_t* buff);
 *   lwrb_sz_t lwrb_write(lwrb_t* buff, const void* data, lwrb_sz_t btw);
 *   uint8_t lwrb_write_ex(lwrb_t* buff, const void* data, lwrb_sz_t btw, lwrb_sz_t* bwritten, uint16_t flags);
 *   void* lwrb_get_linear_block_write_address(const lwrb_t* buff);
 *   lwrb_sz_t lwrb_get_linear_block_write_length(const lwrb_t* buff);
 *   lwrb_sz_t lwrb_advance(lwrb_t* buff, lwrb_sz_t len);
 *   uint8_t lwrb_write_byte(lwrb_t* buff, uint8_t val);
 *   lwrb_sz_t lwrb_read(lwrb_t* buff, void* data, lwrb_sz_t btr);
 *   uint8_t lwrb_read_ex(lwrb_t* buff, void* data, lwrb_sz_t btr, lwrb_sz_t* bread, uint16_t flags);
 *   lwrb_sz_t lwrb_peek(const lwrb_t* buff, lwrb_sz_t skip_count, void* data, lwrb_sz_t btp);
 *   uint8_t lwrb_find(const lwrb_t* buff, const void* bts, lwrb_sz_t len, lwrb_sz_t start_offset, lwrb_sz_t* found_idx);
 *   void* lwrb_get_linear_block_read_address(const lwrb_t* buff);
 *   lwrb_sz_t lwrb_get_linear_block_read_length(const lwrb_t* buff);
 *   lwrb_sz_t lwrb_skip(lwrb_t* buff, lwrb_sz_t len);
 *   uint8_t lwrb_read_byte(lwrb_t* buff, uint8_t* val);
 *   lwrb_sz_t lwrb_overwrite(lwrb_t* buff, const void* data, lwrb_sz_t btw);
 *   lwrb_sz_t lwrb_move(lwrb_t* dest, lwrb_t* src);
 */

static int checks = 0;
static int fails = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d\n", __LINE__); } } while (0)

static void run_tests(void)
{
    /* TODO: zum Beispiel CHECK(meine_funktion(1, 2) == 3); */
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
#else
    setvbuf(stdout, NULL, _IONBF, 0);
#endif
    run_tests();
    printf("lwrb: checks=%d fails=%d\n", checks, fails);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
