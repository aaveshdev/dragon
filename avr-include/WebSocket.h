#ifndef DRAGON_WS_H
#define DRAGON_WS_H
#include <NetTransport.h>
/* Plain RFC6455 server subset. One client, binary or ASCII text, FIN frames <=125.
   No TLS, subprotocol, extensions, fragmentation or arbitrary UTF-8 text. */
int WS_begin(uint16_t port);
int WS_poll(void); /* 2 upgraded, 1 message, 0 idle, -1 closed/error */
int WS_read(uint8_t index);
uint8_t WS_length(void);
uint8_t WS_opcode(void);
int WS_sendText(const char *text);
int WS_set(uint8_t index,uint8_t value);
int WS_sendBinary(uint8_t size);
int WS_close(void);
#endif
