#ifndef DRAGON_SPI_H
#define DRAGON_SPI_H
#include <Arduino.h>
void SPI_begin(void);
void SPI_end(void);
void SPI_configure(uint8_t mode, uint8_t bitOrder, uint8_t divisorCode);
int SPI_transfer(uint8_t value);
#ifdef __cplusplus
class SPIClass {
public:
    void begin() { SPI_begin(); }
    void end() { SPI_end(); }
    int transfer(uint8_t value) { return SPI_transfer(value); }
    void configure(uint8_t mode, uint8_t order, uint8_t divisor) { SPI_configure(mode,order,divisor); }
};
static SPIClass SPI;
#endif
#endif
