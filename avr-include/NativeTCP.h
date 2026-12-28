#ifndef DRAGON_NATIVE_TCP_H
#define DRAGON_NATIVE_TCP_H
#include <NetTransport.h>
/* One TCP connection; IPv4 packet interface. Link provider owns routing,
   ARP, network association and clocks. Addresses use network byte order as
   integers (e.g. 0xc0a80102). Callback send returns 1 on acceptance;
   recv returns packet length, zero when idle, negative on error. */
int net_link_send(const uint8_t *packet,uint16_t length);
int net_link_recv(uint8_t *packet,uint16_t capacity);
uint32_t net_random(void);
void TCP_config(uint32_t local_ip);
#endif
