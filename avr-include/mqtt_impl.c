#ifdef DRAGON_MQTT_H
#include <NetAliases.h>
static uint8_t mq_buf[131],mq_rx[128],mq_conn,mq_id,mq_state,mq_header,mq_n,mq_rembytes;
static uint16_t mq_len,mq_remaining,mq_seq,mq_pending,mq_drops,mq_epoch;
static uint8_t mq_topic,mq_payload,mq_ping;
static unsigned long mq_sent,mq_ping_at;
static int mq_failure(void) {
    if (mq_conn) {mq_conn=0;if (DN_linkEpoch(mq_id)==mq_epoch) DN_close(mq_id);}
    mq_topic=0;mq_payload=0;return -1;
}
static int mq_string(const char *s,uint8_t topic,uint8_t allowwild) {
    uint16_t n=strlen(s);if (!n || n>100) return 0;
    for (uint16_t i=0;i<n;i++) {
        uint8_t c=s[i];
        if (c<32 || c>126) return 0; /* ASCII subset */
        if (topic && !allowwild && (c=='#' || c=='+')) return 0;
        if (topic && allowwild && c=='#' && (i+1!=n || (i && s[i-1]!='/'))) return 0;
        if (topic && allowwild && c=='+' && ((i && s[i-1]!='/') || (i+1<n && s[i+1]!='/'))) return 0;
    }
    return 1;
}
static int mq_send(uint8_t type,uint8_t length) {
    uint8_t off=2;mq_buf[0]=type;
    if (length<128) mq_buf[1]=length;
    else {mq_buf[1]=128;mq_buf[2]=1;off=3;}
    if (off==2) for (uint8_t i=0;i<length;i++) mq_buf[2+i]=mq_buf[3+i];
    if (!DN_send(mq_id,mq_buf,(uint16_t)length+off)) return 0;
    mq_sent=millis();return 1;
}
static void mq_putstr(uint8_t offset,const char *s) {
    uint8_t n=strlen(s);mq_buf[offset]=0;mq_buf[offset+1]=n;
    for (uint8_t i=0;i<n;i++) mq_buf[offset+2+i]=s[i];
}
static int mq_packet(void) {
    while (1) {
        int n=DN_poll();
        if (n<0 || DN_dropped()!=mq_drops || DN_linkEpoch(mq_id)!=mq_epoch) return -1;
        if (!n) return 0;
        if (DN_client()!=mq_id) return -1;
        while (n--) {
            int c=DN_read();if (c<0) return -1;
            if (!mq_state) {mq_header=c;mq_remaining=0;mq_n=0;mq_rembytes=0;mq_state=1;}
            else if (mq_state==1) {
                if (mq_rembytes==0) mq_remaining=c&127;
                else {if ((c&128) || c!=1 || mq_remaining!=0) return -1;mq_remaining=128;}
                mq_rembytes++;
                if (c&128) continue;
                if (mq_remaining>128) return -1;
                mq_len=mq_remaining;
                if (!mq_remaining) {mq_state=0;return 1;}
                mq_state=2;
            } else {
                mq_rx[mq_n++]=c;
                if (mq_n==mq_remaining) {mq_state=0;return 1;}
            }
        }
    }
}
int MQTT_connect(uint8_t id,const char *host,uint16_t port,const char *client_id) {
    if (mq_conn || id>4 || !mq_string(client_id,0,0)) return 0;
    mq_id=id;mq_state=0;mq_pending=0;mq_ping=0;mq_topic=0;mq_payload=0;
    mq_drops=DN_dropped();
    if (!DN_connect(id,host,port)) return 0;
    mq_conn=1;mq_epoch=DN_linkEpoch(id);
    mq_buf[3]=0;mq_buf[4]=4;mq_buf[5]='M';mq_buf[6]='Q';mq_buf[7]='T';mq_buf[8]='T';
    mq_buf[9]=4;mq_buf[10]=2;mq_buf[11]=0;mq_buf[12]=30;
    mq_putstr(13,client_id);
    if (!mq_send(0x10,12+strlen(client_id))) {mq_failure();return 0;}
    unsigned long start=millis();
    while ((unsigned long)(millis()-start)<5000) {
        int r=mq_packet();
        if (r<0) break;
        if (r>0) {
            if (mq_header==0x20 && mq_len==2 && mq_rx[0]==0 && mq_rx[1]==0) return 1;
            break;
        }
    }
    mq_failure();return 0;
}
int MQTT_publish(const char *topic,const char *message,uint8_t retain) {
    if (!mq_conn || !mq_string(topic,1,0)) return 0;
    uint16_t t=strlen(topic),m=strlen(message);
    if (m>126-t) return 0;
    mq_putstr(3,topic);
    for (uint16_t i=0;i<m;i++) mq_buf[5+t+i]=message[i];
    if (!mq_send(0x30|(retain?1:0),2+t+m)) {mq_failure();return 0;}
    return 1;
}
int MQTT_subscribe(const char *filter) {
    if (!mq_conn || mq_pending || !mq_string(filter,1,1)) return 0;
    if (++mq_seq==0) mq_seq=1;
    mq_buf[3]=mq_seq>>8;mq_buf[4]=mq_seq;mq_putstr(5,filter);
    uint8_t n=strlen(filter);mq_buf[7+n]=0;mq_pending=mq_seq;
    if (!mq_send(0x82,5+n)) {mq_failure();return 0;}
    return 1;
}
int MQTT_poll(void) {
    if (!mq_conn) return -1;
    mq_topic=0;mq_payload=0;
    int r=mq_packet();
    if (r<0) return mq_failure();
    if (r>0) {
        if ((mq_header&0xfe)==0x30) {
            if (mq_len<3 || mq_rx[0] || !mq_rx[1] || mq_rx[1]>mq_len-2) return mq_failure();
            mq_topic=mq_rx[1];mq_payload=mq_len-2-mq_topic;return 1;
        }
        if (mq_header==0x90 && mq_len==3 && mq_pending && (((uint16_t)mq_rx[0]<<8)|mq_rx[1])==mq_pending) {
            mq_pending=0;if (mq_rx[2]!=0) return mq_failure();return 2;
        }
        if (mq_header==0xd0 && mq_len==0 && mq_ping) mq_ping=0;
        else return mq_failure();
    }
    unsigned long now=millis();
    if (mq_ping && (unsigned long)(now-mq_ping_at)>5000) return mq_failure();
    if (!mq_ping && (unsigned long)(now-mq_sent)>20000) {
        if (!mq_send(0xc0,0)) return mq_failure();
        mq_ping=1;mq_ping_at=millis();
    }
    return 0;
}
uint8_t MQTT_topicLength(void) {return mq_topic;}
uint8_t MQTT_payloadLength(void) {return mq_payload;}
int MQTT_topicByte(uint8_t i) {return i<mq_topic?mq_rx[2+i]:-1;}
int MQTT_payloadByte(uint8_t i) {return i<mq_payload?mq_rx[2+mq_topic+i]:-1;}
int MQTT_disconnect(void) {
    if (!mq_conn) return 0;
    int ok=mq_send(0xe0,0);mq_conn=0;return DN_close(mq_id) && ok;
}
#endif
