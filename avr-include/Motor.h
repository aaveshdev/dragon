#ifndef DRAGON_MOTOR_H
#define DRAGON_MOTOR_H
#include <Arduino.h>
/* PWM enable, two direction pins; external H-bridge required. */
int Motor_begin(uint8_t enable,uint8_t in1,uint8_t in2);
int Motor_speed(int speed); /* -255..255 */
void Motor_stop(void);
/* Four-wire full-step sequence; external suitable current-limited driver required. */
int Stepper_begin(uint8_t a,uint8_t b,uint8_t c,uint8_t d);
int Stepper_step(int steps,uint16_t interval_ms);
void Stepper_release(void);
#endif
