#include <NativeTCP.h>
#include <WebSocket.h>
static unsigned long ticks;
unsigned long millis(void){return ticks++;}
uint32_t net_random(void){return 0x12345678UL;}
#define IO ((volatile uint32_t*)0x10000100)
int net_link_send(const uint8_t *p,uint16_t n){IO[1]=(uint32_t)p;IO[2]=n;IO[0]=1;return IO[3];}
int net_link_recv(uint8_t *p,uint16_t n){IO[1]=(uint32_t)p;IO[2]=n;IO[0]=2;return IO[3];}
int main(void){
    TCP_config(0xc0a80102UL);
    int fail=0,r=0;
    if(!WS_begin(80))fail=1;
    else {for(int i=0;i<30&&r!=2;i++)r=WS_poll();
        if(r!=2)fail=2;
        else {r=0;for(int i=0;i<30&&r!=1;i++)r=WS_poll();
            if(r!=1||WS_length()!=2||WS_read(0)!='H'||WS_read(1)!='i')fail=3;
            else if(!WS_sendText("OK"))fail=4;
        }
    }
    *(volatile uint32_t*)0x10000000=fail?fail:0x42;return 0;
}
