#include <stdint.h>
#include <avr/io.h>
#define DRAGON_LCD_H 1
#define DRAGON_MAX7219_H 1
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define MSBFIRST 1
void pinMode(uint8_t p,uint8_t mode) {}
void digitalWrite(uint8_t p,uint8_t value) { PORTD=p; PORTC=value; }
void shiftOut(uint8_t data,uint8_t clock,uint8_t order,uint8_t value) {
    for (uint8_t i=0;i<8;i++) {
        digitalWrite(data,(value>>(7-i))&1); digitalWrite(clock,1); digitalWrite(clock,0);
    }
}
void delay(unsigned long ms) {}
void delayMicroseconds(unsigned int us) {}
int LCD_begin(uint8_t,uint8_t,uint8_t,uint8_t,uint8_t,uint8_t,uint8_t,uint8_t);
void LCD_cursor(uint8_t,uint8_t);
void LCD_write(uint8_t);
void LCD_display(uint8_t);
void LCD_clear(void);
void LCD_home(void);
int MAX7219_begin(uint8_t,uint8_t,uint8_t);
void MAX7219_row(uint8_t,uint8_t);
void MAX7219_clear(void);
void MAX7219_intensity(uint8_t);
void MAX7219_enable(uint8_t);
int main(void) {
    if (LCD_begin(1,1,2,3,4,5,16,2) || !LCD_begin(1,2,3,4,5,6,16,2)) { PORTB=1; return 0; }
    LCD_cursor(0,1); LCD_write('A'); LCD_display(0);
    if (MAX7219_begin(7,7,9) || !MAX7219_begin(7,8,9)) { PORTB=2; return 0; }
    MAX7219_row(2,0x81); MAX7219_intensity(15); MAX7219_enable(0); PORTB=0x42; return 0;
}
