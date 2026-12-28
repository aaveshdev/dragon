#ifndef DRAGON_BT_SERIAL_H
#define DRAGON_BT_SERIAL_H
#define DRAGON_BUFFERED_SERIAL 1
#include <Arduino.h>
/* UART serial profile modules (HC-05/HC-06, HM-10 transparent UART).
   This is not an onboard Bluetooth radio stack. */
int Bluetooth_begin(unsigned long baud);
int Bluetooth_available(void);
int Bluetooth_read(void);
void Bluetooth_write(uint8_t value);
void Bluetooth_print(const char *text);
uint8_t Bluetooth_overflow(void);
#ifdef __cplusplus
class BluetoothSerial {
public:
    int begin(unsigned long baud) { return Bluetooth_begin(baud); }
    int available() { return Bluetooth_available(); }
    int read() { return Bluetooth_read(); }
    void write(uint8_t value) { Bluetooth_write(value); }
    void print(const char *text) { Bluetooth_print(text); }
    uint8_t overflow() { return Bluetooth_overflow(); }
};
static BluetoothSerial Bluetooth;
#endif
#endif
