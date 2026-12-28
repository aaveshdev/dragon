#ifdef DRAGON_NATIVE_BLE_H
#include <string.h>
static uint8_t bl_event[257],bl_cmd[10],bl_addr[6],bl_data[31];
static uint16_t bl_pos,bl_end;
static uint8_t bl_count,bl_enabled,bl_valid,bl_type,bl_addrtype,bl_len;
static int8_t bl_rssi;
static int bl_recv(void){
    int n=ble_hci_recv(bl_event,257);
    if(n<=0)return n;
    if(n<2||n>257||bl_event[1]!=n-2)return -1;
    return n;
}
static int bl_command(uint16_t op,const uint8_t *params,uint8_t n){
    bl_cmd[0]=op;bl_cmd[1]=op>>8;bl_cmd[2]=n;
    if(n)memcpy(bl_cmd+3,params,n);
    if(!ble_hci_send(bl_cmd,n+3))return 0;
    uint32_t start=millis();
    for(uint32_t i=0;i<100000&&(uint32_t)(millis()-start)<1000;i++){
        int z=bl_recv();if(z<0)return 0;if(!z)continue;
        if(bl_event[0]==0x0e&&z>=6&&bl_event[3]==(uint8_t)op&&bl_event[4]==(uint8_t)(op>>8))
            return bl_event[5]==0&&bl_event[2]!=0;
        if(bl_event[0]==0x0f&&z==6&&bl_event[4]==(uint8_t)op&&bl_event[5]==(uint8_t)(op>>8)&&bl_event[2])return 0;
    }return 0;
}
int BLE_scanStart(uint16_t interval,uint16_t window,uint8_t active){
    if(bl_enabled||active>1||interval<4||interval>0x4000||window<4||window>interval)return 0;
    uint8_t p[7];p[0]=active;p[1]=interval;p[2]=interval>>8;p[3]=window;p[4]=window>>8;p[5]=0;p[6]=0;
    if(!bl_command(0x200b,p,7))return 0;
    p[0]=1;p[1]=0;if(!bl_command(0x200c,p,2))return 0;
    bl_enabled=1;bl_count=0;bl_valid=0;return 1;
}
int BLE_scanStop(void){
    if(!bl_enabled)return 0;
    uint8_t p[2]={0,0};if(!bl_command(0x200c,p,2))return 0;
    bl_enabled=0;bl_count=0;bl_valid=0;return 1;
}
int BLE_poll(void){
    bl_valid=0;
    if(!bl_enabled)return 0;
    if(!bl_count){
        int n=bl_recv();if(n<=0)return n;
        if(bl_event[0]!=0x3e)return 0;
        if(n<3)return -1;
        if(bl_event[2]!=2)return 0;
        if(n<4||!bl_event[3])return -1;
        uint16_t pos=4;
        /* Validate the entire event before yielding any of its reports. */
        for(uint8_t i=0;i<bl_event[3];i++){
            if(pos+10>n||bl_event[pos]>4||bl_event[pos+1]>1)return -1;
            uint8_t len=bl_event[pos+8];if(len>31||pos+10+len>n)return -1;
            pos+=10+len;
        }
        if(pos!=n)return -1;
        bl_count=bl_event[3];bl_pos=4;bl_end=n;
    }
    uint8_t *p=bl_event+bl_pos;
    bl_type=p[0];bl_addrtype=p[1];memcpy(bl_addr,p+2,6);bl_len=p[8];
    memcpy(bl_data,p+9,bl_len);bl_rssi=(int8_t)p[9+bl_len];
    bl_pos+=10+bl_len;bl_count--;bl_valid=1;return 1;
}
int BLE_addressByte(uint8_t i){return bl_valid&&i<6?bl_addr[i]:-1;}
int BLE_addressType(void){return bl_valid?bl_addrtype:-1;}
int BLE_eventType(void){return bl_valid?bl_type:-1;}
int BLE_rssi(void){return bl_valid?bl_rssi:127;}
int BLE_dataLength(void){return bl_valid?bl_len:0;}
int BLE_dataByte(uint8_t i){return bl_valid&&i<bl_len?bl_data[i]:-1;}
#endif
