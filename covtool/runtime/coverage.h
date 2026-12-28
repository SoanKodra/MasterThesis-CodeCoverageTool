#ifndef COVERAGE_H
#define COVERAGE_H

#include <stdint.h>
#include "cov_config.h"   /* vom Parser erzeugt: COV_NUM_PROBES */

/* Ab wie viel Prozent gecoverter Marker das Ruhe-Fenster startet */
#ifndef COV_THRESHOLD_PERCENT
#define COV_THRESHOLD_PERCENT 60
#endif

/* Ruhe-Fenster in ms. Kommt in dieser Zeit kein neuer Marker, wird beendet.
   Jeder neue Marker startet das Fenster von vorne. */
#ifndef COV_QUIET_MS
#define COV_QUIET_MS 60000UL
#endif

/* Notausstieg: nach so vielen ms wird auf jeden Fall beendet. 0 = aus. */
#ifndef COV_MAX_MS
#define COV_MAX_MS 0UL
#endif

#if defined(COV_DISABLED)
/* Messmodus: dieselben Quellen, aber ohne Marker (fuer den Vergleich
   des Zeit- und Speicheraufwands). Alle Aufrufe werden zu nichts. */
#define cov_init()          ((void)0)
#define cov_mark(id)        ((void)(id))
#define cov_poll()          (0)
#define cov_dump()          ((void)0)
#define cov_is_covered(id)  (0)
#define cov_count()         (0u)

#elif defined(COV_FAST)
/* Schneller Marker: 1 Byte pro Marker, ein einziger Schreibzugriff.
   Kein Funktionsaufruf, keine Interrupt-Sperre. Kostet mehr RAM
   (1 Byte statt 1 Bit pro Marker). cov_poll() zaehlt spaeter nach. */
#ifndef COV_SCAN_MS
#define COV_SCAN_MS 10UL
#endif
extern volatile uint8_t cov_flags[];
#define cov_mark(id)        ((void)(cov_flags[(id)] = 1u))
void cov_init(void);
int  cov_poll(void);
void cov_dump(void);
int  cov_is_covered(unsigned int id);
unsigned int cov_count(void);

#else
void cov_init(void);               /* einmal am Programmstart */
void cov_mark(unsigned int id);    /* vom Parser eingefügt */
int  cov_poll(void);               /* regelmäßig aufrufen, 1 = beendet */
void cov_dump(void);               /* sofort senden */
int  cov_is_covered(unsigned int id);
unsigned int cov_count(void);
#endif

/* Muss jede Plattform liefern */
void     cov_platform_init(void);     /* Zeit und UART starten */
uint32_t cov_platform_millis(void);
void     cov_platform_putc(char c);

#endif
