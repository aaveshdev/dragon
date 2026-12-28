#ifdef DRAGON_SENSORS_H
static uint8_t bh_addr,sht_addr,mpu_addr;
static int16_t mpu_values[7];
static long sht_t,sht_h;
static uint8_t hc_trig,hc_echo,hc_ok;
static int sensor_write(uint8_t addr,uint8_t a,uint8_t b,uint8_t count) {
    Wire_beginTransmission(addr);Wire_write(a);if (count==2) Wire_write(b);
    return Wire_endTransmission()==0;
}
int BH1750_begin(uint8_t addr) {
    bh_addr=0;if (addr!=0x23 && addr!=0x5c) return 0;
    if (!sensor_write(addr,1,0,1) || !sensor_write(addr,0x10,0,1)) return 0;
    bh_addr=addr;delay(180);return 1;
}
long BH1750_lux(void) {
    if (!bh_addr || Wire_requestFrom(bh_addr,2)!=2) return -1;
    uint16_t v=(uint16_t)Wire_read()<<8;v|=Wire_read();return (long)v*5/6;
}
static uint8_t sht_crc(uint8_t a,uint8_t b) {
    uint8_t crc=255;
    crc^=a;for (uint8_t i=0;i<8;i++) crc=crc&128?(crc<<1)^0x31:crc<<1;
    crc^=b;for (uint8_t j=0;j<8;j++) crc=crc&128?(crc<<1)^0x31:crc<<1;
    return crc;
}
int SHT31_begin(uint8_t addr) {
    sht_addr=0;if (addr!=0x44 && addr!=0x45) return 0;
    if (!sensor_write(addr,0x30,0xa2,2)) return 0;
    delay(2);sht_addr=addr;return 1;
}
int SHT31_read(void) {
    if (!sht_addr || !sensor_write(sht_addr,0x24,0,2)) return 0;
    delay(16);if (Wire_requestFrom(sht_addr,6)!=6) return 0;
    uint8_t a=Wire_read(),b=Wire_read(),c=Wire_read(),d=Wire_read(),e=Wire_read(),f=Wire_read();
    if (sht_crc(a,b)!=c || sht_crc(d,e)!=f) return 0;
    uint16_t t=((uint16_t)a<<8)|b,h=((uint16_t)d<<8)|e;
    sht_t=(long)((uint32_t)t*17500UL/65535UL)-4500L;
    sht_h=(long)((uint32_t)h*10000UL/65535UL);return 1;
}
long SHT31_temperature(void) {return sht_t;}
long SHT31_humidity(void) {return sht_h;}
static int mpu_register(uint8_t addr,uint8_t reg) {
    Wire_beginTransmission(addr);Wire_write(reg);
    return Wire_endTransmissionStop(0)==0;
}
int MPU6050_begin(uint8_t addr) {
    mpu_addr=0;if (addr!=0x68 && addr!=0x69) return 0;
    if (!mpu_register(addr,0x75) || Wire_requestFrom(addr,1)!=1 || Wire_read()!=0x68) return 0;
    if (!sensor_write(addr,0x6b,0,2) || !sensor_write(addr,0x1b,0,2) || !sensor_write(addr,0x1c,0,2)) return 0;
    delay(100);mpu_addr=addr;return 1;
}
int MPU6050_read(void) {
    if (!mpu_addr || !mpu_register(mpu_addr,0x3b) || Wire_requestFrom(mpu_addr,14)!=14) return 0;
    for (uint8_t i=0;i<7;i++) {
        uint16_t hi=Wire_read();mpu_values[i]=(int16_t)((hi<<8)|Wire_read());
    }
    return 1;
}
int MPU6050_axis(uint8_t axis) {return axis<7?mpu_values[axis]:0;}
int HCSR04_begin(uint8_t trigger,uint8_t echo) {
    hc_ok=0;if (trigger==echo || trigger>19 || echo>19) return 0;
    hc_trig=trigger;hc_echo=echo;pinMode(trigger,OUTPUT);digitalWrite(trigger,LOW);pinMode(echo,INPUT);hc_ok=1;return 1;
}
long HCSR04_mm(void) {
    if (!hc_ok) return -1;
    digitalWrite(hc_trig,LOW);delayMicroseconds(2);digitalWrite(hc_trig,HIGH);delayMicroseconds(10);digitalWrite(hc_trig,LOW);
    unsigned long us=pulseIn(hc_echo,HIGH,30000);
    return us?(long)(us*343UL/2000UL):-1;
}
#endif
#ifdef DRAGON_OLED_H
static uint8_t oled_addr,oled_page,oled_col;
static int oled_command(uint8_t a) {
    Wire_beginTransmission(oled_addr);Wire_write(0);Wire_write(a);return Wire_endTransmission()==0;
}
int OLED_begin(uint8_t addr) {
    oled_addr=0;if (addr!=0x3c && addr!=0x3d) return 0;
    oled_addr=addr;
    const uint8_t initcmd[]={0xae,0xd5,0x80,0xa8,0x3f,0xd3,0,0x40,0x8d,0x14,0x20,2,0xa1,0xc8,0xda,0x12,0x81,0x7f,0xd9,0xf1,0xdb,0x40,0xa4,0xa6,0xaf};
    for (uint8_t i=0;i<25;i++) if (!oled_command(initcmd[i])) {oled_addr=0;return 0;}
    return OLED_clear();
}
int OLED_cursor(uint8_t page,uint8_t col) {
    if (!oled_addr || page>7 || col>127) return 0;
    if (!oled_command(0xb0|page) || !oled_command(col&15) || !oled_command(0x10|(col>>4))) return 0;
    oled_page=page;oled_col=col;return 1;
}
int OLED_column(uint8_t value) {
    if (!oled_addr || oled_col>=128) return 0;
    Wire_beginTransmission(oled_addr);Wire_write(0x40);Wire_write(value);
    if (Wire_endTransmission()!=0) return 0;
    oled_col++;return 1;
}
int OLED_clear(void) {
    if (!oled_addr) return 0;
    for (uint8_t p=0;p<8;p++) {
        if (!OLED_cursor(p,0)) return 0;
        for (uint8_t c=0;c<8;c++) {
            Wire_beginTransmission(oled_addr);Wire_write(0x40);
            for (uint8_t i=0;i<16;i++) Wire_write(0);
            if (Wire_endTransmission()!=0) return 0;
        }
    }
    return OLED_cursor(0,0);
}
/* 5-column font; small static table. */
static const uint8_t oled_font[180]={
  62,81,73,69,62, 0,66,127,64,0, 66,97,81,73,70, 33,65,69,75,49, 24,20,18,127,16,
  39,69,69,69,57, 60,74,73,73,48, 1,113,9,5,3, 54,73,73,73,54, 6,73,73,41,30,
  126,17,17,17,126, 127,73,73,73,54, 62,65,65,65,34, 127,65,65,34,28,
  127,73,73,73,65, 127,9,9,9,1, 62,65,73,73,122, 127,8,8,8,127,
  0,65,127,65,0, 32,64,65,63,1, 127,8,20,34,65, 127,64,64,64,64,
  127,2,12,2,127, 127,4,8,16,127, 62,65,65,65,62, 127,9,9,9,6,
  62,65,81,33,94, 127,9,25,41,70, 70,73,73,73,49, 1,1,127,1,1,
  63,64,64,64,63, 31,32,64,32,31, 63,64,56,64,63, 99,20,8,20,99,
  7,8,112,8,7, 97,81,73,69,67
};
int OLED_print(const char *text) {
    while (*text) {
        uint8_t c=*text++,id=255;
        if (c>='a' && c<='z') c-=32;
        if (c>='0' && c<='9') id=c-'0';
        if (c>='A' && c<='Z') id=c-'A'+10;
        if (oled_col>122) {if (oled_page==7 || !OLED_cursor(oled_page+1,0)) return 0;}
        for (uint8_t i=0;i<5;i++) if (!OLED_column(id==255?0:oled_font[(uint16_t)id*5+i])) return 0;
        if (!OLED_column(0)) return 0;
    }
    return 1;
}
int OLED_on(uint8_t on) {return oled_addr && oled_command(on?0xaf:0xae);}
#endif
#ifdef DRAGON_MOTOR_H
static uint8_t motor_en,motor_a,motor_b,motor_ok;
static uint8_t step_pins[4],step_phase,step_ok;
static int motor_pwm(uint8_t p) {return p==3 || p==5 || p==6 || p==9 || p==10 || p==11;}
int Motor_begin(uint8_t en,uint8_t a,uint8_t b) {
    Motor_stop();motor_ok=0;
    if (!motor_pwm(en) || a>19 || b>19 || en==a || en==b || a==b) return 0;
#ifdef DRAGON_SERVO_H
    if (en==9 || en==10) return 0;
#endif
#ifdef DRAGON_DMD_H
    if (en==3 || en==11) return 0;
#endif
    motor_en=en;motor_a=a;motor_b=b;
    pinMode(en,OUTPUT);pinMode(a,OUTPUT);pinMode(b,OUTPUT);
    motor_ok=1;Motor_stop();return 1;
}
void Motor_stop(void) {
    if (!motor_ok) return;
    analogWrite(motor_en,0);digitalWrite(motor_a,LOW);digitalWrite(motor_b,LOW);
}
int Motor_speed(int speed) {
    if (!motor_ok || speed< -255 || speed>255) return 0;
    Motor_stop();if (!speed) return 1;
    delayMicroseconds(10);digitalWrite(motor_a,speed>0);digitalWrite(motor_b,speed<0);
    analogWrite(motor_en,speed<0?-speed:speed);return 1;
}
int Stepper_begin(uint8_t a,uint8_t b,uint8_t c,uint8_t d) {
    Stepper_release();step_ok=0;
    if (a>19 || b>19 || c>19 || d>19 || a==b || a==c || a==d || b==c || b==d || c==d) return 0;
    step_pins[0]=a;step_pins[1]=b;step_pins[2]=c;step_pins[3]=d;
    for (uint8_t i=0;i<4;i++) pinMode(step_pins[i],OUTPUT);
    step_ok=1;step_phase=0;Stepper_release();return 1;
}
int Stepper_step(int steps,uint16_t interval_ms) {
    if (!step_ok || !interval_ms || steps==(-32767-1)) return 0;
    uint8_t forward=steps>=0;
    uint16_t n=forward?steps:-steps;
    while (n--) {
        step_phase=(step_phase+(forward?1:3))&3;
        for (uint8_t i=0;i<4;i++) digitalWrite(step_pins[i],i==step_phase || i==((step_phase+1)&3));
        delay(interval_ms);
    }
    return 1;
}
void Stepper_release(void) {if (step_ok) for (uint8_t i=0;i<4;i++) digitalWrite(step_pins[i],LOW);}
#endif
