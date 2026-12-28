#include <stdint.h>
static void mark(uint32_t x){*(volatile uint32_t*)0x10000000=x;}
static uint32_t twice(uint32_t x){return x*2;}
