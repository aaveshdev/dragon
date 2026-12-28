#include <stdint.h>
#include <string.h>
#include <avr/io.h>
#define DRAGON_MQTT_H 1
static uint8_t tx[131],rx[128],rn,rp,tn,closed,fail;
static unsigned long ticks;
unsigned long millis(void) {return ticks++;}
static uint16_t epoch;
uint16_t ESP_dropped(void) {return 0;}
uint16_t ESP_linkEpoch(uint8_t id) {return epoch;}
int ESP_connect(uint8_t i,const char *host,uint16_t port) {return i==0 && port==1883;}
int ESP_client(void) {return 0;}
int ESP_poll(void) {return rn-rp;}
int ESP_read(void) {return rp<rn?rx[rp++]:-1;}
int ESP_close(uint8_t i) {closed++;return 1;}
int ESP_send(uint8_t i,const uint8_t *p,uint16_t n) {
    tn=n;for (uint8_t j=0;j<n;j++) tx[j]=p[j];
    if (tx[0]==0x10) {rx[0]=0x20;rx[1]=2;rx[2]=0;rx[3]=0;rp=0;rn=4;}
    if (tx[0]==0x82) {rx[0]=0x90;rx[1]=3;rx[2]=tx[2];rx[3]=tx[3];rx[4]=0;rp=0;rn=5;}
    return i==0;
}
int MQTT_connect(uint8_t,const char *,uint16_t,const char *);
int MQTT_publish(const char *,const char *,uint8_t);
int MQTT_subscribe(const char *);
int MQTT_poll(void);
int MQTT_topicByte(uint8_t);
int MQTT_payloadByte(uint8_t);
uint8_t MQTT_topicLength(void);
uint8_t MQTT_payloadLength(void);
int MQTT_disconnect(void);
static void check(int ok,uint8_t n) {if (!ok && !fail) fail=n;}
int main(void) {
    check(MQTT_connect(0,"host",1883,"dragon"),1);
    check(tn==20 && tx[0]==0x10 && tx[1]==18 && tx[2]==0 && tx[3]==4 && tx[4]=='M' && tx[8]==4 && tx[9]==2 && tx[11]==30 && tx[13]==6 && tx[14]=='d',2);
    check(MQTT_subscribe("s/#") && tx[0]==0x82 && tn==10 && tx[9]==0,3);
    check(MQTT_poll()==2,4);
    check(MQTT_publish("x","hello",1) && tn==10 && tx[0]==0x31 && tx[1]==8 && tx[4]=='x' && tx[9]=='o',5);
    check(!MQTT_publish("x/#","no",0) && !MQTT_subscribe("x#"),6);
    rx[0]=0x30;rx[1]=5;rx[2]=0;rx[3]=1;rx[4]='t';rx[5]='O';rx[6]='K';rp=0;rn=4;
    check(MQTT_poll()==0,7);rn=7;
    check(MQTT_poll()==1 && MQTT_topicLength()==1 && MQTT_payloadLength()==2 && MQTT_topicByte(0)=='t' && MQTT_payloadByte(1)=='K' && MQTT_payloadByte(2)==-1,8);
    ticks+=21000;check(MQTT_poll()==0 && tx[0]==0xc0 && tn==2,9);
    rx[0]=0xd0;rx[1]=0;rp=0;rn=2;check(MQTT_poll()==0,10);
    rx[0]=0x30;rx[1]=0x81;rx[2]=1;rp=0;rn=3;
    check(MQTT_poll()==-1 && closed==1,11);
    PORTB=fail?fail:0x42;return 0;
}
