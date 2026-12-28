#ifndef _AVR_WDT_H
#define _AVR_WDT_H
#include <avr/io.h>
#define wdt_reset() __asm__ __volatile__ ("wdr")
#endif
