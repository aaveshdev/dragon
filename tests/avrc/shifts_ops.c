#include <stdint.h>
#ifdef __AVR__
#include <avr/io.h>
static void put(char c){ while(!(UCSR0A & _BV(UDRE0))); UDR0=c; }
#define INIT() do{UBRR0=103;UCSR0B=_BV(TXEN0);}while(0)
#define DONE() for(;;){}
#else
#include <stdio.h>
static void put(char c){ putchar(c); }
#define INIT()
#define DONE() return 0
#endif
static void pu(uint32_t v){ char b[11]; int i=0; if(v==0){put('0');put(' ');return;} while(v){ b[i++]='0'+(int)(v%10); v/=10;} while(i) put(b[--i]); put(' '); }
volatile uint32_t U=0xDEADBEEFUL; volatile int32_t S=-0x12345678L; volatile uint16_t W=0xBEEF; volatile int16_t V=-0x1234;
#define T(e) pu((uint32_t)(e));
int main(void){ INIT();
 T(U>>1)T(U>>7)T(U>>8)T(U>>9)T(U>>15)T(U>>16)T(U>>17)T(U>>23)T(U>>24)T(U>>27)T(U>>31)T(U>>32+0) put('\n');
 T(U<<1)T(U<<7)T(U<<8)T(U<<9)T(U<<15)T(U<<16)T(U<<17)T(U<<23)T(U<<24)T(U<<27)T(U<<31) put('\n');
 T(S>>1)T(S>>7)T(S>>8)T(S>>9)T(S>>15)T(S>>16)T(S>>17)T(S>>23)T(S>>24)T(S>>27)T(S>>31) put('\n');
 T(W>>1)T(W>>7)T(W>>8)T(W>>9)T(W>>15)T((uint16_t)(W<<1))T((uint16_t)(W<<7))T((uint16_t)(W<<8))T((uint16_t)(W<<9))T((uint16_t)(W<<15)) put('\n');
 T(V>>1)T(V>>7)T(V>>8)T(V>>9)T(V>>15)T((int16_t)(V<<1))T((int16_t)(V<<7))T((int16_t)(V<<8))T((int16_t)(V<<9)) put('\n');
 T(U+100000UL)T(U-100000UL)T(U&0xFF00FF00UL)T(U|0x00FF0001UL)T(U+1)T(U-1)T(W+1000)T(W-1000)T(W&0xF0)T(W|0x0F)T(V+5)T(V-5)T(V&0x7FF) put('\n');
 T(U^W)T(U+W)T(W*V)T((int32_t)V*V)T(U*3UL) put('\n');
 DONE(); }
