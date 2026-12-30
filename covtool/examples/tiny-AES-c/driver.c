/* Treiber fuer tiny-AES-c (Vorlage von "covtool init").
   Rufe hier die Funktionen des Projekts auf und pruefe die Ergebnisse.
   Je mehr Pfade der Treiber durchlaeuft, desto hoeher die Abdeckung. */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "coverage.h"
/* TODO: Header des Projekts einbinden, zum Beispiel #include "xyz.h" */

/* Funktionen aus den Headern (automatisch gelesen, unvollstaendig):
 *   void AES_init_ctx(struct AES_ctx* ctx, const uint8_t* key);
 *   void AES_init_ctx_iv(struct AES_ctx* ctx, const uint8_t* key, const uint8_t* iv);
 *   void AES_ctx_set_iv(struct AES_ctx* ctx, const uint8_t* iv);
 *   void AES_ECB_encrypt(const struct AES_ctx* ctx, uint8_t* buf);
 *   void AES_ECB_decrypt(const struct AES_ctx* ctx, uint8_t* buf);
 *   void AES_CBC_encrypt_buffer(struct AES_ctx* ctx, uint8_t* buf, size_t length);
 *   void AES_CBC_decrypt_buffer(struct AES_ctx* ctx, uint8_t* buf, size_t length);
 *   void AES_CTR_xcrypt_buffer(struct AES_ctx* ctx, uint8_t* buf, size_t length);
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
    printf("tiny-AES-c: checks=%d fails=%d\n", checks, fails);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
