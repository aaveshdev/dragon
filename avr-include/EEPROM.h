#ifndef DRAGON_EEPROM_H
#define DRAGON_EEPROM_H
#include <Arduino.h>
int EEPROM_read(uint16_t address);
int EEPROM_write(uint16_t address,uint8_t value);
int EEPROM_update(uint16_t address,uint8_t value);
uint16_t EEPROM_length(void);
#ifdef __cplusplus
class EEPROMClass {
public:
    int read(uint16_t address) { return EEPROM_read(address); }
    int write(uint16_t address,uint8_t value) { return EEPROM_write(address,value); }
    int update(uint16_t address,uint8_t value) { return EEPROM_update(address,value); }
    uint16_t length() { return EEPROM_length(); }
};
static EEPROMClass EEPROM;
#endif
#endif
