#include <stddef.h>
#include <stdint.h>
#include <string.h>
extern void *__libc_malloc(size_t), *__libc_calloc(size_t,size_t), *__libc_realloc(void*,size_t), *__libc_memalign(size_t,size_t);
extern void __libc_free(void*);
#define TAG (0xb4ULL<<56)
#define TG(p) ((p)?(void*)((uintptr_t)(p)|TAG):0)
#define UT(p) ((void*)((uintptr_t)(p)&~(0xffULL<<56)))
void *malloc(size_t n){return TG(__libc_malloc(n));}
void *calloc(size_t a,size_t b){return TG(__libc_calloc(a,b));}
void *realloc(void*p,size_t n){return TG(__libc_realloc(UT(p),n));}
void free(void*p){__libc_free(UT(p));}
void *memalign(size_t a,size_t n){return TG(__libc_memalign(a,n));}
#include <sys/prctl.h>
__attribute__((constructor(101))) static void tbi_on(void){prctl(55,1,0,0,0);}
