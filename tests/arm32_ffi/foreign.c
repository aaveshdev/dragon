#include <stdint.h>
#include <stddef.h>
#include <string.h>
struct Color { uint8_t r,g,b,a; };
struct Mixed { int16_t x; uint16_t y; double z; };
double game_mix(int i, float f, int64_t n, struct Color c, struct Mixed m, double d, const char *s, size_t k) {
    return i+f+(double)n+c.r+c.g+c.b+c.a+m.x+m.y+m.z+d+strlen(s)+k;
}
float float_result(float a, float b) { return a+b; }
int64_t wide_result(int32_t a, int64_t b, int32_t c) { return a+b+c; }
int8_t small_signed(int8_t a) { return a-1; }
uint16_t small_unsigned(uint16_t a) { return a+1; }
const char *hello(void) { return "arm ffi"; }
void *identity(void *p) { return p; }
size_t buffer_probe(const uint8_t *p) { return p[0]; }
