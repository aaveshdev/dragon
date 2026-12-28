#define DRAGON_BUFFERED_SERIAL 1
#include <Arduino.h>
extern void __vector_18(void);
int main(void) {
    if (Serial_beginChecked(0) || Serial_beginChecked(299) || !Serial_beginChecked(9600)) { PORTB=1; return 0; }
    for (uint8_t i=0;i<127;i++) { UCSR0A=0; UDR0=i; __vector_18(); }
    if (Serial_available()!=127 || Serial_overflow()) { PORTB=2; return 0; }
    UDR0=99; __vector_18();
    if (!Serial_overflow() || Serial_overflow()) { PORTB=3; return 0; }
    for (uint8_t i=0;i<127;i++) if (Serial_read()!=i) { PORTB=4; return 0; }
    if (Serial_read()!=-1) { PORTB=5; return 0; }
    UDR0=42; __vector_18();
    if (Serial_read()!=42) { PORTB=6; return 0; }
    UCSR0A=_BV(FE0); UDR0=3; __vector_18();
    if (Serial_available() || !Serial_overflow()) { PORTB=7; return 0; }
    PORTB=0x42; return 0;
}
