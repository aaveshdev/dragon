#include <stdio.h>
#include <stdint.h>
#include <dlfcn.h>
#include <stdlib.h>
int main(int argc,char**argv){
  void*h=dlopen(argv[1],RTLD_NOW); if(!h){printf("dlopen: %s\n",dlerror());return 1;}
  int64_t(*add)(int64_t,int64_t)=dlsym(h,"add");
  double(*scale)(double,double)=dlsym(h,"scale");
  const char*(*greet)(const char*)=dlsym(h,"greet");
  void(*fr)(char*)=dlsym(h,"dgn_free_string");
  printf("add=%lld\n",(long long)add(40,2));
  printf("add big=%lld\n",(long long)add(5000000000LL,7));
  printf("scale=%.3f\n",scale(2.5,4.0));
  const char*g=greet("arm"); printf("greet=%s\n",g); fr((char*)g);
  return 0;
}
