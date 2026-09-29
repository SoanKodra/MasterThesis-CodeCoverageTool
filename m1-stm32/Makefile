# Makefile fuer den STM32-Build (Host-Kommando-Demo)
# Aufruf: make          (kompiliert)
#         make flash    (kompiliert und flasht)
#         make clean    (raeumt auf)

CC = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
OPENOCD = openocd

CFLAGS = -mcpu=cortex-m4 -mthumb -DSTM32F411xE \
  -Icmsis/include -I../m2-static-lib \
  -Os -g

LDFLAGS = -T cmsis/stm32f411re.ld -Wl,--gc-sections -nostartfiles --specs=nosys.specs

TARGET = m7_integration_stm32
SOURCES = m7_integration_main.c uart.c coverage_dump_uart.c instrumented_target.c \
  ../m2-static-lib/coverage.c \
  cmsis/system_stm32f4xx.c cmsis/startup_stm32f411xe.s

all: $(TARGET).elf

$(TARGET).elf: $(SOURCES)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $(TARGET).elf $(SOURCES)

flash: $(TARGET).elf
	$(OPENOCD) -f interface/stlink.cfg -f target/stm32f4x.cfg \
	  -c "program $(TARGET).elf verify reset exit"

clean:
	rm -f $(TARGET).elf

.PHONY: all flash clean
