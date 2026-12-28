#ifndef Arduino_h
#define Arduino_h
/* Arduino core API for the Dragon C-to-AVR compiler (ATmega328P boards: Uno, Nano, Pro Mini).
   C functions and restricted C++ object syntax are available. */
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
#include <stdlib.h>
#include <avr/io.h>
#include <avr/interrupt.h>
#include <avr/pgmspace.h>
#include <util/delay.h>
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define LSBFIRST 0
#define MSBFIRST 1
#define CHANGE 1
#define FALLING 2
#define RISING 3
#define LED_BUILTIN 13
#define A0 14
#define A1 15
#define A2 16
#define A3 17
#define A4 18
#define A5 19
#define SDA 18
#define SCL 19
#define SS 10
#define MOSI 11
#define MISO 12
#define SCK 13
#define DEC 10
#define HEX 16
#define BIN 2
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define abs(x) ((x)>0?(x):-(x))
#define constrain(amt,low,high) ((amt)<(low)?(low):((amt)>(high)?(high):(amt)))
#define sq(x) ((x)*(x))
#define lowByte(w) ((uint8_t)((w) & 0xff))
#define highByte(w) ((uint8_t)((w) >> 8))
#define bitRead(value, bit) (((value) >> (bit)) & 0x01)
#define bitSet(value, bit) ((value) |= (1UL << (bit)))
#define bitClear(value, bit) ((value) &= ~(1UL << (bit)))
#define bitWrite(value, bit, bitvalue) ((bitvalue) ? bitSet(value, bit) : bitClear(value, bit))
#define bit(b) (1UL << (b))
#define clockCyclesPerMicrosecond() (F_CPU / 1000000UL)
typedef uint8_t byte;
typedef bool boolean;
typedef uint16_t word;
void init(void);
void pinMode(uint8_t pin, uint8_t mode);
void digitalWrite(uint8_t pin, uint8_t val);
int digitalRead(uint8_t pin);
int analogRead(uint8_t pin);
void analogWrite(uint8_t pin, int val);
unsigned long millis(void);
unsigned long micros(void);
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);
long map(long x, long in_min, long in_max, long out_min, long out_max);
long random(long max);
long random2(long min, long max);
void randomSeed(unsigned long seed);
void shiftOut(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder, uint8_t val);
uint8_t shiftIn(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder);
unsigned long pulseIn(uint8_t pin, uint8_t state, unsigned long timeout);
void Serial_begin(unsigned long baud);
void Serial_write(uint8_t c);
void Serial_print(const char *s);
void Serial_println(const char *s);
void Serial_printInt(long v);
void Serial_printlnInt(long v);
void Serial_printBase(unsigned long v, uint8_t base);
int Serial_available(void);
int Serial_read(void);
void Serial_flush(void);
int Serial_beginChecked(unsigned long baud);
uint8_t Serial_overflow(void);
void setup(void);
void loop(void);
#ifdef __cplusplus
class HardwareSerial {
public:
    void begin(unsigned long baud) { Serial_begin(baud); }
    void write(uint8_t c) { Serial_write(c); }
    void print(const char *s) { Serial_print(s); }
    void println(const char *s) { Serial_println(s); }
    void printInt(long x) { Serial_printInt(x); }
    void printlnInt(long x) { Serial_printlnInt(x); }
    int available() { return Serial_available(); }
    int read() { return Serial_read(); }
    void flush() { Serial_flush(); }
};
static HardwareSerial Serial;
#endif
#endif
