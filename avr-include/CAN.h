#ifndef DRAGON_CAN_H
#define DRAGON_CAN_H
#include <SPI.h>
/* MCP2515, 16 MHz crystal only, 125/250/500 kbit/s. External CAN transceiver required.
   mode: 0 normal, 1 loopback, 2 listen-only. Standard 11-bit data frames. */
int CAN_begin(uint8_t cs,uint16_t kbps,uint8_t mode);
int CAN_set(uint8_t index,uint8_t value);
int CAN_send(uint16_t id,uint8_t length);
int CAN_poll(void); /* 1 frame, 0 none, -1 error/unsupported */
uint16_t CAN_id(void);
uint8_t CAN_length(void);
int CAN_read(uint8_t index);
int CAN_errors(void);
#endif
