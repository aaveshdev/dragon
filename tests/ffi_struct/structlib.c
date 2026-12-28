#include <stdint.h>
static long slen(const char*s){ long n=0; while(s[n]) n++; return n; }
#ifdef _WIN32
int __stdcall dll_entry(void*h,int r,void*x){ return 1; }   /* entry point of the no-CRT test DLL */
#endif
typedef struct { float r,g,b,a; } Color;      /* 16 bytes, two vector eightbytes */
typedef struct { float x,y; } V2;             /* 8 bytes, one vector eightbyte  */
typedef struct { float x,y,z; } V3;           /* 12 bytes                       */
typedef struct { float a,b,c,d,e; } V5;       /* 20 bytes: memory on x86-64     */
typedef struct { int a,b; } IP;               /* 8 bytes, integer eightbyte     */
typedef struct { int a; float b; } IF;        /* 8 bytes, mixed -> integer      */
typedef struct { double x,y; } D2;            /* 16 bytes, two vector eightbytes*/
static double sink[40];
double sinkget(int i){ return sink[i]; }
static double col(Color c){ return c.r*1+c.g*10+c.b*100+c.a*1000; }
double t_color(Color c){ return col(c); }
double t_v2(V2 v){ return v.x*1+v.y*10; }
double t_v3(V3 v){ return v.x+v.y*10+v.z*100; }
double t_v5(V5 v){ return v.a+v.b*10+v.c*100+v.d*1000+v.e*10000; }
double t_ip(IP p){ return p.a*1+p.b*1000; }
double t_if(IF p){ return p.a*1+p.b*1000; }
double t_d2(D2 p){ return p.x*1+p.y*1000; }
double t_text(void*font, Color c, float x, float y, int flags, const char*s){
  sink[0]=(double)(intptr_t)font; sink[1]=c.r; sink[2]=c.g; sink[3]=c.b; sink[4]=c.a;
  sink[5]=x; sink[6]=y; sink[7]=flags; sink[8]=(double)slen(s)+s[0]; return 0; }
double t_many(double a,double b,double c,double d,double e,double f,double g, Color col_, int tail){
  sink[10]=a+b*2+c*3+d*4+e*5+f*6+g*7; sink[11]=col(col_); sink[12]=tail; return 0; }
double t_two(Color a, Color b, float last){ return col(a)*1.0 + col(b)*0.001 + last*1e-6; }
double t_four(Color a, Color b, Color c, Color d, float e){ sink[20]=col(a); sink[21]=col(b); sink[22]=col(c); sink[23]=col(d); sink[24]=e; return 0; }
double t_regs(long a,long b,long c,long d,long e, IP p, long tail){ sink[30]=a+b+c+d+e; sink[31]=p.a+p.b*1000; sink[32]=tail; return 0; }
double t_mix(int i, V2 v, double d, Color c, V3 w, int j){ return i+v.x*10+v.y*100+d*1000+col(c)*1e-3+w.x*1e-4+w.y*1e-5+w.z*1e-6+j*1e5; }
