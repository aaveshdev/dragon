#include <NativeTCP.h>
#include <MQTT.h>
static unsigned long ticks;
unsigned long millis(void){return ticks++;}
uint32_t net_random(void){return 0xabcdef01UL;}
/* Test-only virtual IPv4 link, never part of firmware API. */
#define IO ((volatile uint32_t*)0x10000100)
int net_link_send(const uint8_t *p,uint16_t n){IO[1]=(uint32_t)p;IO[2]=n;IO[0]=1;return IO[3];}
int net_link_recv(uint8_t *p,uint16_t n){IO[1]=(uint32_t)p;IO[2]=n;IO[0]=2;return IO[3];}
int main(void){
    TCP_config(0xc0a80102UL);
    int fail=0;
    if(MQTT_connect(0,"192.168.1.1",1883,"dragon")!=1)fail=1;
    else if(!MQTT_subscribe("t/#"))fail=2;
    else if(MQTT_poll()!=2)fail=3;
    else if(!MQTT_publish("hello","world",0))fail=4;
    else if(MQTT_poll()!=1||MQTT_topicLength()!=1||MQTT_topicByte(0)!='t'||MQTT_payloadByte(0)!='O'||MQTT_payloadByte(1)!='K')fail=5;
    else if(!MQTT_disconnect())fail=6;
    *(volatile uint32_t*)0x10000000=fail?fail:0x42;return 0;
}
