#ifndef _AVR_SLEEP_H
#define _AVR_SLEEP_H
#include <avr/io.h>
#define sleep_cpu() __asm__ __volatile__ ("sleep" ::: "memory")
#define sleep_enable() (SMCR |= 1)
#define sleep_disable() (SMCR &= (unsigned char)~1)
#define set_sleep_mode(m) (SMCR = (SMCR & 0xF1) | (m))
#define SLEEP_MODE_IDLE (0<<1)
#define SLEEP_MODE_ADC (1<<1)
#define SLEEP_MODE_PWR_DOWN (2<<1)
#define SLEEP_MODE_PWR_SAVE (3<<1)
#define SLEEP_MODE_STANDBY (6<<1)
#endif
