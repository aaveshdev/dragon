#include <stdint.h>
#include <string.h>
#ifdef __AVR__
#include <avr/io.h>
static void put(char c){ while(!(UCSR0A & _BV(UDRE0))); UDR0=c; }
#define INIT() do{UBRR0=103;UCSR0B=_BV(TXEN0);}while(0)
#define DONE() for(;;){}
#else
#include <stdio.h>
static void put(char c){ putchar(c); }
#define INIT()
#define DONE() return 0
#endif
static void ps(const char*s){ while(*s) put(*s++); }
static void pu(uint32_t v){ char b[11]; int i=0; if(v==0){put('0');put(' ');return;} while(v){ b[i++]='0'+(int)(v%10); v/=10;} while(i) put(b[--i]); put(' '); }
static void pi(int32_t v){ if(v<0){put('-'); pu((uint32_t)(-(v+1))+1);} else pu((uint32_t)v); }
static void nl(void){ put('\n'); }
typedef struct node { int16_t v; struct node *next; } node;
node pool[4]; 
static node *mk(int i,int16_t v,node*n){ pool[i].v=v; pool[i].next=n; return &pool[i]; }
union U { uint32_t w; uint8_t b[4]; };
struct S { uint8_t a; int16_t b; uint32_t c; char s[4]; };
static void copy(struct S *o,struct S *p){ struct S q=*p; q.b+=1; *o=q; }
int grid[3][4];
static int counter(void){ static int c=0; return ++c; }
typedef int16_t (*fn_t)(int16_t);
static int16_t dbl(int16_t x){return x*2;} static int16_t neg_(int16_t x){return -x;}
struct Op { const char *name; fn_t f; };
struct Op table[]={{"dbl",dbl},{"neg",neg_}};
#define MAX(a,b) ((a)>(b)?(a):(b))
#define STR(x) #x
#define CAT(a,b) a##b
int CAT(my,var)=77;
static uint8_t crc8(const uint8_t *d,uint8_t n){ uint8_t c=0xFF; while(n--){ c^=*d++; for(uint8_t i=0;i<8;i++) c = (c&0x80)? (uint8_t)((c<<1)^0x31) : (uint8_t)(c<<1);} return c; }
int main(void){
  INIT();
  node *l=mk(0,10,mk(1,20,mk(2,30,0))); int s=0; for(node*p=l;p;p=p->next) s+=p->v; pi(s); nl();
  union U u; u.w=0x11223344UL; pi(u.b[0]); pi(u.b[3]); nl();
  struct S a={1,-2,300000UL,"xyz"}; struct S b; copy(&b,&a); pi(b.a);pi(b.b);pi(b.c);ps(b.s);pi(a.b); nl();
  for(int i=0;i<3;i++)for(int j=0;j<4;j++)grid[i][j]=i*10+j; pi(grid[2][3]);pi(grid[1][2]); pi(sizeof grid); nl();
  counter();counter(); pi(counter()); nl();
  for(unsigned i=0;i<2;i++){ ps(table[i].name); pi(table[i].f(21)); } nl();
  pi(MAX(3,9)); ps(STR(hello)); pi(myvar); nl();
  uint8_t d[]={1,2,3,4,5}; pi(crc8(d,5)); nl();
  int sh=3; pi(1<<sh); pi(-64>>sh); pi((uint16_t)0x8000>>sh); pi(0x12345678UL>>sh); nl();
  int16_t i=0; loop: i++; if(i<5) goto loop; pi(i); nl();
  char c='A'; pi(c<'B'); pi(c+1); put(c+2); nl();
  int *pp=&grid[1][1]; int **ppp=&pp; pi(**ppp); pi(*(*ppp+1)); nl();
  long L=100000L; L=L*3+(L>>2); pi(L); pi(L>200000L); pi((int16_t)L); nl();
  unsigned char uc=200; signed char sc=-5; pi(uc*2); pi(sc*uc); pi(uc>sc); nl();
  int16_t m=-3; pi(m*m*m); pi(m%2); pi(m/2); pi(m<<2); nl();
  uint32_t big=0xFFFFFFFFUL; pu(big+1); pu(big>>31); pi((int32_t)big); nl();
  const char *w="a,b,c"; int cnt=0; while(*w) if(*w++==',') cnt++; pi(cnt); nl();
  DONE();
}
