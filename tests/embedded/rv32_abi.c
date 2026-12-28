#include <stdint.h>
#include <stddef.h>
struct mixed {uint8_t a;uint32_t b;uint16_t c;};
static struct mixed x={1,0xabcdef01UL,7};
static uint32_t add(uint32_t a,uint32_t b){return a+b;}
static uint32_t (*fn)(uint32_t,uint32_t)=add;
static uint32_t *ptr=&x.b;
int main(void){
    uint32_t fail=0;
    if(sizeof(struct mixed)!=12||offsetof(struct mixed,b)!=4||offsetof(struct mixed,c)!=8)fail=1;
    if(*ptr!=0xabcdef01UL||x.c!=7||x.a!=1)fail=2;
    if(fn(4,5)!=9)fail=3;
    int32_t a=-27,b=5;if(a/b!=-5||a%b!=-2)fail=4;
    uint16_t z=65535;if(z+1!=65536)fail=5;
    struct mixed y=x;if(y.b!=x.b)fail=6;
    *(volatile uint32_t*)0x10000000=fail?fail:0x42;return 0;
}
