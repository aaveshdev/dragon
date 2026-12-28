#ifndef _UTIL_DELAY_H
#define _UTIL_DELAY_H
#ifndef F_CPU
#define F_CPU 16000000UL
#endif
void __delay_cycles(unsigned long n);
/* Integer arguments only (no floating point in this compiler). */
#define _delay_ms(ms) __delay_cycles((unsigned long)(F_CPU / 1000UL) * (unsigned long)(ms))
#define _delay_us(us) __delay_cycles((unsigned long)(F_CPU / 1000000UL) * (unsigned long)(us))
#endif
