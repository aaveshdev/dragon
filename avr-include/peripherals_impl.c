/* Native freestanding ATmega328P peripheral implementation, no Arduino binary runtime. */
#ifdef DRAGON_SPI_H
void SPI_begin(void) {
    pinMode(SS,OUTPUT); digitalWrite(SS,HIGH);
    pinMode(MOSI,OUTPUT); pinMode(SCK,OUTPUT); pinMode(MISO,INPUT);
    SPCR = _BV(SPE)|_BV(MSTR); SPSR = 0;
}
void SPI_end(void) { SPCR=0; }
void SPI_configure(uint8_t mode,uint8_t bitOrder,uint8_t divisorCode) {
    SPCR = _BV(SPE)|_BV(MSTR)|((mode&3)<<2)|(bitOrder==LSBFIRST?_BV(DORD):0)|(divisorCode&3);
    SPSR=(divisorCode&4)?_BV(SPI2X):0;
}
int SPI_transfer(uint8_t value) {
    SPDR=value;
    unsigned int timeout=65535;
    while (!(SPSR&_BV(SPIF))) { if (--timeout==0) return -1; }
    return SPDR;
}
#endif
#ifdef DRAGON_WIRE_H
static uint8_t tx[32], rx[32], txlen, rxlen, rxpos, txaddr, txerr, tw_held;
static int tw_wait(void) {
    unsigned int timeout=65535;
    while (!(TWCR&_BV(TWINT))) { if (--timeout==0) return -1; }
    return TWSR&0xf8;
}
static int tw_stop(void) {
    tw_held=0;
    TWCR=_BV(TWINT)|_BV(TWEN)|_BV(TWSTO);
    unsigned int timeout=65535;
    while (TWCR&_BV(TWSTO)) { if (--timeout==0) { TWCR=0; TWCR=_BV(TWEN); return 0; } }
    return 1;
}
static void tw_abort(int status) {
    if (status==0x38) { tw_held=0; TWCR=_BV(TWINT)|_BV(TWEN); }
    else tw_stop();
}
static int tw_start(uint8_t address) {
    TWCR=_BV(TWINT)|_BV(TWSTA)|_BV(TWEN);
    int status=tw_wait();
    if (status!=0x08 && status!=0x10) return -1;
    TWDR=address; TWCR=_BV(TWINT)|_BV(TWEN);
    return tw_wait();
}
void Wire_begin(void) {
    pinMode(SDA,INPUT_PULLUP); pinMode(SCL,INPUT_PULLUP);
    TWSR=0; TWBR=72; TWCR=_BV(TWEN); txlen=0; rxlen=0; rxpos=0; txerr=0; tw_held=0;
}
int Wire_setClock(unsigned long frequency) {
    if (frequency<31250 || frequency>400000) return 0;
    unsigned long rate=(F_CPU/frequency-16)/2;
    if (rate<10 || rate>255) return 0;
    TWSR=0; TWBR=rate; return 1;
}
void Wire_beginTransmission(uint8_t addr) { txaddr=addr&127; txlen=0; txerr=addr>127; }
uint8_t Wire_write(uint8_t b) { if (txlen>=32) { txerr=1; return 0; } tx[txlen++]=b; return 1; }
uint8_t Wire_endTransmissionStop(uint8_t stop) {
    if (txerr) { if (tw_held) tw_stop(); return 1; }
    int status=tw_start(txaddr<<1);
    if (status!=0x18) { tw_abort(status); return status==0x20?2:4; }
    for (uint8_t i=0;i<txlen;i++) {
        TWDR=tx[i]; TWCR=_BV(TWINT)|_BV(TWEN);
        status=tw_wait();
        if (status!=0x28) { tw_abort(status); return status==0x30?3:4; }
    }
    if (stop) { if (!tw_stop()) return 4; } else tw_held=1; return 0;
}
uint8_t Wire_endTransmission(void) { return Wire_endTransmissionStop(1); }
uint8_t Wire_requestFromStop(uint8_t addr,uint8_t count,uint8_t stop) {
    rxlen=0; rxpos=0; if (count>32) count=32;
    if (count==0 || addr>127) { if (tw_held) tw_stop(); return 0; }
    int start=tw_start(((addr&127)<<1)|1);
    if (start!=0x40) { tw_abort(start); return 0; }
    while (rxlen<count) {
        uint8_t ack=rxlen+1<count;
        TWCR=_BV(TWINT)|_BV(TWEN)|(ack?_BV(TWEA):0);
        int status=tw_wait();
        if (status!=(ack?0x50:0x58)) { tw_abort(status); return rxlen; }
        rx[rxlen++]=TWDR;
    }
    if (stop || rxlen!=count) { if (!tw_stop()) rxlen=0; } else tw_held=1; return rxlen;
}
uint8_t Wire_requestFrom(uint8_t addr,uint8_t count) { return Wire_requestFromStop(addr,count,1); }
int Wire_available(void) { return rxlen-rxpos; }
int Wire_read(void) { if (rxpos==rxlen) return -1; return rx[rxpos++]; }
#endif
#ifdef DRAGON_SERVO_H
#ifdef DRAGON_QEMU_TIMER1
#error Servo needs exclusive Timer1
#endif
/* Four servo slots, sequential pulse scheduling over a 20 ms frame.
   Timer1 normal mode, prescaler 8, compare-A ISR, 0.5 us/tick at 16 MHz. */
static volatile uint8_t servo_used[4], servo_pin[4], servo_active=0, servo_next=0, servo_high=0;
static volatile uint16_t servo_ticks[4], servo_total=0;
ISR(TIMER1_COMPA_vect) {
    if (servo_high) {
        uint8_t slot=servo_high-1;
        digitalWrite(servo_pin[slot],LOW);
        servo_high=0;
    }
    while (servo_next<4 && !servo_used[servo_next]) servo_next++;
    if (servo_next<4) {
        uint8_t slot=servo_next++;
        servo_high=slot+1;
        digitalWrite(servo_pin[slot],HIGH);
        uint16_t ticks=servo_ticks[slot];
        OCR1A=TCNT1+ticks;
        servo_total+=ticks;
    } else {
        OCR1A=TCNT1+(40000U-servo_total);
        servo_next=0; servo_total=0;
    }
}
uint8_t Servo_attach(uint8_t pin) {
    if (pin>19) return 0;
    uint8_t saved=SREG; cli();
    for (uint8_t slot=0;slot<4;slot++) { if (servo_used[slot] && servo_pin[slot]==pin) { SREG=saved; return 0; } }
    for (uint8_t slot=0;slot<4;slot++) {
        if (!servo_used[slot]) {
            pinMode(pin,OUTPUT); digitalWrite(pin,LOW);
            servo_pin[slot]=pin; servo_ticks[slot]=3000; servo_used[slot]=1;
            if (!servo_active) {
                TCCR1A=0; TCCR1B=_BV(CS11); TCNT1=0; OCR1A=200;
                TIFR1=_BV(OCF1A); servo_next=0; servo_high=0; servo_total=0; TIMSK1|=_BV(OCIE1A);
            }
            servo_active++; SREG=saved; return slot+1;
        }
    }
    SREG=saved; return 0;
}
void Servo_writeMicroseconds(uint8_t slot,int us) {
    if (slot==0 || slot>4) return;
    if (us<544) us=544; if (us>2400) us=2400;
    uint8_t saved=SREG; cli(); servo_ticks[slot-1]=us*2; SREG=saved;
}
void Servo_write(uint8_t slot,int angle) {
    if (angle<0) angle=0; if (angle>180) angle=180;
    Servo_writeMicroseconds(slot,544+(int)((long)angle*1856L/180L));
}
void Servo_detach(uint8_t slot) {
    if (slot==0 || slot>4) return;
    uint8_t saved=SREG; cli();
    if (servo_used[slot-1]) {
        servo_used[slot-1]=0; digitalWrite(servo_pin[slot-1],LOW);
        if (servo_high==slot) servo_high=0;
        if (--servo_active==0) TIMSK1&=(uint8_t)~_BV(OCIE1A);
    }
    SREG=saved;
}
#endif
