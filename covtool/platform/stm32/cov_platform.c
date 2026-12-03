#include "stm32f4xx.h"
#include "coverage.h"

/* Annahme: Systemtakt 16 MHz (HSI, Werkseinstellung, keine PLL),
   APB1 ohne Teiler. */

#define COV_BAUD 115200UL

void cov_platform_init(void)
{
    /* --- Zeit: TIM2 zählt frei in ms, ohne Interrupt --- */
    RCC->APB1ENR |= RCC_APB1ENR_TIM2EN;
    TIM2->PSC = 16000U - 1U;              /* 16 MHz / 16000 = 1 kHz */
    TIM2->ARR = 0xFFFFFFFFU;              /* 32 Bit, Überlauf nach ca. 49 Tagen */
    TIM2->EGR = TIM_EGR_UG;               /* Teiler übernehmen */
    TIM2->CR1 |= TIM_CR1_CEN;

    /* --- UART: USART2 auf PA2 (TX) und PA3 (RX), ST-LINK Virtual COM --- */
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN;
    RCC->APB1ENR |= RCC_APB1ENR_USART2EN;

    GPIOA->MODER &= ~((3U << (2*2)) | (3U << (3*2)));
    GPIOA->MODER |=  ((2U << (2*2)) | (2U << (3*2)));   /* Alternate Function */
    GPIOA->AFR[0] &= ~((0xFU << (2*4)) | (0xFU << (3*4)));
    GPIOA->AFR[0] |=  ((7U   << (2*4)) | (7U   << (3*4))); /* AF7 = USART2 */

    USART2->BRR = 16000000UL / COV_BAUD;
    USART2->CR1 |= USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

uint32_t cov_platform_millis(void)
{
    return TIM2->CNT;
}

void cov_platform_putc(char c)
{
    while (!(USART2->SR & USART_SR_TXE)) {
        ;
    }
    USART2->DR = (uint8_t)c;
}

/* Die Toolchain erwartet _init (wegen -nostartfiles nicht vorhanden).
   Wir brauchen keine Konstruktoren, also leer. */
void _init(void)
{
}
