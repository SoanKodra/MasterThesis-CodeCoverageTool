#include <avr/io.h>
#include "coverage.h"

/* Annahme: Mega2560 mit 16 MHz Takt.
   Timer1 läuft frei mit Teiler 256, also 62500 Schritte pro Sekunde.
   Er hat 16 Bit und läuft deshalb alle 1,05 s über.
   cov_platform_millis() muss daher mindestens einmal pro Sekunde
   aufgerufen werden (cov_poll() in der Hauptschleife reicht). */

#define COV_BAUD_UBRR 103U      /* 9600 Baud bei 16 MHz: 16000000/(16*9600)-1 */

static uint16_t last_tcnt;
static uint32_t acc;            /* Rest in halben Schritten */
static uint32_t ms;

void cov_platform_init(void)
{
    /* Zeit: Timer1 frei laufend, Teiler 256, kein Interrupt */
    TCCR1A = 0;
    TCCR1B = _BV(CS12);
    TCNT1 = 0;
    last_tcnt = 0;
    acc = 0;
    ms = 0;

    /* UART0: 9600 Baud, 8N1, nur Senden und Empfangen, keine Interrupts */
    UBRR0 = COV_BAUD_UBRR;
    UCSR0B = _BV(TXEN0) | _BV(RXEN0);
    UCSR0C = _BV(UCSZ01) | _BV(UCSZ00);
}

uint32_t cov_platform_millis(void)
{
    uint16_t now = TCNT1;
    uint16_t d = (uint16_t)(now - last_tcnt);   /* Überlauf rechnet sich selbst aus */
    last_tcnt = now;

    /* 1 ms = 62,5 Schritte, also 125 halbe Schritte */
    acc += (uint32_t)d * 2U;
    ms += acc / 125U;
    acc %= 125U;
    return ms;
}

void cov_platform_putc(char c)
{
    while (!(UCSR0A & _BV(UDRE0))) {
        ;
    }
    UDR0 = (uint8_t)c;
}
