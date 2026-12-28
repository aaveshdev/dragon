#ifndef DRAGON_NATIVE_BLE_H
#define DRAGON_NATIVE_BLE_H
#include <stdint.h>
/* Bluetooth LE host scan layer; HCI packet interface, not a controller.
   Callback send accepts command bytes (opcode, length, parameters),
   recv returns HCI event bytes (event code, length, parameters). No H4
   type prefix. Provider must own controller initialization and timing. */
int ble_hci_send(const uint8_t *p,uint16_t n);
int ble_hci_recv(uint8_t *p,uint16_t cap);
unsigned long millis(void);
int BLE_scanStart(uint16_t interval,uint16_t window,uint8_t active);
int BLE_scanStop(void);
int BLE_poll(void); /* 1: report; 0: idle; -1: invalid event/transport */
int BLE_addressByte(uint8_t i); /* on-wire little-endian order */
int BLE_addressType(void);
int BLE_eventType(void);
int BLE_rssi(void); /* 127: unavailable */
int BLE_dataLength(void);
int BLE_dataByte(uint8_t i);
#endif
