#ifdef DRAGON_CAN_H
static uint8_t can_cs,can_ok,can_mode,can_bad,can_tx[8],can_rx[8],can_len;
static uint16_t can_id;
static void can_select(void) {SPI_configure(0,MSBFIRST,0);digitalWrite(can_cs,LOW);}
static void can_release(void) {digitalWrite(can_cs,HIGH);}
static int can_x(uint8_t v) {int r=SPI_transfer(v);if (r<0) {can_bad=1;return 0;}return r;}
static uint8_t can_reg(uint8_t a) {can_select();can_x(3);can_x(a);uint8_t r=can_x(0);can_release();return r;}
static void can_write(uint8_t a,uint8_t v) {can_select();can_x(2);can_x(a);can_x(v);can_release();}
static void can_modify(uint8_t a,uint8_t mask,uint8_t v) {can_select();can_x(5);can_x(a);can_x(mask);can_x(v);can_release();}
static int can_setmode(uint8_t mode) {
    can_modify(0x0f,0xe0,mode);
    for (uint16_t i=0;i<1000 && !can_bad;i++) if ((can_reg(0x0e)&0xe0)==mode) return 1;
    return 0;
}
int CAN_begin(uint8_t cs,uint16_t kbps,uint8_t mode) {
    can_ok=0;can_bad=0;can_len=0;
    if (cs>19 || cs==11 || cs==12 || cs==13 || mode>2) return 0;
    uint8_t brp;
    if (kbps==500) brp=0;else if (kbps==250) brp=1;else if (kbps==125) brp=3;else return 0;
    can_cs=cs;SPI_begin();pinMode(cs,OUTPUT);digitalWrite(cs,HIGH);
    can_select();can_x(0xc0);can_release();delay(5);
    if (!can_setmode(0x80)) return 0;
    /* 16 time quanta: SYNC 1, PROP 5, PH1 8, PH2 2; sample 87.5%. */
    can_write(0x2a,brp);can_write(0x29,0xbc);can_write(0x28,1);
    if (can_reg(0x2a)!=brp || can_reg(0x29)!=0xbc || can_reg(0x28)!=1) return 0;
    can_write(0x60,0x64);can_write(0x70,0x60); /* receive all, rollover */
    can_write(0x2b,0);can_write(0x2c,0);can_write(0x30,0);
    can_mode=mode;
    can_ok=can_setmode(mode==0?0:mode==1?0x40:0x60);
    return can_ok;
}
int CAN_set(uint8_t index,uint8_t value) {if (index>=8) return 0;can_tx[index]=value;return 1;}
int CAN_send(uint16_t id,uint8_t length) {
    if (!can_ok || can_mode==2 || id>2047 || length>8 || can_bad || (can_reg(0x30)&8)) return 0;
    can_select();can_x(2);can_x(0x31);can_x(id>>3);can_x((id&7)<<5);can_x(0);can_x(0);can_x(length);
    for (uint8_t i=0;i<length;i++) can_x(can_tx[i]);
    can_release();
    if (can_bad) return 0;
    can_select();can_x(0x81);can_release();
    return !can_bad; /* queued, not acknowledgement of delivery */
}
int CAN_poll(void) {
    can_len=0;if (!can_ok || can_bad) return -1;
    uint8_t flags=can_reg(0x2c),slot=0;
    if (flags&1) slot=0;else if (flags&2) slot=1;else return can_bad?-1:0;
    uint8_t a=slot?0x71:0x61;
    can_select();can_x(3);can_x(a);
    uint8_t hi=can_x(0),lo=can_x(0);can_x(0);can_x(0);uint8_t dlc=can_x(0);
    uint8_t n=dlc&15;
    if (n<=8) for (uint8_t i=0;i<n;i++) can_rx[i]=can_x(0);
    can_release();can_modify(0x2c,slot?2:1,0);
    if (can_bad || (lo&8) || (dlc&64) || n>8) return -1;
    can_id=((uint16_t)hi<<3)|(lo>>5);can_len=n;return 1;
}
uint16_t CAN_id(void) {return can_id;}
uint8_t CAN_length(void) {return can_len;}
int CAN_read(uint8_t index) {return index<can_len?can_rx[index]:-1;}
int CAN_errors(void) {if (!can_ok || can_bad) return -1;int e=can_reg(0x2d);return can_bad?-1:e;}
#endif
