#ifndef DRAGON_WIRE_H
#define DRAGON_WIRE_H
#include <Arduino.h>
void Wire_begin(void);
int Wire_setClock(unsigned long frequency);
void Wire_beginTransmission(uint8_t address);
uint8_t Wire_write(uint8_t value);
uint8_t Wire_endTransmission(void);
uint8_t Wire_endTransmissionStop(uint8_t stop);
uint8_t Wire_requestFrom(uint8_t address, uint8_t count);
uint8_t Wire_requestFromStop(uint8_t address,uint8_t count,uint8_t stop);
int Wire_available(void);
int Wire_read(void);
#ifdef __cplusplus
class TwoWire {
public:
    void begin() { Wire_begin(); }
    int setClock(unsigned long frequency) { return Wire_setClock(frequency); }
    void beginTransmission(uint8_t address) { Wire_beginTransmission(address); }
    uint8_t write(uint8_t value) { return Wire_write(value); }
    uint8_t endTransmission() { return Wire_endTransmission(); }
    uint8_t endTransmissionStop(uint8_t stop) { return Wire_endTransmissionStop(stop); }
    uint8_t requestFrom(uint8_t address,uint8_t count) { return Wire_requestFrom(address,count); }
    uint8_t requestFromStop(uint8_t addr,uint8_t count,uint8_t stop) { return Wire_requestFromStop(addr,count,stop); }
    int available() { return Wire_available(); }
    int read() { return Wire_read(); }
};
static TwoWire Wire;
#endif
#endif
