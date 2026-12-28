#include <avr/io.h>
#include "coverage.h"

#ifdef COV_FREERTOS
#include "FreeRTOS.h"
#include "task.h"
#endif

/* Annahme: Mega2560 mit 16 MHz Takt. */

#define COV_BAUD_UBRR 103U      /* 9600 Baud bei 16 MHz: 16000000/(16*9600)-1 */

#ifdef COV_FREERTOS

/* Zeit aus dem Tick-Zähler von FreeRTOS. Timer1 bleibt unberührt, weil der
   FreeRTOS-Port einen eigenen Timer für den Tick nutzt (je nach Board).
   Der Zähler kann klein sein (16 Bit), deshalb wird er hier über die
   Differenz zur letzten Abfrage aufsummiert. Abgefragt wird aus dem
   Idle-Hook, das passiert laufend, solange Tasks Pausen machen. */
static TickType_t last_tick;
static uint32_t ms;

uint32_t cov_platform_millis(void)
{
    TickType_t now = xTaskGetTickCount();
    TickType_t d = (TickType_t)(now - last_tick);
    last_tick = now;
    ms += (uint32_t)d * (uint32_t)portTICK_PERIOD_MS;
    return ms;
}

#else

/* Ohne RTOS: Timer1 läuft frei mit Teiler 256, also 62500 Schritte pro
   Sekunde, 16 Bit, Überlauf alle 1,05 s. cov_platform_millis() muss daher
   mindestens einmal pro Sekunde aufgerufen werden. */
static uint16_t last_tcnt;
static uint32_t acc;            /* Rest in halben Schritten */
static uint32_t ms;

uint32_t cov_platform_millis(void)
{
    uint16_t now = TCNT1;
    uint16_t d = (uint16_t)(now - last_tcnt);
    last_tcnt = now;

    /* 1 ms = 62,5 Schritte, also 125 halbe Schritte */
    acc += (uint32_t)d * 2U;
    ms += acc / 125U;
    acc %= 125U;
    return ms;
}

#endif

void cov_platform_init(void)
{
#ifdef COV_FREERTOS
    last_tick = 0;
    ms = 0;
#else
    TCCR1A = 0;
    TCCR1B = _BV(CS12);
    TCNT1 = 0;
    last_tcnt = 0;
    acc = 0;
    ms = 0;
#endif

    /* UART0: 9600 Baud, 8N1, ohne Interrupts */
    UCSR0A = 0;                 /* U2X0 vom Bootloader löschen */
    UBRR0 = COV_BAUD_UBRR;
    UCSR0B = _BV(TXEN0) | _BV(RXEN0);
    UCSR0C = _BV(UCSZ01) | _BV(UCSZ00);
}

void cov_platform_putc(char c)
{
    while (!(UCSR0A & _BV(UDRE0))) {
        ;
    }
    UDR0 = (uint8_t)c;
}
