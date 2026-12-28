#include <stdint.h>
#include <avr/io.h>
#include <avr/interrupt.h>
#define DRAGON_DMD_H 1
#define DRAGON_EEPROM_H 1
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define SS 10
#define MOSI 11
#define SCK 13
static unsigned long ticks;
unsigned long millis(void) { return ticks++; }
void pinMode(uint8_t p,uint8_t mode) {}
void digitalWrite(uint8_t p,uint8_t v) { PORTD=p; PORTC=v; } // pin events for model
int DMD_begin(uint8_t,uint8_t,uint8_t,uint8_t,uint8_t,uint8_t);
void DMD_pixel(uint8_t,uint8_t,uint8_t);
void DMD_clear(void);
void DMD_scan(void);
void DMD_text(int,int,const char *);
int EEPROM_read(uint16_t);
int EEPROM_write(uint16_t,uint8_t);
int EEPROM_update(uint16_t,uint8_t);
int main(void) {
    if (DMD_begin(6,6,8,9,1,1) || !DMD_begin(6,7,8,9,1,1)) { PORTB=1; return 0; }
    DMD_pixel(0,0,1); DMD_pixel(1,4,1); DMD_pixel(2,8,1); DMD_pixel(3,12,1);
    DMD_pixel(255,0,1); DMD_pixel(0,255,1);
    DMD_scan(); DMD_scan(); DMD_scan(); DMD_scan();
    DMD_clear(); DMD_text(0,0,"A"); DMD_scan();
    if (EEPROM_read(1024)!=-1 || EEPROM_write(1024,7) || !EEPROM_write(42,99) || EEPROM_read(42)!=99 || !EEPROM_update(42,99) || !EEPROM_update(42,100) || EEPROM_read(42)!=100) { PORTB=2; return 0; }
    PORTB=0x42; return 0;
}
