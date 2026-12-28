#ifndef DRAGON_SENSORS_H
#define DRAGON_SENSORS_H
#include <Wire.h>
/* I2C device helpers. All functions return 1/0 or -1 on error as documented. */
int BH1750_begin(uint8_t addr);
long BH1750_lux(void); /* integer lux; -1 on bus error */
int SHT31_begin(uint8_t addr);
int SHT31_read(void);
long SHT31_temperature(void); /* hundredths Celsius */
long SHT31_humidity(void); /* hundredths percent */
int MPU6050_begin(uint8_t addr);
int MPU6050_read(void);
int MPU6050_axis(uint8_t axis); /* raw signed 16-bit ax ay az temp gx gy gz */
int HCSR04_begin(uint8_t trigger,uint8_t echo);
long HCSR04_mm(void); /* -1 timeout */
#endif
