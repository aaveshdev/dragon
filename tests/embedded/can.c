#include <stdint.h>
#include <avr/io.h>
#define DRAGON_CAN_H 1
#define MSBFIRST 1
#define HIGH 1
#define LOW 0
#define OUTPUT 1
static uint8_t regs[128],selected,cmd,pos,addr,mask,fail;
void SPI_begin(void) {}
void SPI_configure(uint8_t mode,uint8_t order,uint8_t speed) {}
void delay(unsigned long ms) {}
void pinMode(uint8_t p,uint8_t mode) {}
void digitalWrite(uint8_t p,uint8_t v) {selected=!v;pos=0;}
static void reg_write(uint8_t a,uint8_t v) {
    regs[a]=v;if (a==0x0f) regs[0x0e]=v&0xe0;
}
int SPI_transfer(uint8_t v) {
    if (!selected) return -1;
    if (!pos++) {
        cmd=v;
        if (v==0xc0) {regs[0x0e]=0x80;regs[0x0f]=0x80;}
        if (v==0x81) {
            for (uint8_t i=0;i<13;i++) regs[0x61+i]=regs[0x31+i];
            regs[0x2c]|=1;regs[0x30]&=~8;
        }
        return 0;
    }
    if (pos==2) {addr=v;return 0;}
    if (cmd==3) return regs[addr++];
    if (cmd==2) reg_write(addr++,v);
    if (cmd==5) {
        if (pos==3) mask=v;
        else if (pos==4) reg_write(addr,(regs[addr]&~mask)|(v&mask));
    }
    return 0;
}
int CAN_begin(uint8_t,uint16_t,uint8_t);
int CAN_set(uint8_t,uint8_t);
int CAN_send(uint16_t,uint8_t);
int CAN_poll(void);
uint16_t CAN_id(void);
uint8_t CAN_length(void);
int CAN_read(uint8_t);
int CAN_errors(void);
static void check(int ok,uint8_t n) {if (!ok && !fail) fail=n;}
int main(void) {
    check(!CAN_begin(10,100,0) && CAN_begin(10,500,1),1);
    check(regs[0x28]==1 && regs[0x29]==0xbc && regs[0x2a]==0 && regs[0x0e]==0x40,2);
    check(CAN_set(0,42) && CAN_set(1,255) && !CAN_set(8,0) && !CAN_send(2048,1),3);
    check(CAN_send(0x123,2) && regs[0x31]==0x24 && regs[0x32]==0x60 && regs[0x35]==2,4);
    check(CAN_poll()==1 && CAN_id()==0x123 && CAN_length()==2 && CAN_read(0)==42 && CAN_read(1)==255 && CAN_read(2)==-1 && CAN_poll()==0,5);
    regs[0x2c]=1;regs[0x62]=8;check(CAN_poll()==-1,6);
    check(CAN_begin(10,250,2) && regs[0x2a]==1 && regs[0x0e]==0x60 && !CAN_send(1,1),7);
    PORTB=fail?fail:0x42;return 0;
}
