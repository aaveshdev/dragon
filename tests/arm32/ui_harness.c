#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <dlfcn.h>
typedef void* P;
typedef struct { uint16_t* d; int n; } Str;
typedef struct { P* items; int n; } Arr;
static P table[240];
static P* envp=table;
static P NewString(P* e,const uint16_t*c,int n){Str*s=malloc(sizeof *s);s->d=malloc(2*n+2);memcpy(s->d,c,2*n);s->n=n;return s;}
static P NewStringUTF(P* e,const char*c){int n=strlen(c);uint16_t*u=malloc(2*n+2);for(int i=0;i<n;i++)u[i]=(unsigned char)c[i];P s=NewString(e,u,n);free(u);return s;}
static int GetStringLength(P* e,Str*s){return s->n;}
static const uint16_t* GetStringChars(P* e,Str*s,void*c){uint16_t*r=malloc(2*s->n+2);memcpy(r,s->d,2*s->n);return r;}
static void ReleaseStringChars(P* e,Str*s,const uint16_t*c){free((void*)c);}
static int GetArrayLength(P* e,Arr*a){return a->n;}
static P GetObjectArrayElement(P* e,Arr*a,int i){return a->items[i];}
static void SetObjectArrayElement(P* e,Arr*a,int i,P v){a->items[i]=v;}
static P NewObjectArray(P* e,int n,P cls,P init){Arr*a=calloc(1,sizeof *a);a->items=calloc(n+1,sizeof(P));a->n=n;return a;}
static P FindClass(P* e,const char*n){return (P)"cls";}
static void DeleteLocalRef(P* e,P o){}
static void show(Str*s){for(int i=0;i<s->n;i++){unsigned c=s->d[i];if(c<128)putchar(c);else printf("<%x>",c);}}
static Str* mk(const char*a){int n=strlen(a);uint16_t*u=malloc(2*n+2);for(int i=0;i<n;i++)u[i]=(unsigned char)a[i];return NewString(0,u,n);}
int main(int argc,char**argv){
  table[163]=NewString;table[167]=NewStringUTF;table[164]=GetStringLength;table[165]=GetStringChars;table[166]=ReleaseStringChars;
  table[171]=GetArrayLength;table[172]=NewObjectArray;table[173]=GetObjectArrayElement;table[174]=SetObjectArrayElement;
  table[6]=FindClass;table[23]=DeleteLocalRef;
  void*h=dlopen(argv[1],RTLD_NOW); if(!h){printf("dlopen: %s\n",dlerror());return 1;}
  Str*(*init)(P*,P,Str*,Str*,Str*)=dlsym(h,"Java_org_demo_Native_init");
  Str*(*render)(P*,P)=dlsym(h,"Java_org_demo_Native_render");
  uint8_t(*event)(P*,P,Str*)=dlsym(h,"Java_org_demo_Native_event");
  int64_t(*tick)(P*,P,int64_t)=dlsym(h,"Java_org_demo_Native_tick");
  if(!init||!render||!event||!tick){printf("missing\n");return 2;}
  P*env=(P*)&envp;
  Str*r=init(env,0,mk(""),mk("/tmp"),mk("{}")); printf("init:"); show(r); putchar('\n');
  Str*f=render(env,0); show(f); putchar('\n');
  printf("tick=%lld\n",(long long)tick(env,0,1234567890123LL));
  return 0;
}
