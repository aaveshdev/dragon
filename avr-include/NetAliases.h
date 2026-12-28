#ifndef DRAGON_NET_ALIASES_H
#define DRAGON_NET_ALIASES_H
#ifdef __AVR__
#define DN_connect ESP_connect
#define DN_server ESP_server
#define DN_poll ESP_poll
#define DN_client ESP_client
#define DN_read ESP_read
#define DN_dropped ESP_dropped
#define DN_linkEpoch ESP_linkEpoch
#define DN_send ESP_send
#define DN_sendText ESP_sendText
#define DN_close ESP_close
#endif
#endif
