#ifndef DRAGON_SERVO_H
#define DRAGON_SERVO_H
#include <Arduino.h>
uint8_t Servo_attach(uint8_t pin);
void Servo_write(uint8_t slot, int angle);
void Servo_writeMicroseconds(uint8_t slot, int micros);
void Servo_detach(uint8_t slot);
#ifdef __cplusplus
class Servo {
public:
    uint8_t slot;
    uint8_t attach(uint8_t pin) { if (slot) Servo_detach(slot); slot=Servo_attach(pin); return slot; }
    void write(int angle) { Servo_write(slot,angle); }
    void writeMicroseconds(int us) { Servo_writeMicroseconds(slot,us); }
    void detach() { Servo_detach(slot); slot=0; }
};
#endif
#endif
