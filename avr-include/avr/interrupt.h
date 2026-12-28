#ifndef _AVR_INTERRUPT_H
#define _AVR_INTERRUPT_H
#include <avr/io.h>
#define sei() __asm__ __volatile__ ("sei" ::: "memory")
#define cli() __asm__ __volatile__ ("cli" ::: "memory")
#define ISR(vector, ...) void vector(void); void vector(void)
#define reti() __asm__ __volatile__ ("reti" ::: "memory")
#define EMPTY_INTERRUPT(vector) void vector(void); void vector(void) {}
#endif
