#include <NativeTCP.h>
static unsigned long ticks;
unsigned long millis(void){return ticks++;}
uint32_t net_random(void){return 0xabcdef01UL;}
#define IO ((volatile uint32_t*)0x10000100)
int net_link_send(const uint8_t *p,uint16_t n){IO[1]=(uint32_t)p;IO[2]=n;IO[0]=1;return IO[3];}
int net_link_recv(uint8_t *p,uint16_t n){IO[1]=(uint32_t)p;IO[2]=n;IO[0]=2;return IO[3];}
static void result(uint32_t v){*(volatile uint32_t*)0x10000000=v;}
