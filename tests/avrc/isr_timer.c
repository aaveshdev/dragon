#include <avr/io.h>
#include <avr/interrupt.h>
#include <util/delay.h>
#include <avr/pgmspace.h>
#include <stdint.h>
#include <stdbool.h>
#define RB 8
static volatile uint8_t rb[RB]; static volatile uint8_t head, tail;
static volatile uint16_t ticks;
const char msg[] PROGMEM = "tick ";
static void put(char c){ while(!(UCSR0A & _BV(UDRE0))); UDR0=c; }
static void ps_P(const char*s){ char c; while((c=pgm_read_byte(s++))) put(c); }
static void pu(uint16_t v){ char b[6]; int i=0; if(!v){put('0');return;} while(v){b[i++]='0'+v%10; v/=10;} while(i) put(b[--i]); }
ISR(TIMER1_OVF_vect){ ticks++; }
ISR(USART_RX_vect){ uint8_t n=(head+1)%RB; if(n!=tail){rb[head]=UDR0; head=n;} }
int main(void){
  UBRR0=103; UCSR0B=_BV(TXEN0)|_BV(RXEN0)|_BV(RXCIE0);
  TCCR1B=_BV(CS10); TIMSK1=_BV(TOIE1);
  sei();
  for(uint8_t k=0;k<3;k++){ uint16_t t0; do{ cli(); t0=ticks; sei(); }while(t0<3*(k+1)); ps_P(msg); pu(k); put('\n'); }
  _delay_ms(10);
  put('D'); put('\n');
  for(;;){ sleep: ; }
}
