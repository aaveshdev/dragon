#include <stdint.h>
#include <avr/io.h>
#define DRAGON_SD_H 1
#define MOSI 11
#define MISO 12
#define SCK 13
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define MSBFIRST 1
static unsigned long ticks;
unsigned long millis(void) { return ticks++; }
void pinMode(uint8_t p,uint8_t mode) {}
void digitalWrite(uint8_t p,uint8_t v) { PORTB=v?1:0; }
void SPI_begin(void) {}
void SPI_configure(uint8_t mode,uint8_t order,uint8_t speed) { PORTC=speed; }
int SPI_transfer(uint8_t value) { SPDR=value; return SPDR; }
int SD_begin(uint8_t cs);
int SD_readBlock(uint32_t sector);
int SD_writeBlock(uint32_t sector);
int SD_get(uint16_t index);
int SD_set(uint16_t index,uint8_t value);
uint8_t SD_highCapacity(void);
int main(void) {
    uint8_t fail=0;
    if (!SD_begin(10) || !SD_highCapacity()) fail=1;
    else if (SD_get(0)!=-1 || SD_set(0,1)) fail=2;
    else if (!SD_readBlock(7) || SD_get(17)!=17 || SD_get(511)!=255 || SD_get(512)!=-1) fail=3;
    else if (!SD_set(17,99) || SD_set(512,99) || !SD_writeBlock(8)) fail=4;
    else if (SD_readBlock(9) || SD_get(17)!=-1 || SD_writeBlock(8)) fail=5;
    PORTD=fail?fail:0x42; return 0;
}
