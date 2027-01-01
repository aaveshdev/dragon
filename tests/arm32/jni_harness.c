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
  Str*(*greet)(P*,P,Str*)=dlsym(h,"Java_org_demo_Native_greet");
  int64_t(*add)(P*,P,int64_t,int64_t)=dlsym(h,"Java_org_demo_Native_add");
  double(*hyp)(P*,P,double,double)=dlsym(h,"Java_org_demo_Native_hyp");
  uint8_t(*isbig)(P*,P,int64_t)=dlsym(h,"Java_org_demo_Native_isbig");
  Arr*(*words)(P*,P,Str*)=dlsym(h,"Java_org_demo_Native_words");
  Str*(*join2)(P*,P,Arr*)=dlsym(h,"Java_org_demo_Native_join2");
  if(!greet||!add||!hyp||!isbig||!words||!join2){printf("missing symbols\n");return 2;}
  P e=&envp;  /* JNIEnv* = pointer to pointer to table */
  P*env=(P*)&envp; (void)e;
  Str*g=greet(env,0,mk("Dragon")); show(g); putchar('\n');
  Str*g2=greet(env,0,mk("")); show(g2); putchar('\n');
  printf("%lld\n",(long long)add(env,0,9223372036854775807LL,1));
  printf("%lld\n",(long long)add(env,0,40,2));
  printf("%.1f\n",hyp(env,0,3.0,4.0));
  printf("%d %d\n",isbig(env,0,101),isbig(env,0,5));
  Arr*w=words(env,0,mk("a bc def")); printf("%d\n",w->n);
  Str*j=join2(env,0,w); show(j); putchar('\n');
  return 0;
}
