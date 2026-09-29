# Makefile fuer den AVR-Build (Host-Kommando-Demo)
# Aufruf: make          (kompiliert)
#         make flash    (kompiliert und flasht)
#         make clean    (raeumt auf)

MCU = atmega2560
F_CPU = 16000000UL
PORT = /dev/ttyUSB0

CC = avr-gcc
OBJCOPY = avr-objcopy
AVRDUDE = avrdude

CFLAGS = -mmcu=$(MCU) -DF_CPU=$(F_CPU) -Os -I..

TARGET = m7_integration
SOURCES = m7_integration_main.c uart.c coverage_dump_uart.c instrumented_target.c ../coverage.c

all: $(TARGET).hex

$(TARGET).elf: $(SOURCES)
	$(CC) $(CFLAGS) -o $(TARGET).elf $(SOURCES)

$(TARGET).hex: $(TARGET).elf
	$(OBJCOPY) -O ihex -R .eeprom $(TARGET).elf $(TARGET).hex

flash: $(TARGET).hex
	$(AVRDUDE) -c wiring -p $(MCU) -P $(PORT) -b 115200 -D -U flash:w:$(TARGET).hex:i

clean:
	rm -f $(TARGET).elf $(TARGET).hex

.PHONY: all flash clean
