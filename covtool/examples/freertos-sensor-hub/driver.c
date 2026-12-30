/* Treiber fuer freertos-sensor-hub (Vorlage von "covtool init").
   Rufe hier die Funktionen des Projekts auf und pruefe die Ergebnisse.
   Je mehr Pfade der Treiber durchlaeuft, desto hoeher die Abdeckung. */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "coverage.h"
/* TODO: Header des Projekts einbinden, zum Beispiel #include "xyz.h" */

/* Funktionen aus den Headern (automatisch gelesen, unvollstaendig):
 *   bool hub_bmp280_init(HubBmp280 *sensor, HubI2cBus *bus, uint8_t address);
 *   bool hub_bmp280_read(HubBmp280 *sensor, HubBmp280Reading *reading);
 *   void hub_health_init(HubHealthMonitor *monitor);
 *   bool hub_mpu6050_init(HubMpu6050 *sensor, HubI2cBus *bus, uint8_t address);
 *   bool hub_mpu6050_read(HubMpu6050 *sensor, HubMpu6050Reading *reading);
 *   void hub_process_sample(const HubRawSample *raw, HubProcessedSample *processed);
 *   void Error_Handler(void);
 *   void hub_trace_switch_out(void *task);
 *   void HubRtos_Init(void);
 *   void HubRtos_TimerPeriodElapsedFromISR(TIM_HandleTypeDef *timer);
 *   void hub_stm32_bus_init(HubI2cBus *bus, HubStm32Port *port);
 *   void hub_stm32_watchdog_feed(HubStm32Port *port);
 *   void hub_stm32_dwt_init(void);
 *   uint32_t hub_stm32_dwt_cycles(void);
 *   uint32_t hub_stm32_cycles_to_us(uint32_t cycles);
 *   void Error_Handler(void);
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
    stderr = &uartout;
#else
    setvbuf(stdout, NULL, _IONBF, 0);
#endif
    run_tests();
    printf("freertos-sensor-hub: checks=%d fails=%d\n", checks, fails);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
