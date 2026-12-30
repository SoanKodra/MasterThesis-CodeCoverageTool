/* AVR hat keine 32-Bit-Atomics. Auf einem Single-Core-AVR reicht es,
 * die Interrupts waehrend des Zugriffs zu sperren. */
#include <stdint.h>
#include <util/atomic.h>

uint32_t __atomic_load_4(const volatile void *p, int order)
{
    uint32_t v;
    (void)order;
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
        v = *(const volatile uint32_t *)p;
    }
    return v;
}

void __atomic_store_4(volatile void *p, uint32_t v, int order)
{
    (void)order;
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
        *(volatile uint32_t *)p = v;
    }
}
