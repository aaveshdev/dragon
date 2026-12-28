#ifndef DRAGON_MAX7219_H
#define DRAGON_MAX7219_H
#include <Arduino.h>
/* One MAX7219 module with software three-wire serial, MSB first. */
int MAX7219_begin(uint8_t data,uint8_t clock,uint8_t latch);
void MAX7219_row(uint8_t row,uint8_t bits);
void MAX7219_clear(void);
void MAX7219_intensity(uint8_t value);
void MAX7219_enable(uint8_t enabled);
#endif
