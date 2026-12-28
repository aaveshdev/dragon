#include <stdint.h>
#include <avr/io.h>
#define DRAGON_SENSORS_H 1
#define DRAGON_OLED_H 1
#define DRAGON_MOTOR_H 1
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
static uint8_t tx[32],rx[14],tn,rn,rp,addr,ptr,fail,crc_bad;
static uint16_t oled_cmds,oled_data;
static uint8_t oled_last[6],oled_n;
static uint8_t levels[20],pwm[20];
void delay(unsigned long ms) {}
void delayMicroseconds(uint16_t us) {}
void pinMode(uint8_t p,uint8_t m) {}
void digitalWrite(uint8_t p,uint8_t v) {levels[p]=v;}
void analogWrite(uint8_t p,int v) {pwm[p]=v;}
unsigned long pulseIn(uint8_t p,uint8_t s,unsigned long to) {return p==11 && s==1 && to==30000?1000:0;}
void Wire_beginTransmission(uint8_t a) {addr=a;tn=0;}
uint8_t Wire_write(uint8_t v) {tx[tn++]=v;return 1;}
uint8_t Wire_endTransmissionStop(uint8_t s) {
    if (addr==0x3c) {
        if (tx[0]==0) oled_cmds++;
        else if (tx[0]==0x40) {oled_data+=tn-1;for (uint8_t i=1;i<tn;i++) oled_last[oled_n++%6]=tx[i];}
        else return 1;
    } else if (addr==0x68) ptr=tx[0];
    else if (addr!=0x23 && addr!=0x44) return 1;
    return 0;
}
uint8_t Wire_endTransmission(void) {return Wire_endTransmissionStop(1);}
uint8_t Wire_requestFrom(uint8_t a,uint8_t n) {
    rp=0;rn=n;
    if (a==0x23 && n==2) {rx[0]=0;rx[1]=120;}
    else if (a==0x44 && n==6) {
        /* independent Sensirion CRC values for 0x6666 and 0x8000 */
        rx[0]=0x66;rx[1]=0x66;rx[2]=0x93;rx[3]=0x80;rx[4]=0;rx[5]=crc_bad?0:0xa2;
    } else if (a==0x68 && n==1 && ptr==0x75) rx[0]=0x68;
    else if (a==0x68 && n==14 && ptr==0x3b) {for (uint8_t i=0;i<14;i++) rx[i]=0;rx[0]=0xff;rx[1]=0x80;rx[12]=0x12;rx[13]=0x34;}
    else return 0;
    return rn;
}
int Wire_read(void) {return rp<rn?rx[rp++]:-1;}
int BH1750_begin(uint8_t);
long BH1750_lux(void);
int SHT31_begin(uint8_t);
int SHT31_read(void);
long SHT31_temperature(void);
long SHT31_humidity(void);
int MPU6050_begin(uint8_t);
int MPU6050_read(void);
int MPU6050_axis(uint8_t);
int HCSR04_begin(uint8_t,uint8_t);
long HCSR04_mm(void);
int OLED_begin(uint8_t);
int OLED_clear(void);
int OLED_cursor(uint8_t,uint8_t);
int OLED_column(uint8_t);
int OLED_print(const char *);
int Motor_begin(uint8_t,uint8_t,uint8_t);
int Motor_speed(int);
void Motor_stop(void);
int Stepper_begin(uint8_t,uint8_t,uint8_t,uint8_t);
int Stepper_step(int,uint16_t);
void Stepper_release(void);
static void check(int ok,uint8_t n) {if (!ok && !fail) fail=n;}
int main(void) {
    check(!BH1750_begin(1) && BH1750_begin(0x23) && BH1750_lux()==100,1);
    check(SHT31_begin(0x44) && SHT31_read() && SHT31_temperature()==2500 && SHT31_humidity()==5000,2);
    crc_bad=1;check(!SHT31_read() && SHT31_temperature()==2500,3);
    check(MPU6050_begin(0x68) && MPU6050_read() && MPU6050_axis(0)==-128 && MPU6050_axis(6)==0x1234,4);
    check(HCSR04_begin(10,11) && HCSR04_mm()==171,5);
    check(OLED_begin(0x3c) && oled_cmds==52 && oled_data==1024,6);
    oled_n=0;check(OLED_print("A") && oled_data==1030 && oled_last[0]==126 && oled_last[1]==17 && oled_last[4]==126 && oled_last[5]==0,7);
    check(!OLED_cursor(8,0) && !OLED_cursor(0,128),8);
    check(!Motor_begin(2,4,7) && Motor_begin(3,4,7) && Motor_speed(-100) && pwm[3]==100 && levels[4]==0 && levels[7]==1,9);
    check(Motor_speed(200) && pwm[3]==200 && levels[4]==1 && levels[7]==0 && !Motor_speed(256),10);
    Motor_stop();check(pwm[3]==0 && levels[4]==0 && levels[7]==0,11);
    check(Stepper_begin(5,6,8,9) && Stepper_step(1,2) && levels[5]==0 && levels[6]==1 && levels[8]==1 && levels[9]==0,12);
    Stepper_release();check(!levels[5] && !levels[6] && !levels[8] && !levels[9],13);
    PORTB=fail?fail:0x42;return 0;
}
