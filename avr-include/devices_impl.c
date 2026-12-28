#ifdef DRAGON_EEPROM_H
uint16_t EEPROM_length(void) { return 1024; }
static int ee_wait(void) {
    unsigned long start=millis();
    while (EECR&_BV(EEPE)) { if (millis()-start>20) return 0; }
    return 1;
}
int EEPROM_read(uint16_t address) {
    if (address>=1024 || !ee_wait()) return -1;
    uint8_t saved=SREG; cli();
    EEAR=address; EECR|=_BV(EERE); int value=EEDR; SREG=saved; return value;
}
int EEPROM_write(uint16_t address,uint8_t value) {
    if (address>=1024 || !ee_wait()) return 0;
    uint8_t saved=SREG; cli();
    EEAR=address; EEDR=value; EECR=0;
    /* Must be adjacent machine instructions: EEPE within 4 cycles of EEMPE. */
    __asm__ __volatile__("dragon_eeprom_commit" ::: "memory");
    SREG=saved; return ee_wait();
}
int EEPROM_update(uint16_t address,uint8_t value) {
    int old=EEPROM_read(address); if (old<0) return 0; if (old==value) return 1;
    return EEPROM_write(address,value);
}
#endif
#ifdef DRAGON_DMD_H
static uint8_t dmd_pixels[64], dmd_a,dmd_b,dmd_latch,dmd_oe,dmd_enable,dmd_invert,dmd_row,dmd_ok,dmd_auto;
static void dmd_out(uint8_t pin,uint8_t value) { digitalWrite(pin,value); }
int DMD_begin(uint8_t a,uint8_t b,uint8_t latch,uint8_t oe,uint8_t enableHigh,uint8_t pixelsActiveLow) {
    if (dmd_auto || a>19 || b>19 || latch>19 || oe>19 || a==b || a==latch || a==oe || b==latch || b==oe || latch==oe) return 0;
    if ((a>=10 && a<=13) || (b>=10 && b<=13) || (latch>=10 && latch<=13) || (oe>=10 && oe<=13)) return 0;
    dmd_a=a; dmd_b=b; dmd_latch=latch; dmd_oe=oe; dmd_enable=!!enableHigh; dmd_invert=!!pixelsActiveLow;
    dmd_out(oe,!dmd_enable); pinMode(oe,OUTPUT);
    pinMode(a,OUTPUT); pinMode(b,OUTPUT); pinMode(latch,OUTPUT); dmd_out(latch,LOW);
    pinMode(SS,OUTPUT); digitalWrite(SS,HIGH); pinMode(MOSI,OUTPUT); pinMode(SCK,OUTPUT);
    SPCR=_BV(SPE)|_BV(MSTR); SPSR=_BV(SPI2X); // mode zero, fosc/2
    dmd_row=0; dmd_ok=1; DMD_clear(); return 1;
}
void DMD_clear(void) {
    uint8_t saved=SREG; cli();
    for (uint8_t i=0;i<64;i++) dmd_pixels[i]=0;
    SREG=saved;
}
void DMD_pixel(uint8_t x,uint8_t y,uint8_t on) {
    if (x>=32 || y>=16) return;
    uint8_t saved=SREG; cli();
    uint8_t index=y*4+x/8; uint8_t mask=0x80>>(x&7);
    if (on) dmd_pixels[index]|=mask; else dmd_pixels[index]&=~mask;
    SREG=saved;
}
static const uint8_t dmd_font[180]={
    126,9,9,9,126, /* A */
    127,73,73,73,54, /* B */
    62,65,65,65,65, /* C */
    127,65,65,65,62, /* D */
    127,73,73,73,65, /* E */
    127,9,9,9,1, /* F */
    62,65,73,73,58, /* G */
    127,8,8,8,127, /* H */
    65,65,127,65,65, /* I */
    32,64,65,63,1, /* J */
    127,8,20,34,65, /* K */
    127,64,64,64,64, /* L */
    127,2,12,2,127, /* M */
    127,6,8,48,127, /* N */
    62,65,65,65,62, /* O */
    127,9,9,9,6, /* P */
    62,65,81,33,94, /* Q */
    127,9,25,41,70, /* R */
    70,73,73,73,49, /* S */
    1,1,127,1,1, /* T */
    63,64,64,64,63, /* U */
    31,32,64,32,31, /* V */
    127,32,24,32,127, /* W */
    99,20,8,20,99, /* X */
    3,4,120,4,3, /* Y */
    97,81,73,69,67, /* Z */
    62,81,73,69,62, /* 0 */
    0,66,127,64,0, /* 1 */
    66,97,81,73,70, /* 2 */
    65,73,73,73,54, /* 3 */
    24,20,18,127,16, /* 4 */
    79,73,73,73,49, /* 5 */
    62,73,73,73,48, /* 6 */
    1,113,9,5,3, /* 7 */
    54,73,73,73,54, /* 8 */
    6,73,73,73,62, /* 9 */
};
void DMD_text(int x,int y,const char *text) {
    while (*text && x<32) {
        uint8_t ch=*text++, index=255;
        if (ch>='a' && ch<='z') ch-='a'-'A';
        if (ch>='A' && ch<='Z') index=ch-'A';
        else if (ch>='0' && ch<='9') index=26+ch-'0';
        for (uint8_t col=0;col<6;col++) {
            uint8_t bits=0; if (col<5 && index!=255) bits=dmd_font[index*5+col];
            for (uint8_t row=0;row<7;row++) {
                int px=x+col, py=y+row;
                if (px>=0 && px<32 && py>=0 && py<16) DMD_pixel(px,py,(bits>>row)&1);
            }
        }
        x+=6;
    }
}
static int dmd_shift(uint8_t value) {
    SPDR=dmd_invert?~value:value; uint16_t timeout=1024;
    while (!(SPSR&_BV(SPIF))) { if (--timeout==0) return 0; }
    return 1;
}
void DMD_scan(void) {
    if (!dmd_ok) return;
    dmd_out(dmd_oe,!dmd_enable);
    for (uint8_t col=0;col<4;col++) {
        for (uint8_t bank=4;bank>0;bank--) {
            if (!dmd_shift(dmd_pixels[(dmd_row+(bank-1)*4)*4+col])) return;
        }
    }
    dmd_out(dmd_a,dmd_row&1); dmd_out(dmd_b,(dmd_row>>1)&1);
    dmd_out(dmd_latch,HIGH); dmd_out(dmd_latch,LOW);
    dmd_out(dmd_oe,dmd_enable);
    dmd_row=(dmd_row+1)&3;
}
void DMD_blank(void) { if (dmd_ok) dmd_out(dmd_oe,!dmd_enable); }
ISR(TIMER2_COMPA_vect) { DMD_scan(); }
int DMD_autoRefresh(void) {
    if (!dmd_ok) return 0;
    uint8_t saved=SREG; cli();
    TCCR2A=_BV(WGM21); TCCR2B=_BV(CS22)|_BV(CS21)|_BV(CS20);
    OCR2A=31; TCNT2=0; TIFR2=_BV(OCF2A); TIMSK2=_BV(OCIE2A);
    dmd_auto=1; SREG=saved; return 1;
}
void DMD_stopRefresh(void) {
    uint8_t saved=SREG; cli(); TIMSK2&=~_BV(OCIE2A); dmd_auto=0; DMD_blank(); SREG=saved;
}
#endif
#ifdef DRAGON_MAX7219_H
static uint8_t mx_data,mx_clock,mx_latch,mx_ok;
static void mx_send(uint8_t reg,uint8_t data) {
    if (!mx_ok) return;
    digitalWrite(mx_latch,LOW); shiftOut(mx_data,mx_clock,MSBFIRST,reg); shiftOut(mx_data,mx_clock,MSBFIRST,data); digitalWrite(mx_latch,HIGH);
}
int MAX7219_begin(uint8_t data,uint8_t clock,uint8_t latch) {
    if (data>19 || clock>19 || latch>19 || data==clock || data==latch || clock==latch) return 0;
    mx_data=data; mx_clock=clock; mx_latch=latch;
    pinMode(data,OUTPUT); pinMode(clock,OUTPUT); pinMode(latch,OUTPUT); digitalWrite(latch,HIGH); digitalWrite(clock,LOW);
    mx_ok=1; mx_send(12,0); mx_send(15,0); mx_send(9,0); mx_send(11,7); mx_send(10,1); MAX7219_clear(); mx_send(12,1); return 1;
}
void MAX7219_row(uint8_t row,uint8_t bits) { if (row<8) mx_send(row+1,bits); }
void MAX7219_clear(void) { for (uint8_t i=0;i<8;i++) MAX7219_row(i,0); }
void MAX7219_intensity(uint8_t value) { if (value<=15) mx_send(10,value); }
void MAX7219_enable(uint8_t enabled) { mx_send(12,!!enabled); }
#endif
#ifdef DRAGON_LCD_H
static uint8_t lcd_rs,lcd_en,lcd_pins[4],lcd_cols,lcd_rows,lcd_ok;
static void lcd_nibble(uint8_t n) {
    for (uint8_t i=0;i<4;i++) digitalWrite(lcd_pins[i],(n>>i)&1);
    digitalWrite(lcd_en,HIGH); delayMicroseconds(2); digitalWrite(lcd_en,LOW); delayMicroseconds(60);
}
static void lcd_byte(uint8_t data,uint8_t rs) { if (!lcd_ok) return; digitalWrite(lcd_rs,rs); lcd_nibble(data>>4); lcd_nibble(data&15); }
int LCD_begin(uint8_t rs,uint8_t en,uint8_t d4,uint8_t d5,uint8_t d6,uint8_t d7,uint8_t columns,uint8_t rows) {
    uint8_t pins[6]={rs,en,d4,d5,d6,d7};
    if (!columns || columns>40 || !(rows==1 || rows==2 || rows==4) || (rows==4 && columns>20)) return 0;
    for (uint8_t i=0;i<6;i++) { if (pins[i]>19) return 0; for (uint8_t j=0;j<i;j++) if (pins[i]==pins[j]) return 0; }
    lcd_rs=rs; lcd_en=en; lcd_cols=columns; lcd_rows=rows;
    for (uint8_t i=0;i<4;i++) lcd_pins[i]=pins[i+2];
    for (uint8_t i=0;i<6;i++) { digitalWrite(pins[i],LOW); pinMode(pins[i],OUTPUT); }
    lcd_ok=1; delay(50); lcd_nibble(3); delay(5); lcd_nibble(3); delay(1); lcd_nibble(3); lcd_nibble(2);
    lcd_byte(rows==1?0x20:0x28,0); lcd_byte(8,0); LCD_clear(); lcd_byte(6,0); lcd_byte(12,0); return 1;
}
void LCD_clear(void) { if (lcd_ok) { lcd_byte(1,0); delay(2); } }
void LCD_home(void) { if (lcd_ok) { lcd_byte(2,0); delay(2); } }
void LCD_cursor(uint8_t column,uint8_t row) {
    if (!lcd_ok || column>=lcd_cols || row>=lcd_rows) return;
    uint8_t base=0; if (row&1) base=0x40; if (row&2) base+=lcd_cols; lcd_byte(0x80+base+column,0);
}
void LCD_write(uint8_t value) { lcd_byte(value,1); }
void LCD_print(const char *text) { while (*text) LCD_write(*text++); }
void LCD_display(uint8_t enabled) { lcd_byte(enabled?12:8,0); }
#endif
#ifdef DRAGON_SD_H
static uint8_t sd_buf[512], sd_cs, sd_ok, sd_hc, sd_valid;
static int sd_x(uint8_t value) { return SPI_transfer(value); }
static void sd_release(void) { digitalWrite(sd_cs,HIGH); sd_x(255); }
static int sd_ready(unsigned long timeout) {
    unsigned long start=millis();
    do { int b=sd_x(255); if (b<0) return 0; if (b==255) return 1; } while (millis()-start<timeout);
    return 0;
}
static int sd_cmd(uint8_t cmd,uint32_t arg,uint8_t crc) {
    digitalWrite(sd_cs,LOW);
    if (!sd_ready(500)) return -1;
    if (sd_x(0x40|cmd)<0 || sd_x(arg>>24)<0 || sd_x(arg>>16)<0 || sd_x(arg>>8)<0 || sd_x(arg)<0 || sd_x(crc)<0) return -1;
    for (uint8_t i=0;i<10;i++) {
        int r=sd_x(255); if (r<0) return -1; if (!(r&128)) return r;
    }
    return -1;
}
static int sd_simple(uint8_t cmd,uint32_t arg,uint8_t crc) { int r=sd_cmd(cmd,arg,crc); sd_release(); return r; }
int SD_begin(uint8_t cs) {
    sd_ok=0; sd_valid=0; sd_hc=0;
    if (cs>19 || cs==MOSI || cs==MISO || cs==SCK) return 0;
    sd_cs=cs; digitalWrite(cs,HIGH); pinMode(cs,OUTPUT);
    SPI_begin(); SPI_configure(0,MSBFIRST,3); // 125 kHz at 16 MHz
    for (uint8_t i=0;i<10;i++) if (sd_x(255)<0) return 0;
    unsigned long start=millis();
    while (sd_simple(0,0,0x95)!=1) { if (millis()-start>1500) return 0; }
    if (sd_cmd(8,0x1aa,0x87)!=1) { sd_release(); return 0; }
    int a=sd_x(255),b=sd_x(255),c=sd_x(255),d=sd_x(255); sd_release();
    if (a!=0 || b!=0 || c!=1 || d!=0xaa) return 0;
    start=millis();
    while (1) {
        int r=sd_simple(55,0,1); if (r!=1 && r!=0) return 0;
        r=sd_simple(41,0x40000000UL,1);
        if (r==0) break;
        if (r!=1 || millis()-start>2000) return 0;
    }
    if (sd_cmd(58,0,1)!=0) { sd_release(); return 0; }
    a=sd_x(255); b=sd_x(255); c=sd_x(255); d=sd_x(255); sd_release();
    if (a<0 || b<0 || c<0 || d<0 || !(a&128) || !(b&0x30)) return 0;
    sd_hc=(a&64)!=0;
    if (!sd_hc && sd_simple(16,512,1)!=0) return 0;
    SPI_configure(0,MSBFIRST,0); sd_ok=1; return 1;
}
static uint16_t sd_crc(uint16_t crc,uint8_t b) {
    crc^=(uint16_t)b<<8;
    for (uint8_t i=0;i<8;i++) { if (crc&0x8000) crc=(crc<<1)^0x1021; else crc<<=1; }
    return crc;
}
int SD_readBlock(uint32_t sector) {
    sd_valid=0;
    if (!sd_ok || (!sd_hc && sector>0x7fffffUL)) return 0;
    if (sd_cmd(17,sd_hc?sector:sector*512UL,1)!=0) { sd_release(); return 0; }
    unsigned long start=millis(); int r;
    do { r=sd_x(255); } while (r==255 && millis()-start<300);
    if (r!=0xfe) { sd_release(); return 0; }
    uint16_t crc=0;
    for (uint16_t i=0;i<512;i++) {
        r=sd_x(255); if (r<0) { sd_release(); return 0; }
        sd_buf[i]=r; crc=sd_crc(crc,r);
    }
    int hi=sd_x(255),lo=sd_x(255); sd_release();
    if (hi<0 || lo<0 || crc!=(((uint16_t)hi<<8)|lo)) return 0;
    sd_valid=1; return 1;
}
int SD_writeBlock(uint32_t sector) {
    if (!sd_ok || !sd_valid || (!sd_hc && sector>0x7fffffUL)) return 0;
    if (sd_cmd(24,sd_hc?sector:sector*512UL,1)!=0) { sd_release(); return 0; }
    if (sd_x(255)<0 || sd_x(0xfe)<0) { sd_release(); return 0; }
    uint16_t crc=0;
    for (uint16_t i=0;i<512;i++) { crc=sd_crc(crc,sd_buf[i]); if (sd_x(sd_buf[i])<0) { sd_release(); return 0; } }
    if (sd_x(crc>>8)<0 || sd_x(crc)<0) { sd_release(); return 0; }
    int r=sd_x(255);
    if (r<0 || (r&31)!=5 || !sd_ready(1000)) { sd_release(); return 0; }
    sd_release(); return 1;
}
int SD_get(uint16_t index) { if (!sd_valid || index>=512) return -1; return sd_buf[index]; }
int SD_set(uint16_t index,uint8_t value) { if (!sd_valid || index>=512) return 0; sd_buf[index]=value; return 1; }
uint8_t SD_highCapacity(void) { return sd_ok && sd_hc; }
#endif
#ifdef DRAGON_DS3231_H
static uint8_t rtc_values[7], rtc_valid;
static int rtc_bcd(uint8_t n) { if ((n&15)>9 || (n>>4)>9) return -1; return (n>>4)*10+(n&15); }
static uint8_t rtc_bin(uint8_t n) { return (n/10)*16+(n%10); }
static int rtc_date(uint8_t year,uint8_t month,uint8_t day) {
    if (year>99 || month<1 || month>12 || day<1) return 0;
    uint8_t limit=31;
    if (month==4 || month==6 || month==9 || month==11) limit=30;
    else if (month==2) limit=(year%4==0)?29:28;
    return day<=limit;
}
static int rtc_reg(uint8_t reg) {
    Wire_beginTransmission(0x68); Wire_write(reg); if (Wire_endTransmission()) return -1;
    if (Wire_requestFrom(0x68,1)!=1) return -1; return Wire_read();
}
int RTC_read(void) {
    rtc_valid=0;
    Wire_beginTransmission(0x68); Wire_write(0); if (Wire_endTransmission()) return 0;
    if (Wire_requestFrom(0x68,7)!=7) return 0;
    for (uint8_t i=0;i<7;i++) { int v=Wire_read(); if (v<0) return 0; rtc_values[i]=v; }
    if ((rtc_values[2]&0x40) || (rtc_values[5]&0x80)) return 0;
    for (uint8_t i=0;i<7;i++) { int v=rtc_bcd(rtc_values[i]); if (v<0) return 0; rtc_values[i]=v; }
    if (rtc_values[0]>59 || rtc_values[1]>59 || rtc_values[2]>23 || rtc_values[3]<1 || rtc_values[3]>7 || !rtc_date(rtc_values[6],rtc_values[5],rtc_values[4])) return 0;
    rtc_valid=1; return 1;
}
int RTC_set(uint8_t year,uint8_t month,uint8_t day,uint8_t weekday,uint8_t hour,uint8_t minute,uint8_t second) {
    rtc_valid=0;
    if (!rtc_date(year,month,day) || weekday<1 || weekday>7 || hour>23 || minute>59 || second>59) return 0;
    Wire_beginTransmission(0x68); Wire_write(0);
    Wire_write(rtc_bin(second)); Wire_write(rtc_bin(minute)); Wire_write(rtc_bin(hour)); Wire_write(weekday); Wire_write(rtc_bin(day)); Wire_write(rtc_bin(month)); Wire_write(rtc_bin(year));
    if (Wire_endTransmission()) return 0;
    int status=rtc_reg(0x0f); if (status<0) return 0;
    Wire_beginTransmission(0x68); Wire_write(0x0f); Wire_write(status&0x7f); return Wire_endTransmission()==0;
}
int RTC_year(void) { return rtc_valid?2000+rtc_values[6]:-1; }
int RTC_month(void) { return rtc_valid?rtc_values[5]:-1; }
int RTC_day(void) { return rtc_valid?rtc_values[4]:-1; }
int RTC_weekday(void) { return rtc_valid?rtc_values[3]:-1; }
int RTC_hour(void) { return rtc_valid?rtc_values[2]:-1; }
int RTC_minute(void) { return rtc_valid?rtc_values[1]:-1; }
int RTC_second(void) { return rtc_valid?rtc_values[0]:-1; }
int RTC_lostPower(void) { int status=rtc_reg(0x0f); return status<0?-1:!!(status&0x80); }
#endif
