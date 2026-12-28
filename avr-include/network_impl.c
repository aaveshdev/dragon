#ifdef DRAGON_BT_SERIAL_H
int Bluetooth_begin(unsigned long baud) { return Serial_beginChecked(baud); }
int Bluetooth_available(void) { return Serial_available(); }
int Bluetooth_read(void) { return Serial_read(); }
void Bluetooth_write(uint8_t value) { Serial_write(value); }
void Bluetooth_print(const char *text) { Serial_print(text); }
uint8_t Bluetooth_overflow(void) { return Serial_overflow(); }
#endif
#ifdef DRAGON_ESP_AT_H
/* A bounded streaming parser. TCP payload bytes are never parsed as modem responses. */
static uint8_t esp_frame[ESP_AT_MAX_FRAME];
static uint16_t esp_size, esp_pos, esp_left, esp_build, esp_lost;
static uint16_t esp_epochs[5];
static uint8_t esp_id, esp_build_id, esp_capture, esp_ready, esp_bad;
static char esp_line[48];
static uint8_t esp_line_n, esp_line_long, esp_signal;
static uint8_t http_mode, http_ready, http_state, http_method, http_path_n, http_end, http_reject, http_version;
static int http_id=-1;
static uint16_t http_total;
static unsigned long http_start;
static char http_path[96];
static void http_reset(void) { http_id=-1; http_ready=0; http_state=0; http_method=0; http_path_n=0; http_end=0; http_version=0; http_total=0; }
static void http_byte(uint8_t id,uint8_t c) {
    if (http_id<0) { http_reset(); http_id=id; http_start=millis(); }
    if (id!=http_id) { http_reject|=1<<id; return; }
    if (http_ready) return;
    if (++http_total>2048) { http_ready=2; return; }
    if (http_state==0) {
        /* only GET, followed by a single space */
        if (c!="GET "[http_method++]) { http_ready=2; return; }
        if (http_method==4) http_state=1;
    } else if (http_state==1) {
        if (c==' ') {
            if (!http_path_n) { http_ready=2; return; }
            http_path[http_path_n]=0; http_state=2;
        } else {
            if (c<33 || c>126 || http_path_n==95 || (!http_path_n && c!='/')) { http_ready=2; return; }
            http_path[http_path_n++]=c;
        }
    } else if (http_state==2) {
        if (http_version<7 && c!="HTTP/1."[http_version]) { http_ready=2; return; }
        if (http_version==7 && c!='0' && c!='1') { http_ready=2; return; }
        if (http_version==8 && c!='\r') { http_ready=2; return; }
        if (http_version==9 && c!='\n') { http_ready=2; return; }
        if (++http_version==10) { http_state=3; http_end=2; }
    } else {
        if (c=="\r\n\r\n"[http_end]) http_end++;
        else http_end=c=='\r'?1:0;
        if (http_end==4) http_ready=1;
    }
}
#define ES_OK 1
#define ES_ERROR 2
#define ES_PROMPT 4
#define ES_SENT 8
static void esp_reset(void) {
    esp_size=0; esp_pos=0; esp_left=0; esp_build=0; esp_lost=0;
    for (uint8_t i=0;i<5;i++) esp_epochs[i]++;
    http_reset(); http_mode=0; http_reject=0;
    esp_ready=0; esp_bad=0; esp_capture=0; esp_line_n=0; esp_line_long=0; esp_signal=0;
}
static void esp_drop(void) { if (esp_lost!=65535U) esp_lost++; }
static int esp_number(const char *p, uint8_t start, uint8_t end) {
    unsigned int n=0;
    if (start==end) return -1;
    while (start<end) {
        uint8_t c=p[start++];
        if (c<'0' || c>'9' || n>3276 || (n==3276 && c>'7')) return -1;
        n=n*10+(c-'0');
    }
    return n;
}
static void esp_byte(uint8_t c) {
    if (esp_left) {
        if (http_mode) http_byte(esp_build_id,c);
        else if (esp_capture) esp_frame[esp_build++]=c;
        esp_left--;
        if (!esp_left && esp_capture) {
            esp_size=esp_build; esp_pos=0; esp_id=esp_build_id; esp_ready=1; esp_capture=0;
        }
        return;
    }
    if (c==':' && esp_line_n>=5 && esp_line[0]=='+' && esp_line[1]=='I' && esp_line[2]=='P' && esp_line[3]=='D' && esp_line[4]==',') {
        uint8_t comma=5;
        while (comma<esp_line_n && esp_line[comma]!=',') comma++;
        int id=esp_number(esp_line,5,comma);
        int count=comma<esp_line_n?esp_number(esp_line,comma+1,esp_line_n):-1;
        esp_line_n=0;
        if (esp_line_long || id<0 || id>4 || count<0) { esp_bad=1; return; }
        if (!count) return;
        esp_left=count; esp_build=0; esp_build_id=id;
        esp_capture=!http_mode && !esp_ready && count<=ESP_AT_MAX_FRAME;
        if (!http_mode && !esp_capture) esp_drop();
        return;
    }
    if (c=='>' && esp_line_n==0 && !esp_line_long) { esp_signal|=ES_PROMPT; return; }
    if (c=='\n') {
        if (!esp_line_long) {
            esp_line[esp_line_n]=0;
            if (esp_line_n==8 && esp_line[1]==',' && !strcmp(esp_line+2,"CLOSED") && esp_line[0]>='0' && esp_line[0]<='4') { uint8_t id=esp_line[0]-'0'; esp_epochs[id]++; if (http_mode) { if (http_id==id) http_reset(); http_reject&=~(1<<id); } }
            if (!strcmp(esp_line,"OK")) esp_signal|=ES_OK;
            if (!strcmp(esp_line,"SEND OK")) esp_signal|=ES_SENT;
            if (!strcmp(esp_line,"ERROR") || !strcmp(esp_line,"FAIL") || !strcmp(esp_line,"SEND FAIL") || !strncmp(esp_line,"busy",4)) esp_signal|=ES_ERROR;
        }
        esp_line_n=0; esp_line_long=0; return;
    }
    if (c=='\r' || (c==' ' && esp_line_n==0)) return;
    if (esp_line_n<47) esp_line[esp_line_n++]=c;
    else esp_line_long=1;
}
static void esp_pump(void) {
    if (Serial_overflow()) esp_bad=1;
    uint8_t limit=128;
    while (!esp_bad && limit--) {
        int c=Serial_read();
        if (c<0) break;
        esp_byte((uint8_t)c);
    }
}
static int esp_wait(uint8_t signal,unsigned long timeout) {
    unsigned long start=millis();
    while (!esp_bad) {
        esp_pump();
        if (esp_bad || (esp_signal&ES_ERROR)) return 0;
        if (esp_signal&signal) return 1;
        if ((unsigned long)(millis()-start)>=timeout) { esp_bad=1; return 0; }
    }
    return 0;
}
static int esp_start(void) {
    esp_pump();
    if (esp_bad) return 0;
    esp_signal=0;
    return 1;
}
static int esp_command(const char *cmd,unsigned long timeout) {
    if (!esp_start()) return 0;
    Serial_print(cmd); Serial_print("\r\n"); return esp_wait(ES_OK,timeout);
}
static int esp_safe(const char *s,uint8_t maxlen) {
    uint8_t n=0;
    while (*s) { if (*s<32 || *s>126 || *s=='"' || *s=='\\' || *s==',') return 0; if (++n>maxlen) return 0; s++; }
    return n!=0;
}
static void esp_quote(const char *s) { Serial_write('"'); Serial_print(s); Serial_write('"'); }
static void esp_decimal(uint16_t n) { Serial_printBase(n,10); }
static int esp_finish(unsigned long timeout) { Serial_print("\r\n"); return esp_wait(ES_OK,timeout); }
int ESP_begin(unsigned long baud) {
    esp_reset();
    if (!Serial_beginChecked(baud)) return 0;
    return esp_command("AT",2000) && esp_command("ATE0",2000) && esp_command("AT+CIPMODE=0",2000) &&
        esp_command("AT+CIPMUX=1",2000) && esp_command("AT+CIPDINFO=0",2000) && esp_command("AT+CIPRECVMODE=0",2000);
}
int ESP_join(const char *ssid,const char *password) {
    if (!esp_safe(ssid,32) || (*password && !esp_safe(password,63))) return 0;
    if (!esp_command("AT+CWMODE=1",2000) || !esp_start()) return 0;
    Serial_print("AT+CWJAP="); esp_quote(ssid); Serial_write(','); esp_quote(password); return esp_finish(30000);
}
int ESP_accessPoint(const char *ssid,const char *password,uint8_t channel) {
    if (!esp_safe(ssid,32) || !esp_safe(password,63) || strlen(password)<8 || channel<1 || channel>11) return 0;
    if (!esp_command("AT+CWMODE=2",2000) || !esp_start()) return 0;
    Serial_print("AT+CWSAP="); esp_quote(ssid); Serial_write(','); esp_quote(password); Serial_write(','); esp_decimal(channel); Serial_print(",3"); return esp_finish(10000);
}
int ESP_server(uint16_t port) {
    if (!port || !esp_start()) return 0;
    Serial_print("AT+CIPSERVER=1,"); esp_decimal(port); return esp_finish(3000);
}
int ESP_stopServer(void) {
    if (!esp_command("AT+CIPSERVER=0",3000)) return 0;
    http_mode=0; http_reset(); http_reject=0; return 1;
}
int ESP_connect(uint8_t id,const char *host,uint16_t port) {
    if (id>4 || !port || !esp_safe(host,63) || !esp_start()) return 0;
    Serial_print("AT+CIPSTART="); esp_decimal(id); Serial_print(",\"TCP\","); esp_quote(host); Serial_write(','); esp_decimal(port); return esp_finish(15000);
}
int ESP_send(uint8_t id,const uint8_t *data,uint16_t size) {
    if (id>4 || !size || size>2048 || !esp_start()) return 0;
    Serial_print("AT+CIPSEND="); esp_decimal(id); Serial_write(','); esp_decimal(size); Serial_print("\r\n");
    if (!esp_wait(ES_PROMPT,5000)) return 0;
    esp_signal=0;
    for (uint16_t i=0;i<size;i++) { Serial_write(data[i]); esp_pump(); }
    return esp_wait(ES_SENT,10000);
}
int ESP_sendText(uint8_t id,const char *text) { return ESP_send(id,(const uint8_t *)text,strlen(text)); }
int ESP_close(uint8_t id) {
    if (id>4 || !esp_start()) return 0;
    Serial_print("AT+CIPCLOSE="); esp_decimal(id); return esp_finish(3000);
}
int ESP_poll(void) { esp_pump(); if (esp_bad) return -1; return esp_ready?esp_size-esp_pos:0; }
int ESP_client(void) { return esp_ready?esp_id:-1; }
int ESP_read(void) {
    if (!esp_ready || esp_bad) return -1;
    int c=esp_frame[esp_pos++];
    if (esp_pos==esp_size) esp_ready=0;
    return c;
}
uint16_t ESP_dropped(void) { return esp_lost; }
uint16_t ESP_linkEpoch(uint8_t id) {return id<5?esp_epochs[id]:0;}
int ESP_httpBegin(uint16_t port) {
    if (!esp_command("AT+CIPSTO=5",2000) || !ESP_server(port)) return 0;
    http_reset(); http_reject=0; esp_ready=0; esp_pos=0; esp_size=0; http_mode=1; return 1;
}
int ESP_httpPoll(void) {
    if (!http_mode) return -1;
    esp_pump(); if (esp_bad) return -1;
    for (uint8_t i=0;i<5;i++) {
        if (http_reject&(1<<i)) { http_reject&=~(1<<i); ESP_close(i); }
    }
    if (http_id>=0 && (http_ready==2 || millis()-http_start>=5000)) {
        int id=http_id; http_reset(); ESP_close(id);
    }
    return esp_bad?-1:(http_ready==1);
}
const char *ESP_httpPath(void) { return http_ready==1?http_path:""; }
int ESP_httpReply(uint16_t status,const char *body) {
    if (http_ready!=1 || http_id<0) return 0;
    const char *head;
    if (status==200) head="HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\n\r\n";
    else if (status==404) head="HTTP/1.0 404 Not Found\r\nContent-Type: text/plain\r\nConnection: close\r\n\r\n";
    else return 0;
    int id=http_id;
    int ok=ESP_sendText(id,head);
    if (ok && *body) ok=ESP_sendText(id,body);
    http_reset();
    int closed=ESP_close(id);
    return ok && closed;
}
#endif
