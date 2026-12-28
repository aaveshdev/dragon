#ifndef DRAGON_LCD_H
#define DRAGON_LCD_H
#include <Arduino.h>
/* HD44780-compatible display in four-bit mode, RW tied to GND. */
int LCD_begin(uint8_t rs,uint8_t en,uint8_t d4,uint8_t d5,uint8_t d6,uint8_t d7,uint8_t columns,uint8_t rows);
void LCD_clear(void);
void LCD_home(void);
void LCD_cursor(uint8_t column,uint8_t row);
void LCD_write(uint8_t value);
void LCD_print(const char *text);
void LCD_display(uint8_t enabled);
#endif
