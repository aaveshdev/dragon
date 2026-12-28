#include <Arduino.h>
/* pin -> port: 0..7 = PORTD, 8..13 = PORTB bits 0..5, 14..19 = PORTC bits 0..5 */
static volatile uint8_t *pin_ddr(uint8_t p) { return p < 8 ? &DDRD : (p < 14 ? &DDRB : &DDRC); }
static volatile uint8_t *pin_port(uint8_t p) { return p < 8 ? &PORTD : (p < 14 ? &PORTB : &PORTC); }
static volatile uint8_t *pin_pin(uint8_t p) { return p < 8 ? &PIND : (p < 14 ? &PINB : &PINC); }
static uint8_t pin_bit(uint8_t p) { return p < 8 ? p : (p < 14 ? p - 8 : p - 14); }
#ifndef DRAGON_QEMU_TIMER1
static volatile unsigned long t0_overflows = 0;
static volatile unsigned long t0_millis = 0;
static volatile uint8_t t0_fract = 0;
ISR(TIMER0_OVF_vect) {
    unsigned long m = t0_millis; uint8_t f = t0_fract;
    m += 1; f += 3;
    if (f >= 125) { f -= 125; m += 1; }
    t0_fract = f; t0_millis = m; t0_overflows++;
}
void init(void) {
    sei();
    TCCR0A = _BV(WGM01) | _BV(WGM00);
    TCCR0B = _BV(CS01) | _BV(CS00);
    TIMSK0 |= _BV(TOIE0);
    TCCR1B = _BV(CS11) | _BV(CS10);
    TCCR1A = _BV(WGM10);
    TCCR2B = _BV(CS22);
    TCCR2A = _BV(WGM20);
    ADCSRA |= _BV(ADPS2) | _BV(ADPS1) | _BV(ADPS0);
    ADCSRA |= _BV(ADEN);
}
unsigned long millis(void) { unsigned long m; uint8_t s = SREG; cli(); m = t0_millis; SREG = s; return m; }
unsigned long micros(void) {
    unsigned long m; uint8_t t; uint8_t s = SREG; cli();
    m = t0_overflows; t = TCNT0;
    if ((TIFR0 & _BV(TOV0)) && (t < 255)) m++;
    SREG = s;
    return ((m << 8) + t) * 4;
}
#else
/* Test configuration: QEMU's ATmega328P model does not raise Timer0 interrupts, so the clock runs from Timer1. */
static volatile unsigned long t1_overflows = 0;
ISR(TIMER1_OVF_vect) { t1_overflows++; }
void init(void) {
    sei();
    TCCR1A = 0; TCCR1B = _BV(CS11) | _BV(CS10); TIMSK1 = _BV(TOIE1);
}
unsigned long micros(void) {
    unsigned long m; uint16_t t; uint8_t s = SREG; cli();
    m = t1_overflows; t = TCNT1;
    SREG = s;
    return ((m << 16) + t) * 4;
}
unsigned long millis(void) { return micros() / 1000; }
#endif
void delay(unsigned long ms) {
    unsigned long start = micros();
    while (ms > 0) {
        while (ms > 0 && (micros() - start) >= 1000) { ms--; start += 1000; }
    }
}
void delayMicroseconds(unsigned int us) { while (us--) { __delay_cycles(15); } }
void pinMode(uint8_t pin, uint8_t mode) {
    if (pin>19 || mode>2) return;
    uint8_t b = _BV(pin_bit(pin)); volatile uint8_t *ddr = pin_ddr(pin); volatile uint8_t *port = pin_port(pin);
    uint8_t s = SREG; cli();
    if (mode == OUTPUT) { *ddr |= b; }
    else { *ddr &= (uint8_t)~b; if (mode == INPUT_PULLUP) { *port |= b; } else { *port &= (uint8_t)~b; } }
    SREG = s;
}
static void pwm_off(uint8_t pin) {
    switch (pin) {
    case 3: TCCR2A &= (uint8_t)~_BV(COM2B1); break;
    case 5: TCCR0A &= (uint8_t)~_BV(COM0B1); break;
    case 6: TCCR0A &= (uint8_t)~_BV(COM0A1); break;
    case 9: TCCR1A &= (uint8_t)~_BV(COM1A1); break;
    case 10: TCCR1A &= (uint8_t)~_BV(COM1B1); break;
    case 11: TCCR2A &= (uint8_t)~_BV(COM2A1); break;
    default: break;
    }
}
void digitalWrite(uint8_t pin, uint8_t val) {
    if (pin>19) return;
    uint8_t b = _BV(pin_bit(pin)); volatile uint8_t *port = pin_port(pin);
    pwm_off(pin);
    uint8_t s = SREG; cli();
    if (val == LOW) { *port &= (uint8_t)~b; } else { *port |= b; }
    SREG = s;
}
int digitalRead(uint8_t pin) {
    if (pin>19) return LOW;
    pwm_off(pin);
    return (*pin_pin(pin) & _BV(pin_bit(pin))) ? HIGH : LOW;
}
int analogRead(uint8_t pin) {
    if (pin >= 14) { pin -= 14; }
    if (pin>7) return -1;
    ADMUX = _BV(REFS0) | (pin & 7);
    ADCSRA |= _BV(ADSC);
    while (ADCSRA & _BV(ADSC)) { }
    return ADC;
}
void analogWrite(uint8_t pin, int val) {
    if (pin>19) return;
    if (val <= 0) { digitalWrite(pin, LOW); return; }
    if (val >= 255) { digitalWrite(pin, HIGH); return; }
    pinMode(pin, OUTPUT);
    switch (pin) {
    case 3: TCCR2A |= _BV(COM2B1); OCR2B = val; break;
    case 5: TCCR0A |= _BV(COM0B1); OCR0B = val; break;
    case 6: TCCR0A |= _BV(COM0A1); OCR0A = val; break;
    case 9: TCCR1A |= _BV(COM1A1); OCR1A = val; break;
    case 10: TCCR1A |= _BV(COM1B1); OCR1B = val; break;
    case 11: TCCR2A |= _BV(COM2A1); OCR2A = val; break;
    default: digitalWrite(pin, val < 128 ? LOW : HIGH); break;
    }
}
long map(long x, long in_min, long in_max, long out_min, long out_max) {
    return (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min;
}
static unsigned long rnd_state = 1;
void randomSeed(unsigned long seed) { if (seed != 0) { rnd_state = seed; } }
long random(long max) {
    rnd_state = rnd_state * 1103515245UL + 12345UL;
    if (max <= 0) { return 0; }
    return (long)((rnd_state >> 8) % (unsigned long)max);
}
long random2(long lo, long hi) { return lo + random(hi - lo); }
void shiftOut(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder, uint8_t val) {
    for (uint8_t i = 0; i < 8; i++) {
        if (bitOrder == LSBFIRST) { digitalWrite(dataPin, !!(val & (1 << i))); }
        else { digitalWrite(dataPin, !!(val & (1 << (7 - i)))); }
        digitalWrite(clockPin, HIGH);
        digitalWrite(clockPin, LOW);
    }
}
uint8_t shiftIn(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder) {
    uint8_t value = 0;
    for (uint8_t i = 0; i < 8; ++i) {
        digitalWrite(clockPin, HIGH);
        if (bitOrder == LSBFIRST) { value |= digitalRead(dataPin) << i; }
        else { value |= digitalRead(dataPin) << (7 - i); }
        digitalWrite(clockPin, LOW);
    }
    return value;
}
unsigned long pulseIn(uint8_t pin, uint8_t state, unsigned long timeout) {
    unsigned long start = micros();
    while (digitalRead(pin) == state) { if (micros() - start > timeout) { return 0; } }
    while (digitalRead(pin) != state) { if (micros() - start > timeout) { return 0; } }
    unsigned long t0 = micros();
    while (digitalRead(pin) == state) { if (micros() - start > timeout) { return 0; } }
    return micros() - t0;
}
static uint8_t serial_wrote;
#ifdef DRAGON_BUFFERED_SERIAL
static volatile uint8_t serial_rx[128], serial_head, serial_tail, serial_error;
ISR(USART_RX_vect) {
    uint8_t status=UCSR0A;
    uint8_t value=UDR0;
    uint8_t next=(serial_head+1)&127;
    if ((status&(_BV(FE0)|_BV(DOR0)|_BV(UPE0))) || next==serial_tail) { serial_error=1; return; }
    serial_rx[serial_head]=value;
    serial_head=next;
}
#endif
int Serial_beginChecked(unsigned long baud) {
    if (baud<300 || baud>250000) return 0;
    unsigned long divisor=(F_CPU+baud*4UL)/(baud*8UL);
    if (divisor==0 || divisor>4096) return 0;
    unsigned long actual=F_CPU/(8UL*divisor);
    unsigned long error=actual>baud?actual-baud:baud-actual;
    if (error*100UL>baud*3UL) return 0;
    uint8_t saved=SREG; cli();
    UCSR0B=0;
    UBRR0=(uint16_t)(divisor-1);
    UCSR0A=_BV(U2X0)|_BV(TXC0);
    UCSR0C=_BV(UCSZ01)|_BV(UCSZ00);
    serial_wrote=0;
#ifdef DRAGON_BUFFERED_SERIAL
    serial_head=0; serial_tail=0; serial_error=0;
    UCSR0B=_BV(RXEN0)|_BV(TXEN0)|_BV(RXCIE0);
#else
    UCSR0B=_BV(RXEN0)|_BV(TXEN0);
#endif
    SREG=saved;
    return 1;
}
void Serial_begin(unsigned long baud) { Serial_beginChecked(baud); }
void Serial_write(uint8_t c) {
    while (!(UCSR0A&_BV(UDRE0))) {}
    uint8_t saved=SREG; cli();
    UDR0=c; UCSR0A=_BV(U2X0)|_BV(TXC0); serial_wrote=1;
    SREG=saved;
}
void Serial_print(const char *s) { while (*s) { Serial_write((uint8_t)*s++); } }
void Serial_println(const char *s) { Serial_print(s); Serial_write('\r'); Serial_write('\n'); }
void Serial_printBase(unsigned long v, uint8_t base) {
    char buf[33]; uint8_t i = 0;
    if (base < 2 || base > 36) { base = 10; }
    if (v == 0) { Serial_write('0'); return; }
    while (v) { uint8_t d = (uint8_t)(v % base); buf[i++] = d < 10 ? '0' + d : 'A' + d - 10; v /= base; }
    while (i) { Serial_write((uint8_t)buf[--i]); }
}
void Serial_printInt(long v) {
    if (v < 0) { Serial_write('-'); Serial_printBase((unsigned long)(-(v + 1)) + 1, 10); }
    else { Serial_printBase((unsigned long)v, 10); }
}
void Serial_printlnInt(long v) { Serial_printInt(v); Serial_write('\r'); Serial_write('\n'); }
#ifdef DRAGON_BUFFERED_SERIAL
int Serial_available(void) { return (serial_head-serial_tail)&127; }
int Serial_read(void) {
    if (serial_head==serial_tail) return -1;
    uint8_t value=serial_rx[serial_tail];
    serial_tail=(serial_tail+1)&127;
    return value;
}
uint8_t Serial_overflow(void) {
    uint8_t saved=SREG; cli(); uint8_t error=serial_error; serial_error=0; SREG=saved; return error;
}
#else
int Serial_available(void) { return (UCSR0A & _BV(RXC0)) ? 1 : 0; }
int Serial_read(void) { if (UCSR0A & _BV(RXC0)) { return UDR0; } return -1; }
uint8_t Serial_overflow(void) { return (UCSR0A&_BV(DOR0))!=0; }
#endif
void Serial_flush(void) { if (serial_wrote) { while (!(UCSR0A&_BV(TXC0))) {} } }
