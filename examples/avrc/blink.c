/* Blink the Uno's LED on PB5 (pin 13) with plain avr-libc style C.
   dragon -c examples/avrc/blink.c --target avr-uno -o blink.hex */
#include <avr/io.h>
#include <util/delay.h>
int main(void) {
    DDRB |= _BV(PB5);
    for (;;) {
        PORTB ^= _BV(PB5);
        _delay_ms(500);
    }
}
