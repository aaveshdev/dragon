#include <stdint.h>
#include <string.h>
#include <avr/io.h>
#define DRAGON_ESP_AT_H 1
#define ESP_AT_MAX_FRAME 256
/* Fake UART transport, real compiled AVR protocol driver. */
static const char *rx;
static uint16_t rxleft, rxat, txat, sendleft, sent;
static char tx[100];
static uint8_t overflow, commands, lastpayload[100], fail;
static unsigned long ticks;
static void feed(const char *data) { rx=data; rxat=0; rxleft=strlen(data); }
static void check(int yes,uint8_t id) { if (!yes && !fail) { fail=id; PORTB=id; } }
unsigned long millis(void) { return ticks++; }
int Serial_beginChecked(unsigned long baud) { return baud==9600; }
uint8_t Serial_overflow(void) { uint8_t v=overflow; overflow=0; return v; }
int Serial_read(void) { if (rxat==rxleft) return -1; return (uint8_t)rx[rxat++]; }
void Serial_write(uint8_t c) {
    if (sendleft) {
        if (sent<100) lastpayload[sent]=c;
        sent++; if (--sendleft==0) feed("SEND OK\r\n"); return;
    }
    if (c=='\r') return;
    if (c!='\n') { if (txat<99) tx[txat++]=c; return; }
    tx[txat]=0; txat=0; commands++;
    if (!strncmp(tx,"AT+CIPSEND=",11)) {
        uint8_t i=11; while (tx[i] && tx[i]!=',') i++;
        i++; sendleft=0; while (tx[i]>='0' && tx[i]<='9') sendleft=sendleft*10+(tx[i++]-'0');
        sent=0; feed("OK\r\n>"); return;
    }
    if (!strcmp(tx,"AT+CIPSTART=1,\"TCP\",\"example.org\",80")) { feed("1,CONNECT\r\nOK\r\n"); return; }
    if (!strcmp(tx,"AT+CIPCLOSE=2")) { feed("2,CLOSED\r\nOK\r\n"); return; }
    feed("OK\r\n");
}
void Serial_print(const char *s) { while (*s) Serial_write(*s++); }
void Serial_printBase(unsigned long n,uint8_t radix) {
    char b[10]; uint8_t i=0;
    do { b[i++]='0'+n%10; n/=10; } while (n);
    while (i) Serial_write(b[--i]);
}
int ESP_begin(unsigned long);
int ESP_join(const char *,const char *);
int ESP_server(uint16_t);
int ESP_stopServer(void);
int ESP_connect(uint8_t,const char *,uint16_t);
int ESP_sendText(uint8_t,const char *);
int ESP_poll(void);
int ESP_client(void);
int ESP_read(void);
uint16_t ESP_dropped(void);
uint16_t ESP_linkEpoch(uint8_t);
int ESP_httpBegin(uint16_t);
int ESP_httpPoll(void);
const char *ESP_httpPath(void);
int ESP_httpReply(uint16_t,const char *);
int main(void) {
    check(ESP_begin(9600)==1,1); check(commands==6,2);
    check(!ESP_join("bad\r\nAT","password") && commands==6,3);
    check(ESP_join("wifi","password") && !strcmp(tx,"AT+CWJAP=\"wifi\",\"password\""),4);
    check(ESP_server(8080) && !strcmp(tx,"AT+CIPSERVER=1,8080"),5);
    check(ESP_connect(1,"example.org",80),6);
    check(ESP_sendText(2,"abc") && sent==3 && lastpayload[0]=='a' && lastpayload[2]=='c',7);
    feed("+IPD,2,8:OK\r\n>ERR");
    check(ESP_poll()==8 && ESP_client()==2,8);
    check(ESP_read()=='O' && ESP_read()=='K' && ESP_read()=='\r' && ESP_read()=='\n' && ESP_read()=='>',9);
    check(ESP_poll()==3,10);
    feed("+IPD,3,2:ab"); check(ESP_poll()==3 && ESP_dropped()==1,11);
    check(ESP_read()=='E' && ESP_read()=='R' && ESP_read()=='R' && ESP_read()==-1,12);
    feed("+IPD,4,5:he"); check(ESP_poll()==0,13);
    feed("llo"); check(ESP_poll()==5 && ESP_client()==4 && ESP_read()=='h',14);
    while (ESP_read()>=0) {}
    check(ESP_httpBegin(80),15);
    feed("+IPD,2,11:GET /path H"); check(ESP_httpPoll()==0,16);
    feed("+IPD,2,17:TTP/1.1\r\nX: a\r\n\r\n"); check(ESP_httpPoll()==1 && !strcmp(ESP_httpPath(),"/path"),17);
    check(ESP_httpReply(200,"hi") && sent==2 && lastpayload[0]=='h' && lastpayload[1]=='i',18);
    /* Stream a 300-byte header across a single +IPD frame and several UART reads. */
    feed("+IPD,2,315:GET / HTTP/1.1\r\nX: "); check(ESP_httpPoll()==0,22);
    for (uint8_t i=0;i<8;i++) { feed("0123456789012345678901234567890123"); check(ESP_httpPoll()==0,23); }
    feed("12345678901234567890\r\n\r\n"); check(ESP_httpPoll()==1 && !strcmp(ESP_httpPath(),"/"),24);
    check(ESP_httpReply(404,"no"),25);
    check(ESP_stopServer(),26);
    uint16_t epoch=ESP_linkEpoch(1);feed("1,CLOSED\r\n");check(ESP_poll()==0 && ESP_linkEpoch(1)==epoch+1,28);
    feed("+IPD,2,3:abc"); check(ESP_poll()==3 && ESP_read()=='a',27);
    while (ESP_read()>=0) {}
    feed("+IPD,2,99999:"); check(ESP_poll()==-1,19);
    check(ESP_begin(9600),20); overflow=1; check(ESP_poll()==-1,21);
    PORTB=fail?fail:0x42; return 0;
}
