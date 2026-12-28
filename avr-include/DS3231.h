#ifndef DRAGON_DS3231_H
#define DRAGON_DS3231_H
#include <Wire.h>
/* 24-hour mode, 2000-2099. read() validates calendar; oscillator-stop flag exposed. */
int RTC_read(void);
int RTC_set(uint8_t year,uint8_t month,uint8_t day,uint8_t weekday,uint8_t hour,uint8_t minute,uint8_t second);
int RTC_year(void);
int RTC_month(void);
int RTC_day(void);
int RTC_weekday(void);
int RTC_hour(void);
int RTC_minute(void);
int RTC_second(void);
int RTC_lostPower(void);
#endif
