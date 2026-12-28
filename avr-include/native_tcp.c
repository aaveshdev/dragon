#ifdef DRAGON_NATIVE_TCP_H
#include <string.h>
static uint8_t nt_in[1500],nt_out[552],nt_rx[1024];
static uint32_t nt_local,nt_peer,nt_seq,nt_ack,nt_una,nt_syn_at;
static uint16_t nt_port,nt_remote,nt_listen,nt_epoch,nt_drop,nt_rn,nt_rp,nt_window,nt_ipid;
static uint8_t nt_state; /* 0 idle, 1 SYN_SENT, 2 SYN_RECEIVED, 3 ESTABLISHED, 4 peer FIN (drain queued bytes) */
static uint16_t nt_u16(const uint8_t *p){return ((uint16_t)p[0]<<8)|p[1];}
static uint32_t nt_u32(const uint8_t *p){return ((uint32_t)nt_u16(p)<<16)|nt_u16(p+2);}
static void nt_w16(uint8_t *p,uint16_t v){p[0]=v>>8;p[1]=v;}
static void nt_w32(uint8_t *p,uint32_t v){nt_w16(p,v>>16);nt_w16(p+2,v);}
static uint32_t nt_sum(const uint8_t *p,uint16_t n,uint32_t s){
    while(n>=2){s+=nt_u16(p);p+=2;n-=2;}if(n)s+=(uint16_t)p[0]<<8;return s;
}
static uint16_t nt_fold(uint32_t s){while(s>>16)s=(s&65535)+(s>>16);return (uint16_t)~s;}
static uint32_t nt_pseudo(const uint8_t *p,uint16_t n){return nt_sum(p+12,8,6+n);}
static void nt_reset(void){nt_state=0;nt_rn=0;nt_rp=0;nt_epoch++;}
void TCP_config(uint32_t ip){nt_reset();nt_local=ip;nt_listen=0;nt_drop=0;}
static int nt_packet(uint8_t flags,const uint8_t *data,uint16_t n,uint32_t seq){
    uint16_t t=20+n,z=t+20;
    memset(nt_out,0,40);nt_out[0]=0x45;nt_w16(nt_out+2,z);nt_w16(nt_out+4,nt_ipid++);nt_out[6]=0x40;
    nt_out[8]=64;nt_out[9]=6;nt_w32(nt_out+12,nt_local);nt_w32(nt_out+16,nt_peer);
    nt_w16(nt_out+10,nt_fold(nt_sum(nt_out,20,0)));
    uint8_t *p=nt_out+20;nt_w16(p,nt_port);nt_w16(p+2,nt_remote);
    nt_w32(p+4,seq);nt_w32(p+8,nt_ack);p[12]=0x50;p[13]=flags;
    nt_w16(p+14,1024-(nt_rn-nt_rp));
    if(n)memcpy(p+20,data,n);
    nt_w16(p+16,nt_fold(nt_sum(p,t,nt_pseudo(nt_out,t))));
    return net_link_send(nt_out,z);
}
static int nt_less(uint32_t a,uint32_t b){return (int32_t)(a-b)<0;}
static int nt_input(void){
    int n=net_link_recv(nt_in,1500);
    if(n<=0)return n;
    if(n<40||n>1500||(nt_in[0]>>4)!=4||nt_in[9]!=6||nt_u32(nt_in+16)!=nt_local)return 1;
    uint16_t h=(nt_in[0]&15)*4,z=nt_u16(nt_in+2);
    if(h<20||z<h+20||z>n||(nt_u16(nt_in+6)&0x3fff)||nt_fold(nt_sum(nt_in,h,0)))return 1;
    uint8_t *p=nt_in+h;uint16_t t=z-h,k=(p[12]>>4)*4;
    if(k<20||k>t||nt_fold(nt_sum(p,t,nt_pseudo(nt_in,t))))return 1;
    uint16_t src=nt_u16(p),dst=nt_u16(p+2),payload=t-k;
    uint32_t ip=nt_u32(nt_in+12),seq=nt_u32(p+4),ack=nt_u32(p+8);uint8_t flags=p[13];
    if(!nt_state){
        if(!nt_listen||dst!=nt_listen||(flags&0x17)!=2||payload)return 1;
        nt_peer=ip;nt_remote=src;nt_port=dst;nt_ack=seq+1;nt_una=net_random();nt_seq=nt_una+1;
        nt_state=2;nt_syn_at=millis();nt_window=nt_u16(p+14);nt_packet(0x12,0,0,nt_una);return 1;
    }
    if(ip!=nt_peer||src!=nt_remote||dst!=nt_port)return 1;
    if(nt_state==1){
        if((flags&0x17)==0x12&&ack==nt_seq&&!payload){nt_ack=seq+1;nt_una=ack;nt_window=nt_u16(p+14);nt_state=3;nt_packet(0x10,0,0,nt_seq);}
        else if((flags&0x14)==0x14&&ack==nt_seq)nt_reset();
        return 1;
    }
    if(nt_state==2&&(flags&0x17)==2&&seq+1==nt_ack){nt_packet(0x12,0,0,nt_una);return 1;}
    if(seq!=nt_ack){nt_packet(0x10,0,0,nt_seq);return 1;}
    if(flags&4){nt_reset();return 1;}
    if(nt_state==4)return 1;
    if(!(flags&16)||(flags&2)||nt_less(nt_seq,ack))return 1;
    if(!nt_less(ack,nt_una)){nt_una=ack;nt_window=nt_u16(p+14);}
    if(nt_state==2){if(ack!=nt_seq)return 1;nt_state=3;}
    if(payload){
        uint16_t pending=nt_rn-nt_rp;
        if(payload>1024-pending){nt_packet(0x10,0,0,nt_seq);return 1;}
        for(uint16_t i=0;i<pending;i++)nt_rx[i]=nt_rx[nt_rp+i];
        nt_rp=0;nt_rn=pending+payload;memcpy(nt_rx+pending,p+k,payload);nt_ack+=payload;
    }
    if(flags&1){nt_ack++;nt_packet(0x10,0,0,nt_seq);nt_state=4;return 1;}
    if(payload)nt_packet(0x10,0,0,nt_seq);
    return 1;
}
static int nt_wait(uint32_t start,uint32_t timeout){return (uint32_t)(millis()-start)<timeout;}
static int nt_ipv4(const char *s,uint32_t *out){
    uint32_t ip=0;for(uint8_t i=0;i<4;i++){uint16_t v=0;uint8_t digits=0;
        while(*s>='0'&&*s<='9'){v=v*10+(*s++-'0');if(++digits>3||v>255)return 0;}
        if(!digits)return 0;ip=(ip<<8)|v;if(i<3&&*s++!='.')return 0;
    }if(*s)return 0;*out=ip;return 1;
}
int DN_connect(uint8_t id,const char *host,uint16_t port){
    if(id||nt_state||!nt_local||!port||!nt_ipv4(host,&nt_peer))return 0;
    nt_listen=0;nt_remote=port;nt_port=49152+(net_random()&16383);nt_una=net_random();nt_seq=nt_una+1;nt_ack=0;nt_state=1;
    for(uint8_t i=0;i<3;i++){nt_packet(2,0,0,nt_una);uint32_t start=millis();
        for(uint32_t j=0;j<100000&&nt_wait(start,1000)&&nt_state==1;j++){if(nt_input()<0)break;}
        if(nt_state==3)return 1;if(!nt_state)return 0;
    }nt_reset();return 0;
}
int DN_server(uint16_t port){if(nt_state||!port||!nt_local)return 0;nt_listen=port;return 1;}
int DN_poll(void){if(nt_state==2&&(uint32_t)(millis()-nt_syn_at)>=3000)nt_reset();if(nt_state==4&&nt_rp==nt_rn){nt_reset();return 0;}for(uint8_t i=0;i<8;i++){int n=nt_input();if(n<0){nt_reset();return -1;}if(!n)break;}return nt_rn-nt_rp;}
int DN_client(void){return nt_state==3||nt_state==4?0:-1;}
int DN_read(void){if(nt_rp>=nt_rn)return -1;int c=nt_rx[nt_rp++];if(nt_rp==nt_rn){nt_rp=0;nt_rn=0;}if(nt_state==3&&nt_rn==0)nt_packet(16,0,0,nt_seq);return c;}
uint16_t DN_dropped(void){return nt_drop;}
uint16_t DN_linkEpoch(uint8_t id){return nt_epoch;}
int DN_send(uint8_t id,const uint8_t *p,uint16_t n){
    if(id||nt_state!=3||n>512||n>nt_window)return 0;
    if(!n)return 1;uint32_t first=nt_seq;nt_seq+=n;
    for(uint8_t i=0;i<3;i++){nt_packet(0x18,p,n,first);uint32_t start=millis();
        for(uint32_t j=0;j<100000&&nt_wait(start,1000)&&nt_state==3&&nt_una!=nt_seq;j++){if(nt_input()<0)break;}
        if(nt_state==3&&nt_una==nt_seq)return 1;if(nt_state!=3)return 0;
    }nt_reset();return 0;
}
int DN_sendText(uint8_t id,const char *s){size_t n=strlen(s);return n<=512&&DN_send(id,(const uint8_t *)s,n);}
int DN_close(uint8_t id){if(id||!nt_state)return 0;int ok=nt_packet(0x14,0,0,nt_seq);nt_reset();return ok;}
#endif
