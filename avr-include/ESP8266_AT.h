#ifndef DRAGON_ESP_AT_H
#define DRAGON_ESP_AT_H
#define DRAGON_BUFFERED_SERIAL 1
#include <Arduino.h>
/* ESP8266/ESP32 running ESP-AT firmware, on the hardware USART.
   Binary TCP frames, multiple connections, one 256-byte receive buffer. */
#define ESP_AT_MAX_FRAME 256
int ESP_begin(unsigned long baud);
int ESP_join(const char *ssid, const char *password);
int ESP_accessPoint(const char *ssid, const char *password, uint8_t channel);
int ESP_server(uint16_t port);
int ESP_stopServer(void);
int ESP_connect(uint8_t id, const char *host, uint16_t port);
int ESP_send(uint8_t id, const uint8_t *data, uint16_t size);
int ESP_sendText(uint8_t id, const char *text);
int ESP_close(uint8_t id);
/* Call poll frequently. Returns frame length, 0 if no frame, -1 if transport desynchronized. */
int ESP_poll(void);
int ESP_client(void);
int ESP_read(void);
uint16_t ESP_dropped(void);
/* Changes when the modem reports closure of the given link. */
uint16_t ESP_linkEpoch(uint8_t id);
/* HTTP/1.0 close-delimited GET server: one request at a time, bounded path/headers. */
int ESP_httpBegin(uint16_t port);
int ESP_httpPoll(void);
const char *ESP_httpPath(void);
int ESP_httpReply(uint16_t status, const char *body);

#ifdef __cplusplus
class ESPAT {
public:
    int begin(unsigned long baud) { return ESP_begin(baud); }
    int join(const char *ssid,const char *password) { return ESP_join(ssid,password); }
    int accessPoint(const char *ssid,const char *password,uint8_t channel) { return ESP_accessPoint(ssid,password,channel); }
    int server(uint16_t port) { return ESP_server(port); }
    int stopServer() { return ESP_stopServer(); }
    int connect(uint8_t id,const char *host,uint16_t port) { return ESP_connect(id,host,port); }
    int sendText(uint8_t id,const char *text) { return ESP_sendText(id,text); }
    int close(uint8_t id) { return ESP_close(id); }
    int poll() { return ESP_poll(); }
    int client() { return ESP_client(); }
    int read() { return ESP_read(); }
    int httpBegin(uint16_t port) { return ESP_httpBegin(port); }
    int httpPoll() { return ESP_httpPoll(); }
    const char *httpPath() { return ESP_httpPath(); }
    int httpReply(uint16_t status,const char *body) { return ESP_httpReply(status,body); }
};
static ESPAT WiFi;
#endif
#endif
