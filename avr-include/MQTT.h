#ifndef DRAGON_MQTT_H
#define DRAGON_MQTT_H
#include <NetTransport.h>
/* MQTT 3.1.1, single plain TCP connection, clean session, QoS 0 only.
   No credentials or TLS. 128-byte packet body cap; call poll frequently. */
int MQTT_connect(uint8_t id,const char *host,uint16_t port,const char *client_id);
int MQTT_publish(const char *topic,const char *message,uint8_t retain);
int MQTT_subscribe(const char *filter);
int MQTT_poll(void); /* 1 publication; 2 SUBACK; 0 no event; -1 disconnected/error */
int MQTT_topicByte(uint8_t index);
int MQTT_payloadByte(uint8_t index);
uint8_t MQTT_topicLength(void);
uint8_t MQTT_payloadLength(void);
int MQTT_disconnect(void);
#endif
