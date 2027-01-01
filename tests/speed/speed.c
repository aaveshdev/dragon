#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
typedef int64_t I;
static I fib(I n){return n<2?n:fib(n-1)+fib(n-2);}
static I mix(I n){I s=1;for(I i=0;i<n;i++)s=(s*31+i)&65535;return s;}
static I divide(I n,I d){I a=5;for(I i=0;i<n;i++){a=(a*31+i)&2147483647;a-=a/d;}return a;}
static double spring(I n){double x=0,v=1;for(I i=0;i<n;i++){v-=x*0.01;x+=v*0.01;}return x;}
static I sieve(I n){I*a=calloc(n+1,8),f=0;for(I i=2;i<=n;i++)if(a[i]==0){f++;for(I j=i+i;j<=n;j+=i)a[j]=1;}free(a);return f;}
static I sievef(I n){double*a=calloc(n+1,8);I f=0;for(I i=2;i<=n;i++)if(a[i]==0){f++;for(I j=i+i;j<=n;j+=i)a[j]=1;}free(a);return f;}
typedef struct{double x,v;I hits;}Ball;
static void step(Ball*b,double dt){b->x+=b->v*dt;if(b->x>10.0){b->v=-b->v;b->hits++;}if(b->x<0.0){b->v=-b->v;b->hits++;}}
static I balls(I n){Ball*a[50];for(int i=0;i<50;i++){a[i]=malloc(sizeof(Ball));*a[i]=(Ball){i/5.0,1.0+i,0};}for(I k=0;k<n;k++)for(int i=0;i<50;i++)step(a[i],0.01);I h=0;for(int i=0;i<50;i++)h+=a[i]->hits;return h;}
typedef struct{char*k;I v;}Row;
static I words(I n){Row*t=calloc(1024,sizeof(Row));I c=0;char b[32];for(I i=0;i<n;i++){snprintf(b,32,"k%lld",(long long)(i%500));uint64_t h=5381;for(char*p=b;*p;p++)h=h*33+(unsigned char)*p;size_t q=h&1023;while(t[q].k&&strcmp(t[q].k,b))q=(q+1)&1023;if(!t[q].k){t[q].k=strdup(b);c++;}t[q].v+=i;}return c;}
static I objects(I n){Ball**a=NULL;I c=0,m=0;for(I i=0;i<n;i++){if(m==c){c=c?c*2:4;a=realloc(a,c*8);}a[m]=malloc(sizeof(Ball));*a[m++]=(Ball){i,0.5,0};}__asm__ volatile(""::"r"(a):"memory");return m;}
static I texts(I n){char**a=NULL;I c=0,m=0;char b[32];for(I i=0;i<n;i++){if(m==c){c=c?c*2:4;a=realloc(a,c*8);}snprintf(b,32,"k%lld",(long long)i);a[m++]=strdup(b);}__asm__ volatile(""::"r"(a):"memory");return m;}
static double add_lists(I n,double k){double*a=calloc(1000,8),*b=malloc(8000),*c=malloc(8000);for(I i=0;i<1000;i++){b[i]=1.5;c[i]=0.25;}for(I r=0;r<n;r++){b[r%1000]=r;for(I i=0;i<1000;i++)a[i]=b[i]+c[i]*k;}return a[7];}
static I total(I n){I*a=malloc(8000),t=0;for(I i=0;i<1000;i++)a[i]=3;for(I r=0;r<n;r++){a[r%1000]=r;for(I i=0;i<1000;i++)t+=a[i];}return t;}
static I shell(I n){I*a=calloc(n,8),x=12345;for(I i=0;i<n;i++){x=x*48271%2147483647;a[i]=x;}for(I gap=n/2;gap>0;gap/=2)for(I i=gap;i<n;i++){I v=a[i],j=i;while(j>=gap&&a[j-gap]>v){a[j]=a[j-gap];j-=gap;}a[j]=v;}return a[n/2];}
static I knap(I items,I cap){I*best=calloc(cap+1,8);for(I i=1;i<=items;i++){I w=i*7%91+5,v=i*13%83+1;for(I c=cap;c>=w;c--){I t=best[c-w]+v;if(t>best[c])best[c]=t;}}return best[cap];}
static I matmul(I n){I*a=calloc(n*n,8),*b=calloc(n*n,8),*c=calloc(n*n,8);for(I i=0;i<n*n;i++){a[i]=i%17;b[i]=i%13;}for(I i=0;i<n;i++)for(I j=0;j<n;j++){I s=0;for(I k=0;k<n;k++)s+=a[i*n+k]*b[k*n+j];c[i*n+j]=s;}return c[n*n-5];}
static I gcd(I a,I b){while(b){I t=a%b;a=b;b=t;}return a;}
static I gcds(I n){I s=0;for(I i=1;i<=n;i++)s+=gcd(i&1023,36);return s;}
typedef struct{double x,y,z;}Vec;
static Vec plus(Vec a,Vec o){return(Vec){a.x+o.x,a.y+o.y,a.z+o.z};}
static Vec times(Vec a,double k){return(Vec){a.x*k,a.y*k,a.z*k};}
static double dot(Vec a,Vec o){return a.x*o.x+a.y*o.y+a.z*o.z;}
static double vecs(I n){Vec p={0,0,0},v={1,.5,.25};double s=0;for(I i=0;i<n;i++){p=plus(p,times(v,.001));s+=dot(p,v);}return s;}
int main(){char*b=getenv("BENCH");
#define T(n,c) if(!strcmp(b,n)){printf("%lld\n",(long long)(c));return 0;}
T("fib",fib(35))T("mix",mix(300000000))T("divide",divide(100000000,7))if(!strcmp(b,"spring")){printf("%.17g\n",spring(100000000));return 0;}
T("divide_by",divide(100000000,getenv("BY")?atoll(getenv("BY")):7))T("total",total(300000))if(!strcmp(b,"add_lists")){printf("%.17g\n",add_lists(300000,2));return 0;}
T("shell",shell(1000000))T("knap",knap(400,200000))T("matmul",matmul(400))T("gcds",gcds(20000000))if(!strcmp(b,"vecs")){printf("%.17g\n",vecs(50000000));return 0;}
T("sieve",sieve(10000000))T("sieve_float",sievef(10000000))T("balls",balls(2000000))T("words",words(3000000))T("objects",objects(1000000))T("texts",texts(1000000))return 1;}
