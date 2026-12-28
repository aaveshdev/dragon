#include <stdint.h>
#include <avr/io.h>
#include <avr/interrupt.h>
#define DRAGON_WIRE_H 1
#define DRAGON_SERVO_H 1
#define DRAGON_DS3231_H 1
#define SDA 18
#define SCL 19
#define INPUT_PULLUP 2
#define OUTPUT 1
#define HIGH 1
#define LOW 0
void pinMode(uint8_t pin,uint8_t mode) {}
void digitalWrite(uint8_t pin,uint8_t value) { PORTD=pin; PORTC=value; }
void Wire_begin(void);
int Wire_setClock(unsigned long);
void Wire_beginTransmission(uint8_t);
uint8_t Wire_write(uint8_t);
uint8_t Wire_endTransmission(void);
uint8_t Wire_endTransmissionStop(uint8_t);
uint8_t Wire_requestFrom(uint8_t,uint8_t);
uint8_t Wire_requestFromStop(uint8_t,uint8_t,uint8_t);
int Wire_available(void);
int Wire_read(void);
int RTC_read(void);
int RTC_set(uint8_t,uint8_t,uint8_t,uint8_t,uint8_t,uint8_t,uint8_t);
int RTC_year(void);
int RTC_month(void);
int RTC_day(void);
int RTC_hour(void);
int RTC_lostPower(void);
uint8_t Servo_attach(uint8_t);
void Servo_writeMicroseconds(uint8_t,int);
void Servo_detach(uint8_t);
void __vector_11(void);
int main(void) {
    uint8_t fail=0;
    Wire_begin();
    if (TWBR!=72 || !Wire_setClock(400000) || TWBR!=12 || Wire_setClock(1)) fail=1;
    else {
        Wire_beginTransmission(0x68); Wire_write(0);
        if (Wire_endTransmissionStop(0) || Wire_requestFrom(0x68,2)!=2 || Wire_read()!=0x56 || Wire_read()!=0x34 || Wire_read()!=-1) fail=2;
        Wire_beginTransmission(0x69);
        if (Wire_endTransmission()!=2) fail=3;
        Wire_beginTransmission(0x68); for (int i=0;i<32;i++) Wire_write(i);
        if (Wire_write(32)!=0 || Wire_endTransmission()!=1) fail=4;
        if (!RTC_read() || RTC_year()!=2024 || RTC_month()!=2 || RTC_day()!=29 || RTC_hour()!=12 || RTC_lostPower()!=1) fail=5;
        if (RTC_set(23,2,29,1,0,0,0) || !RTC_set(24,3,1,5,7,8,9) || !RTC_read() || RTC_day()!=1 || RTC_hour()!=7 || RTC_lostPower()!=0) fail=6;
    }
    uint8_t s=Servo_attach(9);
    if (!s || Servo_attach(9) || Servo_attach(20)) fail=7;
    Servo_writeMicroseconds(s,1500); TCNT1=100;
    __vector_11();
    if (OCR1A!=3100 || PORTD!=9 || PORTC!=1) fail=8;
    TCNT1=3100; __vector_11();
    if (OCR1A!=40100 || PORTD!=9 || PORTC!=0) fail=9;
    Servo_detach(s);
    if (TIMSK1&_BV(OCIE1A)) fail=10;
    PORTB=fail?fail:0x42; return 0;
}
