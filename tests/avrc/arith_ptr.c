#include <stdint.h>
#include <string.h>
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
static void ps(const char*s){ while(*s) put(*s++); }
static void pu(uint32_t v){ char b[11]; int i=0; if(v==0){put('0');return;} while(v){ b[i++]='0'+(int)(v%10); v/=10;} while(i) put(b[--i]); }
static void pi(int32_t v){ if(v<0){put('-'); pu((uint32_t)(-(v+1))+1);} else pu((uint32_t)v); }
static void nl(void){ put('\n'); }
struct pt { int16_t x,y; uint8_t tag; };
struct pt pts[3]={{1,2,3},{-4,5,6},{7,-8,9}};
static int16_t sum(struct pt*p,int n){ int16_t s=0; for(int i=0;i<n;i++) s+=p[i].x*p[i].y; return s; }
int16_t fib(int16_t n){ return n<2?n:fib(n-1)+fib(n-2); }
uint32_t fact(uint8_t n){ return n<2?1:n*fact(n-1); }
int16_t add(int16_t a,int16_t b){return a+b;} int16_t mul(int16_t a,int16_t b){return a*b;}
int16_t (*ops[2])(int16_t,int16_t)={add,mul};
enum {A,B=5,C};
const char names[]="alpha";
uint8_t g8=200; int8_t s8=-100; uint16_t g16=65000; int32_t g32=-123456; uint32_t u32=4000000000UL;
volatile uint8_t bssv; int arr[5];
int cls(int c){ switch(c){case 0: return 10; case 1: case 2: return 20; case 7: return 70; default: return -1;} }
int main(void){
  INIT();
  pi((int16_t)g8+s8); nl(); pi((int32_t)g16+g16); nl(); pi((int32_t)g16*g16); nl(); pu(u32/7); nl(); pu(u32%1000); nl();
  pi(g32/-7); nl(); pi(g32%1000); nl(); pi(g32*3); nl(); pi(g32>>3); nl(); pu(u32>>5); nl(); pu(u32<<3); nl();
  pi((int16_t)-17/5); nl(); pi(-17%5); nl(); pi(17/-5); nl(); pu(60000u/7u); nl(); pu(60000u%7u); nl();
  pi(sum(pts,3)); nl(); pi(fib(15)); nl(); pu(fact(12)); nl();
  pi(ops[0](3,4)); pi(ops[1](3,4)); nl();
  pi(C); pi(sizeof(struct pt)); pi(sizeof(names)); nl();
  ps(names); put(' '); pu(strlen("hello world")); put(' '); pi(strcmp("abc","abd")); nl();
  for(int i=0;i<5;i++) arr[i]=i*i; int t=0; for(int *p=arr;p<arr+5;p++) t+=*p; pi(t); nl();
  pi(cls(0)+cls(2)+cls(7)+cls(9)); nl();
  uint8_t u=250; u+=10; pi(u); int8_t q=127; q++; pi(q); nl();
  pi(bssv); bssv=3; bssv<<=2; pi(bssv); nl();
  int x=5; x+=3; pi(x>10 && x<100); pi(x||0); pi(!x); pi(~x&0xff); nl();
  char buf[8]; memset(buf,'z',7); buf[7]=0; memcpy(buf,"ab",2); ps(buf); nl();
  uint32_t h=2166136261UL; for(const char*s="dragon";*s;s++){ h^=(uint8_t)*s; h*=16777619UL;} pu(h); nl();
  int16_t k=0; do{ k+=3; if(k==9) continue; if(k>20) break; }while(1); pi(k); nl();
  pi((int16_t)(int8_t)200); pi((uint8_t)-1); pi((uint16_t)-1); nl();
  DONE();
}
