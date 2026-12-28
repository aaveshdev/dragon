#include <stdint.h>
#include <string.h>
#include <avr/io.h>
#define DRAGON_WS_H 1
static const uint8_t *rx;
static uint16_t rp,rn;
static uint8_t tx[132],tn,closed,fail;
static unsigned long ticks;
unsigned long millis(void) {return ticks++;}
int ESP_server(uint16_t port) {return port==80;}
static uint16_t epoch;
uint16_t ESP_dropped(void) {return 0;}
uint16_t ESP_linkEpoch(uint8_t id) {return epoch;}
int ESP_client(void) {return 1;}
int ESP_poll(void) {return rn-rp;}
int ESP_read(void) {return rp<rn?rx[rp++]:-1;}
int ESP_close(uint8_t i) {closed++;return i==1;}
int ESP_send(uint8_t i,const uint8_t *data,uint16_t size) {
    tn=size;
    for (uint8_t j=0;j<size;j++) tx[j]=data[j];
    tx[size]=0;return i==1;
}
int ESP_sendText(uint8_t i,const char *text) {return ESP_send(i,(const uint8_t *)text,strlen(text));}
int WS_begin(uint16_t);
int WS_poll(void);
int WS_read(uint8_t);
uint8_t WS_length(void);
uint8_t WS_opcode(void);
int WS_sendText(const char *);
int WS_sendBinary(uint8_t);
int WS_set(uint8_t,uint8_t);
int WS_close(void);
static void feed(const char *s) {rx=(const uint8_t *)s;rp=0;rn=strlen(s);}
static void check(int ok,uint8_t n) {if (!ok && !fail) fail=n;}
int main(void) {
    check(WS_begin(80),1);
    feed("GET /chat HTTP/1.1\r\nHost: server.example.com\r\nUpgrade: websocket\r\nConnection: keep-alive, Upgrade\r\n");
    check(WS_poll()==0,2);
    feed("Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n");
    check(WS_poll()==2,3);
    check(!strcmp((const char *)tx,"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n\r\n"),4);
    const uint8_t frame[]={0x81,0x85,0x37,0xfa,0x21,0x3d,0x7f,0x9f,0x4d,0x51,0x58};
    rx=frame;rp=0;rn=3;check(WS_poll()==0,5);rn=11;
    check(WS_poll()==1 && WS_opcode()==1 && WS_length()==5 && WS_read(0)=='H' && WS_read(4)=='o' && WS_read(5)==-1,6);
    check(WS_sendText("hi") && tn==4 && tx[0]==0x81 && tx[1]==2 && tx[2]=='h',7);
    const uint8_t ping[]={0x89,0x81,1,2,3,4,40};
    rx=ping;rp=0;rn=7;check(WS_poll()==0 && tx[0]==0x8a && tx[2]==41,8);
    const uint8_t bad[]={0x82,1,42};
    rx=bad;rp=0;rn=3;check(WS_poll()==-1 && closed==1,9);
    PORTB=fail?fail:0x42;return 0;
}
