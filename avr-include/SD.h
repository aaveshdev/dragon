#ifndef DRAGON_SD_H
#define DRAGON_SD_H
#include <SPI.h>
/* Raw 512-byte SD v2 card block driver, SPI mode. No filesystem.
   Write operations overwrite the specified sector; never use on valuable data. */
int SD_begin(uint8_t cs);
int SD_readBlock(uint32_t sector);
int SD_writeBlock(uint32_t sector);
int SD_get(uint16_t index);
int SD_set(uint16_t index,uint8_t value);
uint8_t SD_highCapacity(void);
#ifdef __cplusplus
class SDClass {
public:
    int begin(uint8_t cs) { return SD_begin(cs); }
    int readBlock(uint32_t sector) { return SD_readBlock(sector); }
    int writeBlock(uint32_t sector) { return SD_writeBlock(sector); }
    int get(uint16_t index) { return SD_get(index); }
    int set(uint16_t index,uint8_t value) { return SD_set(index,value); }
    uint8_t highCapacity() { return SD_highCapacity(); }
};
static SDClass SD;
#endif
#endif
