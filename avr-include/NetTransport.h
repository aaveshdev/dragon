#ifndef DRAGON_NET_TRANSPORT_H
#define DRAGON_NET_TRANSPORT_H
#include <stdint.h>
#ifdef __AVR__
#include <ESP8266_AT.h>
#else
unsigned long millis(void);
int DN_connect(uint8_t id,const char *host,uint16_t port);
int DN_server(uint16_t port);
int DN_poll(void);
int DN_client(void);
int DN_read(void);
uint16_t DN_dropped(void);
uint16_t DN_linkEpoch(uint8_t id);
int DN_send(uint8_t id,const uint8_t *p,uint16_t n);
int DN_sendText(uint8_t id,const char *s);
int DN_close(uint8_t id);
#endif
#include <NetAliases.h>
#endif
