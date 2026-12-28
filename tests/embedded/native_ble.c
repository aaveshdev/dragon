#include <NativeBLE.h>
#include <string.h>
static unsigned long tick;
static uint8_t opcode,command,eventid;
unsigned long millis(void){return tick++;}
int ble_hci_send(const uint8_t *p,uint16_t n){
    if(p[1]!=0x20||n!=3+p[2])return 0;
    if(p[0]==0x0b){
        if(n!=10||p[3]!=1||p[4]!=16||p[5]!=0||p[6]!=8||p[7]!=0||p[8]!=0||p[9]!=0)return 0;
    }else if(p[0]==0x0c){if(n!=5||p[3]>1||p[4])return 0;eventid=p[3]?1:0;}
    else return 0;
    opcode=p[0];command=1;return 1;
}
int ble_hci_recv(uint8_t *p,uint16_t cap){
    if(command){uint8_t ok[]={0x0e,4,1,0,0x20,0};ok[3]=opcode;memcpy(p,ok,6);command=0;return 6;}
    if(eventid==1){
        uint8_t adv[]={0x3e,27,2,2,0,1,1,2,3,4,5,6,3,2,1,6,0xc4,4,0,7,8,9,10,11,12,2,0xaa,0xbb,0x7f};
        memcpy(p,adv,sizeof(adv));eventid=2;return sizeof(adv);
    }
    if(eventid==2){uint8_t bad[]={0x3e,2,2,1};memcpy(p,bad,4);eventid=0;return 4;}
    return 0;
}
int main(void){
    int fail=0;
    if(BLE_scanStart(3,3,1)||!BLE_scanStart(16,8,1))fail=1;
    else if(BLE_poll()!=1||BLE_addressType()!=1||BLE_addressByte(5)!=6||BLE_dataLength()!=3||BLE_dataByte(2)!=6||BLE_rssi()!=-60)fail=2;
    else if(BLE_poll()!=1||BLE_eventType()!=4||BLE_addressByte(0)!=7||BLE_dataByte(1)!=0xbb||BLE_rssi()!=127)fail=3;
    else if(BLE_poll()!=-1||BLE_dataByte(0)!=-1||!BLE_scanStop())fail=4;
    *(volatile uint32_t*)0x10000000=fail?fail:0x42;return 0;
}
