#ifdef DRAGON_WS_H
#include <NetAliases.h>
static uint8_t ws_live,ws_started,ws_stage,ws_flags,ws_line_n,ws_long,ws_cr,ws_n,ws_size,ws_op,ws_mask[4],ws_maskn,ws_step;
static int ws_id=-1;
static uint16_t ws_total,ws_drops,ws_epoch;
static unsigned long ws_time;
static char ws_line[160],ws_key[25];
static uint8_t ws_data[125],ws_tx[127];
static uint32_t ws_rol(uint32_t x,uint8_t n) {return (x<<n)|(x>>(32-n));}
static void ws_accept(char *out) {
    /* 24 byte base64 nonce + 36 byte GUID, fixed SHA1 two-block input. */
    uint32_t h[5],w[16];h[0]=0x67452301UL;h[1]=0xefcdab89UL;h[2]=0x98badcfeUL;h[3]=0x10325476UL;h[4]=0xc3d2e1f0UL;
    const char *guid="258EAFA5-E914-47DA-95CA-C5AB0DC85B11";
    for (uint8_t block=0;block<2;block++) {
        for (uint8_t i=0;i<16;i++) {
            uint32_t word=0;
            for (uint8_t j=0;j<4;j++) {
                uint8_t k=block*64+i*4+j,c=0;
                if (k<24) c=ws_key[k];else if (k<60) c=guid[k-24];else if (k==60) c=128;else if (k==126) c=1;else if (k==127) c=224;
                word=(word<<8)|c;
            }
            w[i]=word;
        }
        uint32_t a=h[0],b=h[1],c=h[2],d=h[3],e=h[4];
        for (uint8_t t=0;t<80;t++) {
            if (t>=16) w[t&15]=ws_rol(w[(t-3)&15]^w[(t-8)&15]^w[(t-14)&15]^w[t&15],1);
            uint32_t f,k;
            if (t<20) {f=(b&c)|((~b)&d);k=0x5a827999UL;}
            else if (t<40) {f=b^c^d;k=0x6ed9eba1UL;}
            else if (t<60) {f=(b&c)|(b&d)|(c&d);k=0x8f1bbcdcUL;}
            else {f=b^c^d;k=0xca62c1d6UL;}
            uint32_t tmp=ws_rol(a,5)+f+e+k+w[t&15];e=d;d=c;c=ws_rol(b,30);b=a;a=tmp;
        }
        h[0]+=a;h[1]+=b;h[2]+=c;h[3]+=d;h[4]+=e;
    }
    const char *alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    uint32_t carry=0;uint8_t bits=0,n=0;
    for (uint8_t x=0;x<20;x++) {
        carry=(carry<<8)|((h[x/4]>>((3-(x&3))*8))&255);bits+=8;
        while (bits>=6) {bits-=6;out[n++]=alphabet[(carry>>bits)&63];}
    }
    if (bits) out[n++]=alphabet[(carry<<(6-bits))&63];
    while (n&3) out[n++]='=';out[n]=0;
}
static int ws_alpha(uint8_t c) {
    if (c>='A' && c<='Z') return c-'A';
    if (c>='a' && c<='z') return c-'a'+26;
    if (c>='0' && c<='9') return c-'0'+52;
    if (c=='+') return 62;if (c=='/') return 63;return -1;
}
static int ws_keyvalid(const char *s) {
    if (strlen(s)!=24 || s[22]!='=' || s[23]!='=') return 0;
    for (uint8_t i=0;i<22;i++) if (ws_alpha(s[i])<0) return 0;
    return (ws_alpha(s[21])&15)==0;
}
static uint8_t ws_lower(uint8_t c) {return c>='A' && c<='Z'?c+32:c;}
static int ws_eq(const char *a,const char *b) {
    while (*a && *b && ws_lower(*a)==ws_lower(*b)) {a++;b++;}
    return !*a && !*b;
}
static int ws_token(const char *s,const char *want) {
    while (*s) {
        while (*s==' ' || *s=='\t' || *s==',') s++;
        const char *start=s;
        while (*s && *s!=',') s++;
        const char *end=s;
        while (end>start && (end[-1]==' ' || end[-1]=='\t')) end--;
        uint16_t len=end-start;
        if (len==strlen(want)) {
            uint8_t same=1;
            for (uint16_t i=0;i<len;i++) if (ws_lower(start[i])!=ws_lower(want[i])) same=0;
            if (same) return 1;
        }
    }
    return 0;
}
static void ws_reset(void) {
    ws_live=0;ws_id=-1;ws_stage=0;ws_flags=0;ws_line_n=0;ws_long=0;ws_cr=0;ws_total=0;
    ws_step=0;ws_n=0;ws_size=0;ws_maskn=0;
}
static int ws_abort(void) {
    if (ws_id>=0 && DN_linkEpoch(ws_id)==ws_epoch) DN_close(ws_id);
    ws_reset();ws_drops=DN_dropped();return -1;
}
static int ws_line_done(void) {
    if (ws_long) return 0;
    ws_line[ws_line_n]=0;
    if (!ws_stage) {
        uint16_t n=strlen(ws_line);
        if (n<14 || strncmp(ws_line,"GET /",5) || strcmp(ws_line+n-9," HTTP/1.1")) return -1;
        ws_stage=1;return 0;
    }
    if (!ws_line_n) return ws_flags==31?1:-1;
    char *colon=strchr(ws_line,':');if (!colon || colon==ws_line) return -1;
    *colon=0;char *v=colon+1;
    while (*v==' ' || *v=='\t') v++;
    char *last=v+strlen(v);
    while (last>v && (last[-1]==' ' || last[-1]=='\t')) *--last=0;
    if (ws_eq(ws_line,"upgrade")) {if (!ws_token(v,"websocket")) return -1;ws_flags|=1;}
    else if (ws_eq(ws_line,"connection")) {if (ws_token(v,"upgrade")) ws_flags|=2;}
    else if (ws_eq(ws_line,"sec-websocket-key")) {
        if ((ws_flags&4) || !ws_keyvalid(v)) return -1;
        strcpy(ws_key,v);ws_flags|=4;
    } else if (ws_eq(ws_line,"sec-websocket-version")) {if (strcmp(v,"13")) return -1;ws_flags|=8;}
    else if (ws_eq(ws_line,"host")) {if (!*v) return -1;ws_flags|=16;}
    return 0;
}
static int ws_frame(uint8_t op,uint8_t n) {
    if (n>125 || ws_id<0) return 0;
    ws_tx[0]=0x80|op;ws_tx[1]=n;return DN_send(ws_id,ws_tx,n+2);
}
int WS_begin(uint16_t port) {
    ws_reset();ws_started=DN_server(port);ws_drops=DN_dropped();return ws_started;
}
static int ws_handshake(uint8_t c) {
    if (++ws_total>2048) return -1;
    if (ws_cr) {
        if (c!='\n') return -1;
        ws_cr=0;int r=ws_line_done();ws_line_n=0;ws_long=0;
        if (r!=1) return r;
        char response[130],accept[29];
        ws_accept(accept);
        strcpy(response,"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ");
        strcat(response,accept);strcat(response,"\r\n\r\n");
        if (!DN_sendText(ws_id,response)) return -1;
        ws_live=1;return 2;
    }
    if (c=='\r') {ws_cr=1;return 0;}
    if ((c<32 && c!='\t') || c>126) return -1;
    if (ws_line_n<159) ws_line[ws_line_n++]=c;else ws_long=1;
    return 0;
}
static int ws_finish(void) {
    ws_step=0;
    if (ws_op==8) {
        if (ws_size==1) return -1;
        /* No echo of unvalidated close status/reason. */
        ws_frame(8,0);return -1;
    }
    if (ws_op==9) {
        for (uint8_t i=0;i<ws_size;i++) ws_tx[2+i]=ws_data[i];
        return ws_frame(10,ws_size)?0:-1;
    }
    if (ws_op==10) return 0;
    if (ws_op==1) for (uint8_t i=0;i<ws_size;i++) if (ws_data[i]>127) return -1;
    return 1;
}
static int ws_byte(uint8_t c) {
    if (!ws_step) {
        ws_op=c&15;if ((c&0xf0)!=0x80 || (ws_op!=1 && ws_op!=2 && ws_op!=8 && ws_op!=9 && ws_op!=10)) return -1;
        ws_step=1;return 0;
    }
    if (ws_step==1) {
        if (!(c&128) || (c&127)>125) return -1;
        ws_size=c&127;ws_n=0;ws_maskn=0;ws_step=2;return 0;
    }
    if (ws_step==2) {
        ws_mask[ws_maskn++]=c;
        if (ws_maskn==4) {ws_step=3;if (!ws_size) return ws_finish();}
        return 0;
    }
    ws_data[ws_n]=c^ws_mask[ws_n&3];ws_n++;
    if (ws_n==ws_size) return ws_finish();
    return 0;
}
int WS_poll(void) {
    if (!ws_started) return -1;
    if (ws_id>=0 && !ws_live && (unsigned long)(millis()-ws_time)>5000) return ws_abort();
    while (1) {
        int n=DN_poll();if (n<0 || DN_dropped()!=ws_drops) return ws_abort();
        if (ws_id>=0 && DN_linkEpoch(ws_id)!=ws_epoch) {ws_reset();return -1;}
        if (!n) return 0;
        int id=DN_client();
        if (ws_id<0) {ws_id=id;ws_time=millis();ws_epoch=DN_linkEpoch(id);}
        if (id!=ws_id) {while (n--) DN_read();DN_close(id);continue;}
        while (n--) {
            int c=DN_read();if (c<0) return ws_abort();
            int r=ws_live?ws_byte(c):ws_handshake(c);
            if (r<0) return ws_abort();
            if (r>0) return r;
        }
    }
}
int WS_read(uint8_t i) {return i<ws_size?ws_data[i]:-1;}
uint8_t WS_length(void) {return ws_size;}
uint8_t WS_opcode(void) {return ws_op;}
int WS_sendText(const char *text) {
    uint16_t n=strlen(text);if (!ws_live || n>125) return 0;
    for (uint8_t i=0;i<n;i++) {if ((uint8_t)text[i]>127) return 0;ws_tx[i+2]=text[i];}
    return ws_frame(1,n);
}
int WS_set(uint8_t i,uint8_t v) {if (i>=125) return 0;ws_tx[i+2]=v;return 1;}
int WS_sendBinary(uint8_t n) {return ws_live && ws_frame(2,n);}
int WS_close(void) {if (!ws_live) return 0;int r=ws_frame(8,0);ws_abort();return r;}
#endif
