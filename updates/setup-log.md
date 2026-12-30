
# Setup-Log: Code Coverage für Embedded Software

Log für die Masterarbeit. Technische Entscheidungen, Probleme, Lösungen.

---

## Grundlagen

**Hardware:**
- STM32 NUCLEO-F411RE (ARM Cortex-M4, 512KB Flash, 128KB RAM, Onboard-ST-LINK)
- AVR AZDelivery Mega2560 (ATmega2560, 256KB Flash, 8KB RAM, CH340 USB-Chip)

**Warum zwei Plattformen:** Zwei verschiedene Architekturen (32-bit ARM vs. 8-bit AVR), beide können bare-metal und mit RTOS laufen, keine Spezialhardware nötig. Mega2560 statt Uno gewählt wegen mehr RAM (8KB statt 2KB). Für RTOS-Betrieb wichtig.

**Entwicklungsumgebung:** Dual-Boot Ubuntu/Windows, kein WSL2. Direkter USB-Zugriff auf ST-LINK und CH340 ohne Passthrough-Probleme.

**Toolchains:**

| Tool | Version |
|---|---|
| arm-none-eabi-gcc | 14.2.1 |
| avr-gcc | 14.3.0 |
| gdb-multiarch | 17.1 |
| openocd | 0.12.0 |
| avrdude | 7.1 |
| python3 | 3.14.4 |
| git | 2.53.0 |

**Kernkonzept:** Statische Library mit Bit-pro-Probe-Bitmap (coverage.c/coverage.h), portabler Kern ist für beide Plattformen identisch. Nur UART-Transport und Terminierung sind plattformspezifisch (Proposal Abschnitt 10.3).

---

## M1: Toolchains und Minimal-Build

**AVR:** Cross-Compile verifiziert, echtes Flashen auf Mega2560 erfolgreich. Bootloader-Eigenheit: Mega2560 unterstützt keinen Chip-Erase, `avrdude -D` nötig sonst Fehler.

**STM32:** Kein CubeIDE, komplettes Setup manuell gebaut (CMSIS-Header von STMicroelectronics/cmsis-device-f4 und ARM-software/CMSIS_5, eigenes Linker-Script für Flash/RAM-Layout).

Zwei Linker-Probleme beim ersten Build:
- `__libc_init_array` fehlte mit `-nostdlib`. Gefixt mit `-nostartfiles --specs=nosys.specs`
- `_init` fehlte (newlib erwartet OS). Gefixt mit leerem `_init()`-Stub

Ergebnis: LED-Blink-Test kompiliert, geflasht, verifiziert (788 Bytes Flash).

Später musste die Startup-Datei in zwei Varianten aufgeteilt werden: `startup_stm32f411xe.s` (normale Builds) und `startup_stm32f411xe_rtos.s` (für FreeRTOS, siehe M5). Unterschiedliche Interrupt-Handler-Namen nötig.

---

## M2: Static Library und UART-Transport

**Kern (coverage.c/coverage.h):** Bitmap-basierte Erfassung, `cov_mark(id)` setzt ein Bit, `cov_dump()` gibt IDs aus (PC-Test). Später erweitert um `cov_is_covered(id)`, reiner Lesezugriff, damit Plattform-Code eigene Dump-Formate bauen kann ohne die Bitmap-Kapselung zu brechen.

**AVR UART (uart.c):** Direkte Registerprogrammierung (UBRR, UCSR0B/C, UDR0), kein Arduino-Framework. 9600 Baud. Verifiziert per `screen`.

**STM32 UART (USART2):** PA2/PA3, werkseitig mit ST-LINK verbunden, kein externer Chip nötig. 115200 Baud. Dreischritt: Takt einschalten (GPIOA und USART2 getrennt), Pins auf Alternate Function AF7, USART konfigurieren.

**STM32-Linker-Problem:** `sprintf` (für Coverage-Dump) braucht Heap, Linker-Script hatte keinen definiert. Fehler war `undefined reference to 'end'`. Gefixt mit `end`/`_end`-Symbol am Ende von `.bss`.

---

## M3: Manueller Prototyp End-to-End

Testanwendung mit 3 bis 4 Funktionen, eine bewusst nie aufgerufen (Coverage-Lücke). `coverage_dump_uart.c` (AVR und STM32 getrennt) sendet Bitmap über UART statt printf (zu schwer für Embedded).

Ergebnis auf beiden Boards: covered IDs korrekt, Lücke korrekt erkannt. Erster echter End-to-End-Beweis auf Hardware, nicht nur PC-Simulation.

STM32-Debugging: Bitmap-Inhalt per GDB direkt im RAM verifiziert (Breakpoint auf `cov_dump_uart`).

---

## M4: Terminierung und Interrupt-Sicherheit

**Interrupt-sicheres cov_mark():** AVR nutzt `ATOMIC_BLOCK` (util/atomic.h), STM32 nutzt PRIMASK-Register direkt per Inline-Assembler (kein CMSIS-Header nötig, hält Kern portabel). Beides bedingt kompiliert (`__AVR__` und `__arm__`), Kern bleibt für beide Plattformen eine Datei.

**Host-Kommando-Terminierung (beide Plattformen):** UART-Empfangs-Interrupt aktiviert, ISR prüft auf Byte `'D'`, setzt nur ein Flag, Dump läuft in der Hauptschleife.

STM32 hatte drei Bugs beim ersten Versuch, gefunden per GDB/OpenOCD-Debugging (Registerwerte direkt inspiziert):
1. Fehlende Klammer nach `uart_puts()` liess die nächste Funktion als ungültige verschachtelte Funktion kompilieren
2. Zwei OpenOCD-Instanzen blockierten sich gegenseitig
3. `USART_CR1_RE` (Receiver Enable) fehlte. Empfänger war nie aktiviert, obwohl NVIC und RXNEIE korrekt gesetzt waren

**Host-Anwendung (Python, `host/uart_host_report.py`):** verbindet sich per UART, sendet `'D'`, liest Dump, bildet IDs über `probe_map_auto.csv` auf Datei/Zeile/Funktion ab. Erst nur für AVR getestet, später um `--port`/`--baud`-Parameter erweitert und auch gegen STM32 verifiziert (gleiches Skript, beide Plattformen).

**Drei weitere Terminierungsstrategien (AVR, laut Proposal als Vergleich zu Host-Kommando gefordert):**
- **Timer:** Timer1 im CTC-Modus, löst automatisch alle 3 Sekunden aus, kein Host-Eingriff
- **Sättigung:** periodischer Check ob sich die Bitmap verändert hat, nach 3 Sekunden ohne Änderung einmaliger Dump. Brauchte ein extra Flag, sonst löste es wiederholt aus
- **Idle-Erkennung:** nutzt FreeRTOS `vApplicationIdleHook()`, Dump wenn der Scheduler in den Idle-Task wechselt. Deklaration muss in FreeRTOSConfig.h stehen, nicht in der eigenen Datei, weil tasks.c nur die Config einbindet

Alle vier Strategien aus dem Proposal sind jetzt gebaut und einzeln verifiziert. Noch offen: direkter quantitativer Vergleich (Flash/RAM/Timing) zwischen den vier Strategien.

---

## M5: RTOS-Variante

**AVR:** FreeRTOS von feilipu/avrfreertos (Community-Fork mit Mega2560-Support). Zwei Probleme: Board-Config wollte Timer2 mit externem Quarz nutzen, Board hat aber keinen. Umgestellt auf Timer1. Ausserdem fehlte `timers.h` trotz deaktivierter Timer-Funktion. Zwei Tasks gebaut (Anwendung und Dump-Handler), funktioniert wie erwartet.

**STM32:** Offizieller FreeRTOS-Kernel (ARM_CM4F-Port), lief technisch reibungsloser als AVR. Brauchte FPU-Flags (`-mfpu=fpv4-sp-d16 -mfloat-abi=hard`), da F411 eine Hardware-FPU hat. Ein zentraler Bug: Scheduler hängte sich beim Start auf. Grund gefunden per GDB Single-Stepping: neuere FreeRTOS-Versionen nutzen "Direct Routing" und erwarten die Funktionsnamen `vPortSVCHandler`, `xPortPendSVHandler`, `xPortSysTickHandler` direkt in der Vector-Table, nicht die generischen CMSIS-Namen. Gefixt durch Anpassung der Vector-Table in der Startup-Datei.

**Vergleich Bare-Metal vs. RTOS (Flash/RAM):**

| | AVR Bare-Metal | AVR RTOS | STM32 Bare-Metal | STM32 RTOS |
|---|---|---|---|---|
| Flash | 498 B | 5448 B | 680 B | 42104 B |
| RAM | 8 B | 4704 B (57% von 8KB) | 8 B | 4668 B (3,6% von 128KB) |

RTOS-Overhead ist bei AVR ein echtes Problem (RAM knapp), bei STM32 unproblematisch (viel mehr RAM verfügbar).

Interrupt-Sicherheit gilt auch für RTOS: da der Scheduler selbst nur über Timer-Interrupts arbeitet, schützt das bestehende ATOMIC_BLOCK/PRIMASK auch vor Task-Wechseln, keine Änderung nötig.

---

## M6: Portierung

Reihenfolge im Proposal war STM32 zu AVR, tatsächlich lief es umgekehrt: AVR zuerst komplett durchgezogen, dann STM32 nachgezogen (M1 bis M5 für beide Plattformen). Inhaltlich ist die Portierungsarbeit trotzdem gemacht, nur nicht als eigener Schritt mit diesem Namen.

---

## M7: Parser und automatische Instrumentierung

**Werkzeugwahl:** tree-sitter (tree-sitter-c). Fehlertoleranter Parser, keine vollständige Präprozessor-Verarbeitung nötig, gut für echten Embedded-Code mit Hersteller-Headern.

**Wichtige Erkenntnis:** Die ursprüngliche manuelle Instrumentierung aus M2 war eigentlich nur Function Coverage (1 Probe pro Funktion), nicht echte Statement Coverage. Automatisches Tool (`instrument.py`) löst das: findet einzelne Anweisungen, fügt `cov_mark(id)` rückwärts ein (damit sich Positionen nicht verschieben), erzeugt automatisch eine ID zu Datei/Zeile-Map.

**Bugfix:** `instrument.py` instrumentierte anfangs auch `cov_dump()`-Aufrufe selbst. Ergibt keinen Sinn, man misst nicht die eigene Messung. Ausschlussregel ergänzt und mit Testfall verifiziert.

**Auf Hardware verifiziert:** automatisch instrumentierter Code lief zuerst nur auf AVR, später auch auf STM32 nachgeholt (gleicher generierter Code, gleiches Ergebnis: 2 von 3 Probes covered, Lücke korrekt erkannt).

---

## M8: Intrusiveness-Messung und Gcov-Vergleich

**Flash/RAM (Baseline vs. instrumentiert, 3 Probes), mit `--gc-sections` bereinigt:**

| | AVR | STM32 |
|---|---|---|
| Flash-Overhead | +128 Bytes | +52 Bytes |
| RAM-Overhead | +8 Bytes | +8 Bytes |

RAM-Overhead ist bei beiden gleich (hängt nur von der Bitmap-Größe ab). STM32 braucht weniger Flash, liegt am kompakteren Thumb-2-Befehlssatz.

**Zyklen pro cov_mark()-Aufruf:**
- AVR: 54 Zyklen (3,4 µs bei 16MHz), gemessen mit simulavr (zyklengenaue Simulation)
- STM32: 32 Zyklen (2 µs bei 16MHz), gemessen mit dem eingebauten DWT-Zykluszähler (Hardware-Feature, direkt auf dem Chip)

STM32 ist bei beiden Metriken günstiger, durchgehendes Muster, kein Zufall.

**Gcov-Vergleich (gleicher Testcode mit `--coverage` kompiliert):**

| | PC | AVR | STM32 |
|---|---|---|---|
| Ergebnis | funktioniert, erzeugt .gcda/.gcno | Linker-Fehler: `undefined reference to __gcov_exit` | identischer Fehler |

Zeigt: das Problem ist nicht "AVR ist zu schwach", sondern strukturell für alle Bare-Metal-Targets ohne Dateisystem. Bestätigt die Forschungslücke aus dem Proposal für beide Architekturen, nicht nur eine.

---

## Neues generisches Tool (covtool)

Nach dem Gespräch neu aufgebaut in `covtool/`, der alte Code (M1 bis M8) bleibt als Referenz unverändert. Anforderungen: zwei Plattformen (AVR, STM32), beliebiger C-Code, Auswahl der Abdeckungsart am Anfang, Terminierung über Schwelle und Zeitfenster.

**Aufbau:**
- `instrument/instrument.py`: Parser (tree-sitter), Modi `function`, `statement`, `loop`, Option `--exclude`, schreibt `probe_map.csv` und `cov_config.h` (Anzahl der Marker). Anweisungen ohne Klammern bekommen automatisch welche.
- `runtime/coverage.c/.h`: Bitmap mit `COV_NUM_PROBES`, `cov_mark()`, `cov_poll()`, `cov_dump()`. Plattformabhängig sind nur `cov_platform_init/millis/putc`.
- `platform/stm32`, `platform/avr`: Zeit ohne Interrupt (TIM2 beim STM32, Timer1 mit Polling beim AVR), UART.
- `host/report.py`: liest den Dump (Port oder Datei) und gleicht ihn mit `probe_map.csv` ab, zeigt auch die Zeit des Boards.

**Terminierung:** Polling statt Interrupt. Ab 60 % gecoverter Marker startet ein Ruhe-Fenster (60 s), jeder neue Marker startet es neu, danach Dump. Schwelle, Fenster und ein Notausstieg (`COV_MAX_MS`) sind per `-D` einstellbar.

**Messungen (Board-Uhr, Demo mit 11 Markern, Fenster 5 s):** STM32 8,00 s, AVR 8,04 s, beide 10/11 Marker.

**Fremdcode tinyexpr (unverändert, nur `tinyexpr.c` instrumentiert):**
- Anweisungsmodus: 408 Marker, 177 abgedeckt (43,4 %), auf STM32 und AVR dieselben 177 Marker (Reports per `diff` identisch). Ende nach 15 s über den Notausstieg, weil 60 % nicht erreicht wurden.
- Funktionsmodus: 46 Marker, 21 abgedeckt (45,7 %). Mit Schwelle 40 % Ende nach 5,01 s über das Ruhe-Fenster.
- Schleifenmodus: 19 Marker, 7 abgedeckt (36,8 %).

**Bekannte Grenzen:**
- 11 Stellen in `tinyexpr.c` werden nicht instrumentiert (Parse-Fehler durch `#ifdef` mitten in Initialisierern und Makroaufrufe wie `TE_FUN(void*)(...)` in `case`-Zweigen).
- `cov_poll()` muss regelmäßig in der Hauptschleife laufen (beim AVR mindestens einmal pro Sekunde wegen des 16-Bit-Timers). Der Aufruf steht noch im Testprogramm und wird nicht automatisch eingefügt.
- Der ST-LINK puffert UART-Ausgaben, ein Dump vor dem Öffnen des Ports wird trotzdem noch gelesen.

## Entscheidungen und Begründungen (covtool)

Zu jeder Entscheidung: was, warum, welche Alternative, und ob es gemessen oder nur überlegt ist.

1. **Neuer Ordner covtool, alte Meilensteine M1 bis M8 unverändert.** Grund: Die alten Stände bleiben als Referenz und Beleg. Alternative: im alten Code weiterbauen, dann wäre die Entwicklung nicht mehr nachvollziehbar. Überlegt.
2. **Bitmap mit 1 Bit pro Marker, die Zielplatine sendet nur IDs.** Grund: Der AVR hat nur 8 KB RAM. Die Zuordnung ID zu Datei, Zeile und Funktion macht der PC mit probe_map.csv. Alternative: Zähler pro Marker (mehr RAM) oder Namen senden (mehr Flash und Zeit). Berechnet: 408 Marker brauchen 52 Byte.
3. **Der Marker liest keine Uhr, er setzt nur das Bit und ein Flag.** Grund: kleiner Aufwand pro Marker. Die Zeit liest erst cov_poll(). Überlegt, der Einfluss auf das Zeitverhalten ist noch nicht gemessen (offen, FF2).
4. **tree-sitter als Parser.** Grund: echter Syntaxbaum, versteht Klammern und Blöcke. Alternativen: Regex (bricht bei verschachteltem Code), GCC-Plugin oder gcov (an Compiler und Plattform gebunden, gcov braucht Dateisystem). Überlegt.
5. **Änderungen von hinten nach vorne einfügen.** Grund: Die Byte-Positionen der früheren Stellen bleiben gültig. Gemessen indirekt: tinyexpr und heatshrink werden ohne Positionsfehler instrumentiert.
6. **Drei Modi: function, statement, loop, Auswahl am Start.** Grund: Wunsch des Betreuers. Condition Coverage und MC/DC nur als Literatur. Gemessen an tinyexpr: 46 Marker (function), 408 (statement), 19 (loop).
7. **Fehlende Klammern bei if, else, for, while, do werden ergänzt.** Grund: Sonst würde der Marker nur die erste Anweisung begleiten und das Programm verändern. Überlegt, durch die Läufe bestätigt (kein Verhaltensunterschied).
8. **cov_init und cov_poll werden automatisch eingefügt (--hooks).** Grund: Fremdcode soll ohne Handarbeit laufen. cov_init steht vor jedem Marker an derselben Stelle (negative Folgenummer), weil cov_init die Bitmap löscht. Gemessen: loop.c auf STM32 und AVR 8/8 ohne eigenes Testprogramm.
9. **Beendigung: Schwelle 60 %, Ruhefenster 60 s, Notausstieg (alles einstellbar), Abfrage per Polling.** Grund: Wunsch des Betreuers. Polling statt Interrupt, weil er sagte, Interrupts funktionieren nicht gut. Offen: klären, ob Timer-Interrupts gemeint waren. Gemessen: tinyexpr function Modus erreichte nur 45,7 % (meine Vorhersage von 60 % oder mehr war falsch), mit Schwelle 40 % Ende nach 5,01 s. Statement Modus 43,4 %, Ende durch Notausstieg bei 15,00 s. heatshrink 72,9 %, Ende durch Ruhefenster nach 5,09 s.
10. **Plattformschicht mit drei Funktionen: cov_platform_init, cov_platform_millis, cov_platform_putc.** Grund: Eine neue Plattform braucht nur diese drei. Gemessen: STM32 und AVR liefern identische Ergebnisse.
11. **STM32: Timer TIM2 läuft frei (1 kHz), kein Interrupt, USART2 mit 115200.** Grund: Der Takt ist nach dem Reset HSI 16 MHz. Gemessen: SystemCoreClock = 16000000.
12. **AVR ohne RTOS: Timer1 frei laufend (Vorteiler 256), UART 9600.** Grund: einfach. Grenze: Der Zähler läuft nach 1,05 s über, cov_poll muss mindestens einmal pro Sekunde laufen. UCSR0A wird auf 0 gesetzt, weil der Bootloader U2X0 setzt (sonst Zeichensalat, gemessen).
13. **AVR mit FreeRTOS: Zeit aus xTaskGetTickCount.** Grund: Der Scheduler belegt Timer1 (Compiler meldet es). Grenze: nur ganzzahlige Tickdauer, ein 128 Hz Tick wäre etwa 10 % ungenau. Gemessen: 8,04 s statt 8 s.
14. **FreeRTOS: cov_poll läuft im Idle-Hook (vApplicationIdleHook).** Grund: Läuft nur, wenn keine Task etwas zu tun hat, und braucht keine eigene Task und keinen Stack. Voraussetzung: configUSE_IDLE_HOOK = 1. Gemessen: Demo mit 3 Tasks, STM32 7/8 in 8,00 s, AVR 7/8 in 8,04 s (die nie aufgerufene Funktion fehlt wie geplant).
15. **Atomare Zugriffe auf die Marker-Daten (AVR ATOMIC_BLOCK, ARM PRIMASK).** Grund: Marker können in Interrupts und Tasks laufen. Überlegt, ein Test mit Interrupt-Last fehlt noch.
16. **Dump als Text über UART.** Grund: lesbar, einfach zu prüfen. Nachteil: bei 9600 Baud langsam für tausende Marker. Alternative: kompakter Hex- oder Binärdump (offen, Punkt "Sollte").
17. **Die Boardzeit steht im Dump (# time_ms).** Grund: Die PC-Zeit enthält etwa 1 s Bootloader. Gemessen: PC 6,18 s gegen Board 5,08 s.
18. **Ein Befehl für alles (covtool.py).** Grund: "ein Tool, das selbst funktioniert". Unterschied: --exclude (nicht instrumentiert, wird trotzdem gebaut), --skip (weder noch).
19. **Compiler-Ausgabe nur bei Fehlern.** Grund: übersichtlich. Nachteil, heute gemessen: Warnungen werden verschluckt (siehe 23). Verbesserung offen.
20. **Zwei Fremdprojekte getestet: tinyexpr und heatshrink.** Gemessen: tinyexpr 177/408 identisch auf STM32 und AVR (Reports Zeile für Zeile gleich), heatshrink 315/432 identisch auf STM32 und AVR.
21. **"Nicht abgedeckt" hat vier Ursachen:** (a) Code vom Präprozessor entfernt (heatshrink alloc und free, 33 Marker), (b) hängt von der Konfiguration ab (Fenster 8 Bit, 16 Marker), (c) toter Code (if (0), 1 Marker), (d) der Test erreicht ihn nicht (etwa 56 Marker, noch zu prüfen). Grund: Der Parser wertet #if nicht aus. Folge: Die Prozentzahl wird zu niedrig, wenn man nur Zahlen betrachtet. Gemessen und an der Quelle geprüft für (a) bis (c). Ohne (a) bis (c): 326 von 382, etwa 85,3 % (von Hand aus zwei Läufen gerechnet).
22. **heatshrink muss mit HEATSHRINK_DYNAMIC_ALLOC=0 gebaut werden (ohne malloc).** Grund: Auf dem Mikrocontroller soll kein Heap nötig sein. Gemessen: Selbsttest besteht mit statischen Puffern.
23. **-D wirkt nur, wenn das Projekt seine Einstellung mit #ifndef schützt.** Gemessen: HEATSHRINK_DYNAMIC_ALLOC (mit #ifndef) wirkt, HEATSHRINK_USE_INDEX (ohne #ifndef) wurde von der Datei überschrieben. Der Lauf war byte-identisch (315/432, 5,09 s, 7292/4/1928). Lösung: Kopie des Projekts mit geänderter Konfigdatei. Offen: Warnungen sichtbar machen.
24. **Index an oder aus (heatshrink, STM32, gemessen):** an: 315/432, 7292/4/1928 (text/data/bss). Aus: 308/432, 7164/4/904. Der Index kostet etwa 1 KB RAM, wichtig für kleine Controller.
25. **Eigener Selbsttest als Treiber (hs_main.c): komprimieren, entpacken, vergleichen.** Grund: Ein Dump kommt nur, wenn der Rundlauf stimmt. Er beweist, dass die instrumentierte Bibliothek richtig rechnet (nur für 5 Testeingaben). Bei Fehler bleibt das Programm stehen, es kommt kein Dump.
26. **Mehrere Läufe zusammenführen.** Grund: Marker-IDs bleiben bei anderen -D Optionen gleich, weil der Instrumentierer am Text arbeitet. Damit lässt sich die Coverage mehrerer Konfigurationen vereinigen. Bisher nur von Hand gerechnet, noch nicht im Tool.
27. **pdMS_TO_TICKS läuft bei 16 Bit Ticks über (AVR).** Gemessen: 3000 ms ergaben 50 ms statt 3 s (Demo 5,08 s statt 8 s). Lösung in der Demo: eigenes 32-Bit-Makro. Die erste Vermutung war zwischendurch von mir zu Unrecht verworfen und durch die Zeitmessung bestätigt.
28. **Schalter COV_DISABLED für die Vergleichsmessung.** Grund: Derselbe instrumentierte Quelltext lässt sich ohne Marker bauen (cov_mark und die anderen Aufrufe werden leer, coverage.c wird leer übersetzt). So unterscheiden sich die Programme nur um die Marker. Alternative: ein eigener Modus none in covtool.py mit den Originalquellen, aufwendiger. Einschränkung: Verglichen wird gegen instrumentierten Code ohne Marker, nicht gegen den Originalquelltext. Gemessen: Größe ohne Marker 3796/4/1856.
29. **Messung des Aufwands, langsamer Marker (1 Bit, Funktionsaufruf, Interrupt-Sperre), heatshrink auf STM32, Statement-Modus.** Gemessen: 4898 ms ohne Marker, 58996 ms mit Markern für 500 Runden (Faktor 12,0). Flash +92 % (3796 auf 7292), RAM +3,9 % (1856 auf 1928). Die Ursache (Funktionsaufruf und Interrupt-Sperre pro Marker) ist eine Schätzung, die Zahl der ausgeführten Marker wurde nicht gezählt. Gilt für eine Plattform, einen Modus, ein Programm, je einen Lauf.
30. **Schneller Marker (COV_FAST): 1 Byte pro Marker, Makro statt Funktion, keine Interrupt-Sperre.** Grund: Ein Byte zu schreiben ist unteilbar, eine Sperre ist nicht nötig. Der Preis ist mehr RAM (1 Byte statt 1 Bit pro Marker) und kein Schutz vor ungültigen IDs. cov_poll() zählt nach, höchstens alle 10 ms (COV_SCAN_MS), damit eine enge Hauptschleife nicht selbst ausgebremst wird. Gemessen: 8160 ms (Faktor 1,67 gegen ohne Marker, 7,2-mal schneller als der langsame Marker), Aufwand von 54098 auf 3262 ms. Flash 6612 (-680), RAM 2312 (+384). Dieselbe Coverage (315/432). Die Unteilbarkeit des Byte-Schreibens ist überlegt (Cortex-M und AVR), nicht gemessen. Beim AVR (8 KB RAM) wird 1 Byte pro Marker bei mehreren tausend Markern knapp, offen ist, ob COV_FAST die Standardeinstellung wird.
31. **Messausgabe mit Kennung (marker=, build=).** Grund (selbst erlebt): Der ST-LINK puffert alte UART-Ausgabe. Zuerst sahen wir zweimal exakt 4898 ms und hielten sie für zwei Messungen, es war aber alte Ausgabe derselben Variante. Seitdem trägt jede Zeile die Art des Markers und die Übersetzungszeit, so lässt sich alte Ausgabe erkennen. Lehre: Zwei auf die Millisekunde gleiche Werte sind ein Warnzeichen.
32. **Zweites Fremdprojekt, diesmal mit FreeRTOS: vier Dateien aus FreeRTOS/Demo/Common/Minimal (integer, PollQ, BlockQ, semtest), unverändert.** Grund: RTOS ist Pflicht für die Arbeit. Der Code ist fremd und nutzt mehrere Tasks, Queues und Semaphoren. Unser Treiber (app.c) startet die Tasks und prüft alle 3 Sekunden mit den eingebauten Prüffunktionen. Bei einem Fehler bleibt das Programm stehen, es kommt kein Dump (Selbsttest wie bei heatshrink). Die 3 Sekunden sind überlegt: Einige Demo-Tasks warten selbst bis zu einer Sekunde. Gemessen auf dem STM32: 164 von 188 Marker (87,2 %), 8,01 s, Größe 10872 / 8 / 33080 (bss enthält 32 KB Heap). Auf dem AVR noch nicht gemessen.
33. **Der Heap muss zum Projekt passen, Mangel bleibt unsichtbar.** Gemessen: Mit 4096 Byte Heap (heap_1) und 128 Wörtern Stack pro Task kam kein Dump. Mit 32768 Byte Heap lief dasselbe Programm. Es gab keine sichtbare Fehlermeldung. Die Ursache (zu wenig Speicher für die etwa 13 Tasks, dadurch Selbsttest fehlgeschlagen) ist aus dem Wechsel der Heapgröße erschlossen. Gezählt habe ich die Tasks nicht. Folge: Bei FreeRTOS-Projekten bedeutet ein fehlender Dump auch Speichermangel, nicht nur einen Fehler im Programm.
34. **Task-Makros (portTASK_FUNCTION) für den Parser sichtbar machen.** Problem: Der Parser kannte diese Makros nicht (12 Parse-Fehler in 4 Dateien), die Funktionsnamen im Bericht waren leer. Lösung: Der Parser sieht eine gleich lange Kopie des Quelltexts, in der portTASK_FUNCTION( name, param ) durch void name(void *param) ersetzt ist. Eingefügt wird im unveränderten Original, Positionen und Zeilen bleiben gleich. Alternative: das Projekt zuerst mit dem Präprozessor expandieren, verworfen (verfälscht Zeilennummern und Code, überlegt). Gemessen: Parse-Warnungen von 12 auf 0, Zahl der Marker unverändert (188 im Statement-Modus, 14 im Function-Modus), erzeugtes Programm gleich groß, Ergebnis gleich (164/188). Meine Vorhersage, im Function-Modus würden die Task-Funktionen ohne die Reparatur fehlen, war falsch: Sie hatten Marker, nur ohne Namen. Grenze: bekannt sind nur die zwei FreeRTOS-Makros mit dem Muster (name, param). Andere Makros, zum Beispiel die 11 Stellen in tinyexpr, bleiben offen.
35. **BlockQ (FreeRTOS-Demo) wird auf dem AVR nicht verwendet, die Ursache des Fehlschlags ist nicht gefunden.** Beobachtung (gemessen): Die eingebaute Prüfung von BlockQ besteht auf dem STM32, fällt auf dem AVR aber bei der zweiten Prüfung (6 s) durch. Ausgegeben haben wir die Zähler der drei Task-Paare. Bei Paar 1 bleibt der Consumer-Zähler bei 1 stehen, der Producer-Zähler läuft mit etwa 91 pro Sekunde weiter, die anderen Paare laufen sauber. Laut Demo-Code friert ein Zähler nach dem ersten Fehler (zum Beispiel eine Zahl in falscher Reihenfolge) für immer ein. Geprüfte und ausgeschlossene Ursachen: Heap (TASKS=14, 2007 Byte frei), Stack (192 statt 128 Byte, der freie Heap sank um genau 896 Byte, das Ergebnis blieb gleich), unsere Marker (derselbe Fehler mit COV_DISABLED), Preemption und Zeitscheiben (in beiden Konfigurationen gleich). Nicht geprüft: Unterschied der Kernel-Versionen (AVR-Kernel und neuere Demo-Dateien), Tickrate (AVR vermutlich 200 Hz, STM32 1000 Hz), 16-Bit-Ticks. Entscheidung: Für den Plattformvergleich werden nur die drei Gruppen integer, PollQ und semtest verwendet. BlockQ bleibt als STM32-Messung mit allen vier Gruppen (164 von 188) stehen.
36. **FreeRTOS-Fremdcode (drei Gruppen, 117 Marker) auf beiden Plattformen (gemessen):** STM32 105/117 (89,7 %) in 8,01 s, Größe 9916 / 8 / 33048 (bss mit 32 KB Heap). AVR 105/117 (89,7 %) in 8,10 s, Größe 9052 / 0 / 4763 (Heap 4608 Byte). Die Listen der nicht abgedeckten Marker sind identisch (diff). Damit ist die RTOS-Unterstützung an fremdem Code mit mehreren Tasks, Queues und Semaphoren auf beiden Plattformen gezeigt, mit dem Dump im Idle-Hook. Der Treiber prüft die Tasks mit den Prüffunktionen der Demo (Selbsttest wie bei heatshrink).
37. **Methode der Fehlersuche, Lehren (gemessen und erlebt):** (a) Der Schalter COV_DISABLED trennt Fehler im Programm von Fehlern durch die Instrumentierung. Ohne ihn hätten wir die Marker lange für die Ursache gehalten. (b) Jede Diagnoseausgabe trägt eine Kennung (BUILD mit Übersetzungszeit, markers=on oder off). Ohne Kennung konnte ich eine Ausgabe nicht sicher dem Programm zuordnen. (c) Die Diagnose liegt hinter Schaltern (COV_DIAG, COV_DIAG_BQ), der normale Lauf bleibt unverändert. Für den Zugriff auf versteckte Zähler wurde eine Wegwerf-Kopie des Fremdcodes mit zwei angehängten Lesefunktionen benutzt, das Original blieb unverändert. (d) Von meinen Vermutungen waren drei falsch (Zeitscheiben, Stack, Marker) und eine richtig (Heap bei den ersten Versuchen).
38. **Vergleich der Beendigungsstrategien (FF3), Entscheidungszeitpunkt (gemessen).** Programm: RTOS-Demo im Function-Modus (8 Marker), die ein Ereignis enthält, das spät kommt (late_path, zwischen 2 und 4 s). Je ein Lauf je Einstellung auf STM32 und AVR. Drei der vier alten Strategien lassen sich als Einstellung des einen Mechanismus cov_poll() ausdrücken: Sättigung = Schwelle 0 %, Ruhefenster 3 s; Idle-Erkennung = Schwelle 0 %, Fenster 0 im Idle-Hook; Timer = keine Schwelle (101 %) und Notausstieg bei fester Zeit. Ergebnisse (STM32 / AVR): Idle 6/8 nach 0,00 s / 0,04 s; Sättigung 2 s 6/8 nach 2,00 s / 2,04 s; Timer 2 s 6/8 nach 2,00 s / 2,04 s; Timer 4 s 7/8 nach 4,00 s / 4,04 s; neu (60 %, 5 s) 7/8 nach 8,00 s / 8,04 s. Die festen Zeiten und die Sättigung sehen den späten Marker nur, wenn man die richtige Zeit rät. Die neue Strategie liefert dasselbe 7/8 ohne diese Kenntnis, der Preis ist die längere Wartezeit. Einschränkungen: ein absichtlich gebautes Beispiel mit spätem Ereignis, ein Programm, ein Lauf je Einstellung, alle Strategien per Polling (die alten liefen mit Interrupts, ihr Flash- und RAM-Aufwand ist hier nicht verglichen), die Strategie Host-Kommando fehlt in covtool noch.
39. **Ein früher Dump geht verloren, wenn der Empfänger noch nicht zuhört (STM32, gemessen).** Der Idle-Dump kommt etwa 0 ms nach dem Start, der normale Ablauf (flashen, dann Empfänger starten) meldete "kein vollständiger Dump". Wurde zuerst der Empfänger gestartet und danach das Board zurückgesetzt, kam der Dump sofort (6/8). Meine erste Vermutung, das Hostskript leere beim Öffnen den Eingabepuffer, war falsch (die Datei enthält dafür keinen Aufruf), die Ursache auf der Strecke zwischen Board und Treiber habe ich nicht gefunden. Auf dem AVR tritt es nicht auf, weil das Öffnen des Ports das Board neu startet. Folge für das Tool: Strategien, die sehr früh enden, brauchen einen zuhörenden Empfänger. Offene Lösungen: Host-Kommando, oder den Dump nach dem Ende wiederholen (würde aber verändern, was ein Dump zeigt, weil das Programm weiterläuft).
38. **Vergleich der Beendigungsstrategien (FF3), Entscheidungszeitpunkt (gemessen).** Programm: RTOS-Demo im Function-Modus (8 Marker), die ein Ereignis enthält, das spät kommt (late_path, zwischen 2 und 4 s). Je ein Lauf je Einstellung auf STM32 und AVR. Drei der vier alten Strategien lassen sich als Einstellung des einen Mechanismus cov_poll() ausdrücken: Sättigung = Schwelle 0 %, Ruhefenster 3 s; Idle-Erkennung = Schwelle 0 %, Fenster 0 im Idle-Hook; Timer = keine Schwelle (101 %) und Notausstieg bei fester Zeit. Ergebnisse (STM32 / AVR): Idle 6/8 nach 0,00 s / 0,04 s; Sättigung 2 s 6/8 nach 2,00 s / 2,04 s; Timer 2 s 6/8 nach 2,00 s / 2,04 s; Timer 4 s 7/8 nach 4,00 s / 4,04 s; neu (60 %, 5 s) 7/8 nach 8,00 s / 8,04 s. Die festen Zeiten und die Sättigung sehen den späten Marker nur, wenn man die richtige Zeit rät. Die neue Strategie liefert dasselbe 7/8 ohne diese Kenntnis, der Preis ist die längere Wartezeit. Einschränkungen: ein absichtlich gebautes Beispiel mit spätem Ereignis, ein Programm, ein Lauf je Einstellung, alle Strategien per Polling (die alten liefen mit Interrupts, ihr Flash- und RAM-Aufwand ist hier nicht verglichen), die Strategie Host-Kommando fehlt in covtool noch.
39. **Ein früher Dump geht verloren, wenn der Empfänger noch nicht zuhört (STM32, gemessen).** Der Idle-Dump kommt etwa 0 ms nach dem Start, der normale Ablauf (flashen, dann Empfänger starten) meldete "kein vollständiger Dump". Wurde zuerst der Empfänger gestartet und danach das Board zurückgesetzt, kam der Dump sofort (6/8). Meine erste Vermutung, das Hostskript leere beim Öffnen den Eingabepuffer, war falsch (die Datei enthält dafür keinen Aufruf), die Ursache auf der Strecke zwischen Board und Treiber habe ich nicht gefunden. Auf dem AVR tritt es nicht auf, weil das Öffnen des Ports das Board neu startet. Folge für das Tool: Strategien, die sehr früh enden, brauchen einen zuhörenden Empfänger. Offene Lösungen: Host-Kommando, oder den Dump nach dem Ende wiederholen (würde aber verändern, was ein Dump zeigt, weil das Programm weiterläuft).
40. **Messeffekt bei RTOS (FF2), gemessen auf dem STM32.** Aufbau: Ein FreeRTOS-Task (Tickrate 1000 Hz) führt alle 20 ms einen Rundlauf (komprimieren, entpacken, vergleichen) mit der instrumentierten heatshrink-Bibliothek aus (Statement-Modus, 432 Marker), 500 Durchläufe, ein Lauf je Variante, Zeit in Ticks (1 ms Auflösung). Ohne Marker: 0 verpasste Fristen, längste Laufzeit 4 ms, Summe 800 ms (mittel 1,6 ms). Byte-Marker (COV_FAST): 0 verpasste Fristen, 7 ms, Summe 1400 ms (mittel 2,8 ms). Bit-Marker: 497 von 500 Fristen verpasst, 57 ms, Summe 11873 ms (mittel 23,7 ms). Faktoren der Summe: 1,75 und 14,8, die genauere Benchmark-Messung (Punkt 29 und 30) ergab 1,67 und 12,0, die Abweichung stammt vermutlich von der groben 1-ms-Auflösung. Der Bit-Marker macht den Task nicht mehr zeitgerecht, weil die mittlere Laufzeit über der Periode liegt und der Rückstand ständig wächst. Einschränkungen: eine Plattform, ein Programm, ein Task, ein Lauf je Variante, die Wirkung auf andere Tasks (Verdrängung, Prioritätsumkehr) und die Sperrzeit der Interrupts beim Bit-Marker sind nicht gemessen, der AVR fehlt.
41. **Faustregel zum Messeffekt (abgeleitet, nicht allgemein gemessen).** Ein instrumentierter Task hält seine Frist, solange Aufwandsfaktor mal ursprüngliche Auslastung kleiner als 1 ist. Mit Faktor 1,7 (Byte-Marker) ergibt das etwa 60 % Auslastung, mit Faktor 12 bis 15 (Bit-Marker) nur etwa 7 %. Folge für die Entscheidung 2 (1 Bit pro Marker): Der Bit-Marker spart RAM, ist für zeitkritischen Code aber kaum brauchbar. Für Echtzeitcode wird der Byte-Marker empfohlen, wenn das RAM für 1 Byte pro Marker reicht. Welche Variante Standard wird, ist noch nicht entschieden.

42. Fremde Tests als Treiber (heatshrink, greatest)
Was: Die eigene Testdatei von heatshrink (test_heatshrink_static.c, Testframework greatest) dient als Treiber. Sie wird gebaut, aber nicht instrumentiert (--exclude), ihr main wird mit -D main=hs_test_main umbenannt, ein kleiner Treiber (examples/heatshrink/hs_tests.c) ruft cov_platform_init, cov_init, den Test und danach cov_poll bis zum Dump.
Warum: Eine Bibliothek hat kein main. Ein Treiber ist immer nötig. Mit den Tests des Projekts selbst müssen wir keinen eigenen Treiber schreiben, und die Tests zeigen, was die Autoren für wichtig hielten.
Alternative: eigener Treiber (hs_main.c). Der hat 315/432, die fremden Tests 318/432 (gemessen).
Gemessen: STM32 318/432 (73,6 %), AVR 318/432 (73,6 %), je Datei Decoder 132/185, Encoder 186/247.

43. Testdatei als Kopie mit kleinerer Größengrenze
Was: In der Kopie ~/testprojekte/heatshrink_small wurde genau eine Zahl geändert (size < 64*1024 zu size < 512). Außerdem wurden in der Kopie heatshrink.c (eigenes main) und die zwei dynamic-Testdateien gelöscht. Das Original bleibt unverändert.
Warum: Der Test läuft 16 Größen bis 32 KB mit je 100 Startwerten (1600 Läufe). Das braucht rund 128 KB RAM (Eingabe auf dem Stack plus zweimal 1,5-fache Größe per malloc) und passt weder auf den STM32 (128 KB) noch auf den AVR (8 KB).
Alternative: Filter von greatest (-s, -t). Gehen nicht, weil es nur eine Suite und einen Testnamen gibt (aus dem Quelltext gelesen).
Nur überlegt: Dass kleine Eingaben dieselbe Abdeckung bringen wie große. Gemessen ist nur, dass 318/432 erreicht werden.
Grenze für die Arbeit: Ein Projekt, dessen Tests nicht in den Speicher passen, braucht eine angepasste Kopie der Tests.

44. printf und Zeit bei fremden Tests
Was: STM32: _write wird auf cov_platform_putc umgeleitet (newlib, nosys.specs), stdout ungepuffert. AVR: eigener FILE-Strom mit FDEV_SETUP_STREAM. GREATEST_USE_TIME=0, weil es keine Uhr für clock() gibt.
Warum: greatest schreibt mit fprintf(stdout). Ohne Umleitung gäbe es keine Ausgabe.
Gemessen: Code wächst auf dem STM32 von 7292 auf 41888 Bytes (printf der Bibliothek, nicht heatshrink), AVR 14266 Bytes, RAM statisch 2008 Bytes.
Beobachtung (gemessen): Die Boardzeit auf dem AVR ist falsch (5,53 s, der STM32 braucht 28,09 s). Ursache (aus dem Aufbau erklärt, nicht getrennt geprüft): Timer1 läuft nach 1,05 s über, cov_platform_millis muss mindestens einmal pro Sekunde laufen, der Test läuft aber ohne cov_poll. Die Abdeckung ist davon nicht betroffen. Offen: Überlauf-Interrupt am Timer oder cov_poll im Treiber.
Offen: Vergleich der Listen der nicht abgedeckten Marker STM32 gegen AVR bei diesem Test (Summen sind gleich).

45. cJSON mit test.c als Treiber, und die 60-Prozent-Regel bei kleiner Abdeckung
Was: cJSON.c (3206 Zeilen) wird mit test.c (Beispielprogramm im Hauptordner des Repos, 268 Zeilen, eigenes main) als Treiber getestet. test.c wird gebaut, aber nicht instrumentiert. Treiber examples/cjson/cj_tests.c wie bei heatshrink (main per -D main=cj_test_main umbenannt, _write auf UART).
Gemessen (STM32, statement): 1241 Marker, 325 abgedeckt (26,2 %). Der Parser kann 8 Stellen nicht lesen (Zeilen 158 bis 160: Funktionszeiger mit CJSON_CDECL, 165 bis 173: Code nur fuer MSVC, 3158 und 3175: Makro cJSON_ArrayForEach). Nur die letzten beiden sind ein echter Verlust (Schleifenkoerper ohne Marker, Abdeckung wird zu hoch ausgewiesen).
Befund zur Beendigung (gemessen): Mit Schwelle 60 % und Ruhefenster 5 s kam der Dump erst nach genau 100,00 s (Notausgang --max-ms), weil 26 % die Schwelle nie erreichen. Mit --threshold 0 --quiet-ms 3000 kam der Dump nach 3,15 s, gleiche Abdeckung (325/1241).
Folgerung: Die Regel "erst ab Schwelle zaehlt das Ruhefenster" passt zu dauerlaufenden Programmen. Fuer einen Treiber, der von selbst endet, passt Schwelle 0 mit Ruhefenster besser. Der Notausgang (max-ms) ist deshalb wichtig und nicht nur Sicherheit.
Grund fuer die niedrige Abdeckung (nur gelesen, nicht gemessen): test.c ist ein kleines Beispiel, kein vollstaendiger Test. Die Unity-Tests in tests/ decken vermutlich viel mehr ab.

46. Die eigenen Unity-Tests von cJSON gehen mit dem Tool noch nicht
Was: Die 20 Testdateien in cJSON/tests werden nicht als Treiber benutzt.
Warum (aus dem Quelltext gelesen): tests/common.h bindet mit #include "../cJSON.c" die Implementierung selbst ein (White-Box-Test). (1) Die Tests wuerden das Original von cJSON.c einbinden und nicht unsere instrumentierte Kopie, es gaebe keine Marker. Bei Anfuehrungszeichen sucht der Compiler zuerst relativ zur Datei, ein -I hilft nicht. (2) Jede der 20 Dateien hat ein eigenes main und ist ein eigenes Programm. Das Tool misst pro Lauf ein Programm und kann die Dumps mehrerer Laeufe noch nicht vereinigen.
Moegliche Loesung (nicht umgesetzt): Testbaum nachbauen, sodass ../cJSON.c die instrumentierte Datei ist, und die Dumps mehrerer Laeufe vereinigen.
Grenze fuer die Arbeit: Projekte, deren Tests die Implementierungsdatei per #include einbinden, brauchen Handarbeit.

47. Eigener Treiber fuer cJSON (examples/cjson/cj_api.c) und Plattformunterschied
Was: Ein eigener Treiber benutzt die oeffentliche Schnittstelle breit (Parsen, Fehlerfaelle, Bauen, Aendern, Vergleichen, Minify, Hooks) und prueft sich selbst (66 Pruefungen, Ausgabe checks= und fails=). Aufruf mit --threshold 0 --quiet-ms 3000.
Gemessen: Mit test.c als Treiber 325/1241 (26,2 %), mit cj_api.c 973/1241 (78,4 %) auf dem STM32. Die Abdeckung misst also immer Code plus Treiber.
Gemessen: STM32 checks=66 fails=0, 973/1241, Dump nach 3,06 s. AVR checks=66 fails=2 (Zeilen 39 und 40 im Treiber: erneutes Parsen der ausgegebenen Zeichenkette und Vergleich), 957/1241 (77,1 %), Dump nach 3,17 s. Der AVR braucht 35930 Bytes Code und 873 Bytes statisches RAM.
Ursache (Quelltext von print_number gelesen, passt zu den Messwerten): sprintf mit %1.17g wird von der AVR-Bibliothek nicht unterstuetzt, die ausgegebene Zahl ist falsch und nicht mehr parsebar. Deshalb fehlen auf dem AVR 18 Marker (14 in cJSON_Compare, 2 in compare_double, 2 in print_number) und ein Marker (print_number Zeile 629) wird nur auf dem AVR erreicht.
Folgerung: Die Abdeckung haengt von der C-Bibliothek der Plattform ab. Ein Vergleich auf beiden Boards zeigt solche Unterschiede.
Offen: Die zwei Parse-Fehler an cJSON_ArrayForEach (Zeilen 3158 und 3175) lassen den Schleifenkoerper ohne Marker, die Abdeckung wird dort zu hoch ausgewiesen.

48. Schleifenmakros: Option --loop-macro NAME (und Berichtigung zu 45 und 47)
Was: Neue Option --loop-macro NAME (mehrfach moeglich) in covtool.py und instrument.py. In der Kopie fuer den Parser wird NAME(...) durch while(x) ersetzt (gleiche Laenge, Zeilenumbrueche bleiben, #define-Zeilen werden nicht angefasst). Die Originaldatei wird weiter an den richtigen Stellen veraendert. while(x) und nicht for(;;), weil der Instrumentierer Endlosschleifen fuer seine Hooks sucht.
Warum eine ausdrueckliche Option und keine Automatik ("Name(...) gefolgt von {"): Eine Automatik koennte Makros wie TEST(name) { ... } als Schleife werten und im Modus loop falsche Marker setzen. Nur ueberlegt, nicht getestet.
Gemessen (cJSON.c): Parse-Fehler von 8 auf 6 Stellen (verbleibend: Funktionszeiger mit CJSON_CDECL in Zeilen 158 bis 160 und MSVC-Code in Zeilen 165 bis 173, beide ohne ausfuehrbare Anweisungen fuer gcc, nur gelesen). Modus statement: Marker-Liste vorher und nachher identisch (1241). Modus loop: 32 Marker vorher, 34 nachher (die zwei cJSON_ArrayForEach-Schleifen in cJSON_Compare).
Berichtigung: In 45 und 47 stand, der Koerper von cJSON_ArrayForEach bekaeme keine Marker und die Abdeckung werde zu hoch ausgewiesen. Das war falsch. Der Parser erholt sich dort selbst, die Anweisungen im Koerper hatten auch vorher Marker (Marker-Listen identisch). Die Warnung "Parse-Fehler ... dort wird nichts instrumentiert" meldet die Stelle des Fehlers und heisst nicht, dass alles darum herum fehlt. Echter Gewinn der Option: korrekte Zaehlung im Modus loop.

49. Nur Anweisungen zaehlen, die nach dem Praeprozessor noch Code sind (--active-lines)
Was: Neue Option --active-lines (covtool.py), intern --cpp COMPILER und --cpp-arg=FLAG (instrument.py). Fuer jede Quelldatei laeuft gcc -E mit denselben -D, -I und Prozessor-Optionen wie beim Bauen. Aus den Zeilenmarken (# 57 "datei.c") werden die Originalzeilen gelesen, die Inhalt haben. Marker auf Zeilen ohne Inhalt werden weggelassen. Bei einem Fehler im Praeprozessor (fehlender Header, #error) gibt es eine Warnung, und die Datei wird wie bisher behandelt (gemessen: heatshrink.c wegen err.h, test_heatshrink_dynamic.c wegen #error).
Warum: Code in nicht gebauten #if-Zweigen zaehlte als "nie abgedeckt" und verfaelschte die Abdeckung nach unten. Das Tool soll sagen, wie viel vom gebauten Code ein Test erreicht.
Gemessen (heatshrink, statement, STM32, fremde Tests): ohne Option 318/432 (73,6 %), mit Option 311/376 (82,7 %). 56 Marker weggelassen: Decoder 21, Encoder 35. test_heatshrink_dynamic_theft.c: 398 auf 0 Marker (ganze Datei abgeschaltet). Rechnung: nicht abgedeckt vorher 114, nachher 65, Differenz 49, dazu 7 verlorene abgedeckte Marker, zusammen 56.
Beobachtung: Die 7 verlorenen abgedeckten Marker sind sehr wahrscheinlich LOG(...)-Anweisungen, die bei abgeschalteten Debug-Ausgaben zu nichts expandieren (die erste Zeile eines mehrzeiligen Aufrufs ist nach dem Praeprozessor leer). Nur ueberlegt aus der Liste der weggelassenen Zeilen und der Rechnung, die einzelnen Marker wurden nicht verglichen.
Definition: Gezaehlt werden Anweisungen, die nach dem Praeprozessor noch Zeichen erzeugen. Eine Anweisung, die zu nichts expandiert, kann nichts ausfuehren und zaehlt nicht. Das senkt den Zaehler (abgedeckt) und den Nenner.
Grenze (nur ueberlegt): Eine Anweisung, die mitten in einem mehrzeiligen Makroaufruf beginnt, koennte als inaktiv gelten.
Status: Option ist noch nicht Standard. Noch nicht auf cJSON, tinyexpr, FreeRTOS gemessen.

50. --active-lines wird Standard, abschaltbar mit --no-active-lines
Was: covtool.py nimmt jetzt standardmaessig nur Anweisungen, die nach dem Praeprozessor noch Zeichen erzeugen (Entscheidung 49). Mit --no-active-lines werden alle Marker wie frueher gesetzt. --active-lines bleibt als wirkungslose Option erhalten, damit alte Befehle nicht abbrechen.
Warum: Die Abdeckungszahl soll ohne Zusatzwissen aussagen, wie viel vom gebauten Code ein Test erreicht. In vier Projekten zeigte sich kein Schaden, und bei einem Fehler im Praeprozessor faellt das Tool auf das alte Verhalten zurueck (mit Warnung).
Gemessen (statement-Modus, Anzahl Marker ohne und mit): heatshrink 432 zu 376 (-56), cJSON 1241 zu 1238 (-3), tinyexpr 408 zu 381 (-27, nur tinyexpr.c), FreeRTOS Minimal 188 zu 179 (-9: BlockQ.c 7, integer.c 2, nur mit -I fuer Demo/Common/include).
Auf dem Board geprueft (abgedeckte Marker vorher und nachher): heatshrink 318 zu 311 (die 7 verlorenen abgedeckten sind sehr wahrscheinlich LOG-Anweisungen, die zu nichts expandieren, siehe 49), cJSON 973 zu 973 (unveraendert). tinyexpr und FreeRTOS nur gezaehlt, nicht auf dem Board geprueft.
Praktische Folge (gemessen, mein Fehler beim Aufruf): Ohne -I fuer die Projektheader scheitert gcc -E, das Tool warnt und setzt alle Marker wie bisher (gezeigt an freertos_minimal ohne -I: 188 Marker, vier Warnungen). Die Warnung ist wichtig und darf nicht untergehen.
Offen: Die Warnungen erscheinen nur auf dem Terminal, nicht im Bericht.

51. Projektdatei (covtool.json, Rezepte in projects/)
Was: covtool.py liest eine Projektdatei im JSON-Format: --config DATEI, sonst <projekt>/covtool.json, falls vorhanden. Schluessel heissen wie die Optionen (mit Unterstrich, include und define als Kurzform), der Schluessel project nennt das Projekt selbst, Schluessel mit _ am Anfang sind Kommentare, unbekannte Schluessel sind ein Fehler. Relative Pfade zaehlen ab dem Ordner der Datei. Die Kommandozeile gewinnt bei einzelnen Werten, Listen werden ergaenzt. project und --platform sind nicht mehr Pflicht in argparse, werden aber danach geprueft. Rezepte im Repo: projects/heatshrink.json, projects/cjson.json.
Warum: Fuer ein fremdes Projekt braucht man immer dieselben Angaben (Dateien, -D, Treiber, Schwelle). Sie gehoeren zum Projekt, nicht zu einem Befehl, den man abtippt. Eine Datei kann in Git liegen und genau zeigen, wie eine Zahl in der Arbeit entstanden ist.
Alternative: YAML oder TOML. JSON, weil Python es ohne Zusatzpakete liest (nur ueberlegt, nicht verglichen).
Gemessen: heatshrink-Rezept ergibt 376 Marker (wie von Hand). cJSON-Rezept direkt aus dem geklonten Repo (skip: tests/*, test.c, cJSON_Utils.c, fuzzing/*; Treiber cj_api.c; loop_macro cJSON_ArrayForEach) ergibt 1238 Marker und auf dem STM32 973/1238 (78,6 %), Dump nach 3,06 s, identisch zum Handbefehl. Befehl: python3 covtool.py --config projects/cjson.json --platform stm32.
Grenze: Der Treiber (cj_api.c) bleibt Handarbeit pro Projekt, ebenso die Kopie heatshrink_small mit kleinerer Groessengrenze (Entscheidung 43). Ein Treiber-Muster steht noch aus.

52. Bericht im Terminal mit Art der Anweisung und Quelltext, Farben
Was: probe_map.csv hat zwei neue Spalten: kind (if, switch, for, while, do, return, jump, decl, call, assign, expr; im Modus loop weiter loop, im Modus function weiter function) und text (Quelltextzeile, gekuerzt auf 70 Zeichen). Der Bericht (host/report.py) listet standardmaessig alle Marker mit Status COVERED (gruen) und NOT COVERED (rot), id, Zeile, Art und Code, gruppiert nach Datei und Funktion. Dazu eine Zeile pro Art ("Pro Art"). --uncovered zeigt nur nicht abgedeckte Marker. Farben nur, wenn die Ausgabe ein Terminal ist (nicht bei Pipes oder Dateien).
Warum: Die Liste aller Marker mit Status war die Form des frueheren Berichts (uart_host_report.py, Meilenstein 3) und wird als Rueckmeldung am Ende gebraucht. Kein HTML: Terminal reicht. Funktionsname als Ueberschrift statt in jeder Zeile, weil die Zeilen sonst unuebersichtlich wurden (festgestellt am ersten Lauf).
Alternative: HTML-Bericht mit farbigem Quelltext (verworfen, nicht noetig). Text aus dem Quellcode erst im Bericht lesen (verworfen: der Bericht muesste wissen, wo der Quellcode liegt).
Gemessen (heatshrink, 311/376, STM32): Marker unveraendert 376. Pro Art: assign 93/103, call 42/51, decl 53/61, expr 1/3, for 4/4, if 59/61, jump 14/17, return 40/71 (56,3 %, am schlechtesten, vor allem Fehlerrueckgaben), switch 3/3, while 2/2.

53. Beendigung ohne Interrupt (Schwelle, Timer, Neustart bei neuem Marker)
Was: Der Dump wird gesendet, wenn die Abdeckung die Schwelle erreicht hat (Standard 60 %) und danach das Ruhefenster (Standard 60 s) ohne neuen Marker ablaeuft. Jeder neue Marker startet das Fenster neu. Die Pruefung laeuft per Polling in cov_poll() (Hauptschleife oder Idle-Hook), nicht per Interrupt.
Warum kein Interrupt: Ein Interrupt kann verzoegert oder blockiert werden (zum Beispiel waehrend anderer Interrupts oder kritischer Abschnitte). Polling im normalen Programmablauf haengt davon nicht ab. Der Host-Befehl ueber einen Empfangs-Interrupt (Meilenstein M4 im Proposal) wird deshalb nicht benutzt. Ob damit auch Timer-Interrupts gemeint waren, ist noch zu klaeren.
Gemessen: Die Standardwerte gelten. In den Versuchen wurden kuerzere Fenster benutzt (3 bis 5 s), um nicht jedes Mal eine Minute zu warten. Deshalb stehen in vielen Messungen Boardzeiten von 3 bis 8 s.
Grenze (gemessen bei cJSON mit test.c): Erreicht ein Programm die Schwelle nie (26 % < 60 %), startet der Timer nie, und es kommt kein Dump, ausser --max-ms ist gesetzt (Standard aus). Im Versuch kam der Dump erst durch den Notausstieg nach genau 100,00 s. Mit --threshold 0 --quiet-ms 3000 kam er nach 3,15 s bei gleicher Abdeckung. Offen: Standardwert fuer --max-ms.

54. `init URL`: ein beliebiges GitHub-Projekt ins Tool geben
   - Was: `python3 covtool.py init URL` klont das Projekt, sortiert die .c-Dateien (Bibliothek, Tests, eigene main), sucht die Include-Ordner (auch aus `#include "a/b.h"`), prüft jede Datei mit `-fsyntax-only` für STM32 und AVR und schreibt ein Rezept `projects/<name>.json`. Wenn das Projekt einen eigenen Test mit main hat, der für STM32 übersetzt, wird dieser als Treiber benutzt (main wird mit `-D main=<name>_test_main` umbenannt, ein Rahmen ruft sie auf). Sonst entsteht ein leeres Treiber-Gerüst (`<name>_manual.json`).
   - Warum: Das Tool soll nicht nur für Projekte laufen, die von Hand eingerichtet wurden. Der Nutzer soll ein Projekt suchen und eingeben können.
   - Alternative: Alles von Hand konfigurieren (so wurden heatshrink und cJSON eingerichtet, mehrere Stunden pro Projekt).
   - Grenzen (gemessen an lwrb): Die Prüfung testet nur das Übersetzen, nicht das Verhalten. Schalter wie `LWRB_DEV` kann `init` nicht erraten, die ganze Datei `lwrb_ex.c` stand hinter `#if` und hatte 0 Marker. `init` meldet das, der Nutzer setzt `-D LWRB_DEV` selbst. Ohne eigene Tests mit main bleibt ein Treiber von Hand nötig (leerer Treiber: 0/226).
   - Gemessen: ja, an lwrb.

55. lwrb mit den eigenen Tests, STM32 und AVR
   - Was: Rezept von `init`, Aufruf mit `-D LWRB_DEV`. Auf dem AVR zusätzlich `examples/lwrb/avr_atomic.c`.
   - Warum die Datei: lwrb nutzt 32-Bit-Atomics (`__atomic_load_4`, `__atomic_store_4`). Der 8-Bit-AVR hat sie nicht, avr-gcc liefert keine Bibliothek dafür. Auf einem Single-Core-AVR reicht es, Interrupts während des Zugriffs zu sperren.
   - Alternative: lwrb auf dem AVR weglassen. Verworfen, weil die Lücke klein ist und das Ergebnis für die Portierbarkeit (RQ4) etwas zeigt: Das Tool selbst ist portabel, aber ein Projekt kann Funktionen der Zielplattform voraussetzen.
   - Gemessen: STM32 und AVR gleich, 226/261 Marker (86,6 %). lwrb.c 194/226, lwrb_ex.c 32/35. Dump nach 3,19 s (STM32) und 3,77 s (AVR). Pro Art: return 26/47 (55,3 %) und jump 0/1 sind die Lücken, alles andere über 90 %.
   - Gemessen: ja.

56. Auswahl der Anweisungsarten mit `--kinds`
   - Was: `--kinds if,return,...` markiert nur die gewählten Arten (if, switch, for, while, do, return, jump, decl, call, assign, expr). Ohne die Option werden alle markiert. Im Rezept als `"kinds": "if,return"`. Unbekannte Arten werden mit einer Meldung abgelehnt.
   - Warum: Jeder Marker kostet Flash, RAM und Laufzeit. Wer nur Entscheidungen und Rückgaben prüfen will, braucht nicht alle Marker. Die Art steht schon in `probe_map.csv`, die Auswahl ist deshalb nur ein Filter beim Einfügen.
   - Alternative: Alles markieren und im Bericht filtern. Das spart aber keinen Speicher und keine Zeit auf dem Board.
   - Gemessen: tinyexpr 408 Marker, mit `if,return` 220. lwrb auf STM32: 102 statt 261 Marker, if 51/55 und return 26/47 sind identisch zum Lauf mit allen Arten. Die Auswahl verändert die Messung der anderen Arten nicht.

57. Notausstieg `--max-ms` standardmäßig an, Wartezeit des Hosts daran gekoppelt
   - Was: `--max-ms` hat jetzt den Standard 300000 (5 Minuten), vorher war er aus. `0` schaltet ihn wieder aus. Der Host wartet `max-ms` plus 30 s auf den Dump (bei `0` bis zu 3600 s), vorher fest 120 s.
   - Warum: Die Regel "60 % gefunden, dann Timer" startet den Timer nie, wenn die Schwelle nie erreicht wird. Gemessen an cJSON mit `test.c` (26,2 %): Es kam nur wegen des Notausstiegs ein Dump, nach 100,00 s. Ohne Notausstieg hängt ein unbekanntes Projekt ohne Ergebnis. Die Kopplung ist nötig, weil der Host sonst vor dem Board aufgibt.
   - Alternative: Notausstieg aus lassen (Standard 0). Verworfen, weil ein Nutzer, der ein fremdes Projekt über `init` laufen lässt, den Fehlerfall nicht kennt. Kürzerer Standard (100 s): zu knapp für größere Projekte.
   - Preis: Ein Programm, das länger als 5 Minuten läuft, wird abgeschnitten und der Bericht zeigt den Stand bis dahin. Mit `--max-ms` höher oder `0` lässt sich das ändern.
   - Gemessen: Die Wartezeit des Hosts (130 s bei 100000, 3600 s bei 0) per `--dry-run` geprüft. Ein Lauf mit dem neuen Standardwert auf dem Board ist nicht gemessen. Der Notausstieg selbst ist an cJSON gemessen (100,00 s).

58. Fortschrittszeile alle 15 Sekunden
   - Was: `cov_poll()` schickt alle `COV_PROGRESS_MS` (Standard 15000, `0` = aus) eine Zeile `# progress=<gefunden>/<alle> t=<ms>`. Sie kommt vor dem Dump, außerhalb von `dump start` und `dump end`. Der Host zeigt sie als "Fortschritt: 120 von 226 Markern (53.1 %), 30 s". In einem Terminal wird die Zeile überschrieben, in einer Pipe kommt jede als neue Zeile.
   - Warum: Bei langen Läufen (bis zum Notausstieg 5 Minuten) sieht der Nutzer sonst nichts und weiß nicht, ob das Board lebt und wie weit es ist.
   - Alternative: Eine feste Regel "nach 30 s bei 0 Markern beenden". Verworfen, weil ein Programm, das erst später die ersten Anweisungen erreicht (Warten auf einen Sensor), zu früh beendet würde und das Ergebnis falsch wäre. Die Prozentzahl in der Fortschrittszeile genügt, der Nutzer kann selbst abbrechen.
   - Preis: Das Senden hält das Programm kurz an (AVR mit 9600 Baud etwa 30 ms pro Zeile, bei 15 s Abstand vernachlässigbar). Nur reasoned, nicht gemessen.
   - Gemessen: STM32, lwrb mit leerem Treiber, `--threshold 60 --quiet-ms 60000 --max-ms 40000`: Fortschritt bei 15 s und 30 s (0 von 261), Notausstieg und Dump bei 40,00 s, Bericht 0/261. Damit ist die Lücke aus Punkt 45 (Schwelle nie erreicht) auf dem Board bestätigt geschlossen. Beim ersten Versuch mit den Rezeptwerten (`threshold 0`, `quiet_ms 3000`) kam der Dump schon nach 3,00 s, weil Schwelle 0 sofort als erreicht gilt. Das ist kein Fehler, aber wichtig: Die Notausstiegs-Messung braucht die Werte 60 und 60000.

59. Zweites Projekt über `init`: tiny-AES-c
   - Was: `python3 covtool.py init https://github.com/kokke/tiny-AES-c`, danach ein Befehl pro Board. `init` fand 1 Bibliothek (aes.c) und `test.c` mit eigener `main()`, beide Boards übersetzen alles. Es war keine Handarbeit nötig, kein `-D` und keine Zusatzdatei.
   - Warum dieses Projekt: kleine C-Bibliothek, für Mikrocontroller geschrieben, ohne Betriebssystem. Sie zeigt, dass `init` auch ohne Nacharbeit funktioniert, wenn das Projekt den eigenen Test mitbringt (anders als lwrb, wo `LWRB_DEV` und für den AVR eine Atomics-Datei nötig waren).
   - Alternative: Das Projekt von Hand einrichten. Nicht nötig.
   - Gemessen: STM32 und AVR gleich, 145/146 Marker (99,3 %). Dump nach 3,22 s (STM32) und 3,86 s (AVR). 5 Marker in durch den Präprozessor abgeschalteten Zeilen weggelassen (die Schlüssellängen 192 und 256 Bit sind nicht aktiv). Pro Art: assign 89/89, call 25/26, decl 4/4, for 17/17, if 5/5, jump 4/4, return 1/1.
   - Einzige Lücke: Zeile 231, `memcpy (ctx->Iv, iv, AES_BLOCKLEN)` (call). Vermutlich eine Funktion zum Setzen des Initialisierungsvektors, die `test.c` nicht aufruft. Nicht im Code geprüft.

60. `init` erkennt FreeRTOS-Projekte
   - Was: `init` prüft, ob Quelldateien `FreeRTOS.h` einbinden. Wenn ja: Ein Ordner mit `tasks.c` und `list.c` zusammen und alles in `portable/` gilt als Kernel des Projekts und wird übersprungen (unser Kernel wird benutzt). Header-Ordner mit `FreeRTOS.h` und `portable` werden aus `include` entfernt. Der Syntax-Check bekommt unsere Kernel-Header und unsere Config als Include. Das Rezept enthält `rtos: freertos` und `config_dir: ../examples/freertos_minimal`. `covtool.py` wählt daraus selbst den Unterordner `stm32` oder `avr`, damit ein Rezept für beide Boards gilt. Als Treiber gibt es eine RTOS-Vorlage (`cov_platform_init`, `cov_init`, eine Test-Task, `vTaskStartScheduler`). Die Idle-Hook-Funktion in `cov_freertos.c` ruft `cov_poll()` auf.
   - Warum: Viele Embedded-Projekte nutzen FreeRTOS. Ohne Erkennung scheitert jede Datei nur an `FreeRTOS.h`.
   - Alternative: Die Config des Projekts benutzen. Verworfen, weil sie zum Chip des Projekts gehört (Takt, Ports) und nicht zu unseren Boards. Auch verworfen: eigene Tests des Projekts als Treiber suchen, bei RTOS-Projekten sind sie fast immer hardwaregebunden.
   - Grenzen: Header außerhalb des Projektordners (bei freertos_minimal in `Demo/Common/include`) findet `init` nicht, sie müssen mit `-I` angegeben werden. Der Treiber (welche Tasks mit welchen Funktionen) bleibt Handarbeit. Liegt die Config des Projekts im selben Ordner wie andere Header, kann sie unsere Config überdecken (Hinweis steht im Rezept).
   - Gemessen: Erkennen und Rezept nur an einem lokalen Ordner geprüft (freertos_minimal: FreeRTOS erkannt, Rezept und Vorlage richtig, 0/4 Dateien übersetzbar wegen der externen Header, wie erwartet). Ein vollständiger Lauf auf dem Board mit einem fremden FreeRTOS-Projekt von GitHub ist nicht gemessen.

61. Abbruch bei 0 Markern
   - Was: Nach dem Instrumentieren zählt `covtool.py` die Marker in `probe_map.csv`. Bei 0 bricht es mit einer Meldung ab und baut und flasht nicht. Die Meldung nennt die möglichen Gründe: alles in `skip` oder `exclude`, keine Datei übersetzbar (fehlende Header, `-I`), alles durch den Präprozessor abgeschaltet (`-D` setzen).
   - Warum: Gemessen mit dem FreeRTOS-Kernel als Projekt (`init https://github.com/FreeRTOS/FreeRTOS-Kernel`). Alle Dateien sind Kernel und werden übersprungen, weil unser eigener Kernel benutzt wird. Das Tool lief trotzdem bis zum Flashen und lieferte einen leeren Bericht (0 von 0 Markern, Dump nach 3,00 s). Ein Nutzer mit einem fremden Projekt erfährt dadurch nicht, was falsch eingestellt ist.
   - Alternative: Nur warnen und weitermachen. Verworfen, weil Bauen und Flashen unnötig Zeit kosten und der leere Bericht wie ein Ergebnis aussieht.
   - Grenze (Befund): Den FreeRTOS-Kernel selbst misst `init` nicht, weil `init` den Kernel des Projekts durch unseren ersetzt. Das geht nur von Hand, wie bei freertos_minimal mit den vier Demo-Dateien.
   - Gemessen: ja. Vorher leerer Bericht nach Flashen, nachher Abbruch mit der Meldung direkt nach dem Instrumentieren.

62. `init`: mehrere Tests mit eigener main, Auswahl mit `--test`, auch bei FreeRTOS-Projekten
   - Was: Liegen mehrere Tests mit `main()` im selben Ordner, wird jeder einzeln geprüft (die anderen `main`-Dateien gehören nicht zum Programm). Gewählt wird der erste, der für den STM32 übersetzt. Die übrigen stehen als Hinweis im Rezept. `init --test PFAD` wählt einen bestimmten. Eigene Tests werden auch bei FreeRTOS-Projekten gesucht (korrigiert gegenüber Punkt 60, dort war das zu pauschal ausgeschlossen).
   - Warum: Gemessen an freertos-sensor-hub. Dort sind `tests/c/test_core.c` und `tests/c/test_tx_queue.c` zwei getrennte Programme im selben Ordner, `init` lehnte den Ordner vorher ab.
   - Alternative: Alle Tests in ein Programm zusammenführen. Nicht möglich, weil jeder seine eigene `main` hat und das Tool ein Programm pro Lauf misst. Die Abdeckung mehrerer Läufe zu vereinigen ist nicht gebaut.
   - Gemessen: ja.

63. Eigene `exit()` im Rahmen für fremde Tests, `stderr` auf dem AVR
   - Was: Der Rahmen für fremde Tests (`test_driver.c`) definiert eine eigene `exit()`, die `# exit(<Code>)` ausgibt und danach mit `cov_poll()` auf das Ende der Messung wartet. Auf dem AVR wird zusätzlich `stderr` auf die UART gesetzt.
   - Warum: Der Test von freertos-sensor-hub beendet sich bei einem fehlgeschlagenen `CHECK` mit `fprintf(stderr, ...)` und `exit(EXIT_FAILURE)`. Auf dem AVR zeigt `stderr` ohne Setzen ins Leere, danach bleibt `exit()` stehen. Es kam nie ein Dump. Gemessen mit der seriellen Ausgabe: Nach dem Setzen von `stderr` erschien die Meldung `CHECK failed ... test_core.c:224`, der Dump kam aber erst mit der eigenen `exit()`.
   - Alternative: Die Tests ändern (Kopie ohne `exit`). Verworfen, weil fremder Code unverändert bleiben soll (wie bei Punkt 42).
   - Gemessen: ja. AVR 128/258 Marker (49,6 %), STM32 138/258 (53,5 %). Der Unterschied liegt nur in `telemetry.c` (AVR 24/38, STM32 34/38): Der Test endet auf dem AVR nach dem ersten fehlgeschlagenen `CHECK` (Zeile 224, es fehlt ein erwarteter Text in der formatierten Ausgabe). Ursache des fehlgeschlagenen CHECK nur vermutet (Gleitkomma-Format der avr-libc), nicht geprüft.

64. `rtos` im Rezept nur, wenn die gewählten Dateien FreeRTOS brauchen
   - Was: `init` erkennt FreeRTOS wie bisher und überspringt den Kernel des Projekts. In das Rezept kommt `rtos: freertos` aber nur, wenn die messbaren Dateien oder der gewählte Test `FreeRTOS.h` einbinden.
   - Warum: Gemessen an freertos-sensor-hub, AVR, Test-Rahmen ohne gestarteten Scheduler: Mit `rtos` kommt kein Dump (zwei verschiedene Tests, beide ohne Dump), ohne `rtos` kommt er. Der STM32 läuft mit RTOS. Die Ursache im RTOS-Teil auf dem AVR ist nicht gefunden. Die Kern-Dateien des Projekts brauchen FreeRTOS nicht, also ist die Verdrahtung dort unnötig.
   - Alternative: Immer `rtos` bei erkanntem FreeRTOS. Verworfen wegen des AVR-Befunds.
   - Offen: Die Ursache für den fehlenden Dump mit RTOS und Test-Rahmen auf dem AVR ist nicht geklärt.
   - Gemessen: ja (mit und ohne rtos, beide Tests).

65. Grenze: Code in Headern wird nicht gemessen
   - Was: Der Instrumentierer verarbeitet nur `.c`-Dateien. Code in Headern (zum Beispiel `static inline`) bekommt keine Marker.
   - Befund: Der Test `test_tx_queue.c` von freertos-sensor-hub bindet nur `sensor_hub/tx_queue.h` ein, die Warteschlange liegt im Header. Ergebnis auf STM32 und AVR: 0 von 258 Markern, obwohl der Test läuft.
   - Ergebnis freertos-sensor-hub mit `test_core.c`: STM32 138/258 (53,5 %). Pro Datei: bmp280 39/87, health 18/23, i2c_bus 19/41, mpu6050 0/39, processing 16/17, sensor_state 12/13, telemetry 34/38. `mpu6050.c` bleibt komplett unberührt, der Test prüft diese Datei nicht.
   - Gemessen: ja.
