#include <stdint.h>
#include <avr/io.h>
#define DRAGON_FAT32_H 1
#define DRAGON_SD_H 1
#define MOSI 11
#define MISO 12
#define SCK 13
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define MSBFIRST 1
static unsigned long ticks;
unsigned long millis(void) {return ticks++;}
void pinMode(uint8_t p,uint8_t m) {}
void digitalWrite(uint8_t p,uint8_t v) {PORTB=v?1:0;}
void SPI_begin(void) {}
void SPI_configure(uint8_t m,uint8_t o,uint8_t s) {PORTC=s;}
int SPI_transfer(uint8_t v) {SPDR=v;return SPDR;}
int SD_begin(uint8_t);
int SD_readBlock(uint32_t);
int SD_writeBlock(uint32_t);
int SD_get(uint16_t);
int SD_set(uint16_t,uint8_t);
void FAT_close(void);
int FAT_mount(void);
int FAT_begin(uint8_t);
int FAT_open(const char *);
int FAT_create(const char *);
int FAT_append(uint8_t);
uint32_t FAT_size(void);
uint32_t FAT_position(void);
int FAT_seek(uint32_t);
int FAT_read(void);
int FAT_overwrite(uint8_t);
int FAT_error(void);
int main(void) {
    uint8_t fail=0;
    if (!FAT_begin(10)) fail=1;
    else if (!FAT_open("/DIR/LOG.TXT") || FAT_size()!=515UL) fail=2;
    else if (FAT_read()!=65 || !FAT_seek(511) || FAT_read()!=90 || FAT_read()!=120 || FAT_read()!=121) fail=3;
    else if (FAT_position()!=514 || !FAT_overwrite(33) || FAT_read()!=-1 || FAT_error()) fail=4;
    else if (!FAT_seek(514) || FAT_read()!=33 || FAT_seek(516)) fail=5;
    else if (FAT_open("DIR/MISSING.TXT") || FAT_open("DIR/TOOLONGNAME.TXT")) fail=6;
    else if (!FAT_open("EMPTY.TXT") || FAT_size()!=0 || FAT_read()!=-1 || FAT_overwrite(1)) fail=7;
    else if (!FAT_open("READONLY.BIN") || FAT_overwrite(1) || FAT_read()!=65) fail=8;
    else if (!FAT_open("BROKEN.TXT") || !FAT_seek(512) || FAT_read()!=-1 || !FAT_error()) fail=9;
    else if (!FAT_create("/DIR/NEW.TXT") || !FAT_append(65) || !FAT_append(66) || FAT_size()!=2 || !FAT_seek(0) || FAT_read()!=65 || FAT_read()!=66) fail=10;
    else if (FAT_create("/DIR/NEW.TXT") || !FAT_open("/DIR/NEW.TXT") || FAT_size()!=2 || FAT_read()!=65) fail=11;
    else if (!FAT_open("FULL.TXT") || FAT_size()!=512 || !FAT_append(88) || FAT_size()!=513 || !FAT_seek(511) || FAT_read()!=90 || FAT_read()!=88) fail=12;
    else if (!FAT_mount() || !FAT_open("FULL.TXT") || !FAT_seek(512) || FAT_read()!=88 || FAT_size()!=513) fail=13;
    PORTD=fail?fail:0x42;return 0;
}
