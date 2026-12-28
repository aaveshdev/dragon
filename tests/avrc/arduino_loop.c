#define DRAGON_QEMU_TIMER1 1
#include <Arduino.h>
static uint16_t n;
void setup(void) { Serial_begin(9600); pinMode(LED_BUILTIN, OUTPUT); Serial_println("boot"); }
void loop(void) {
  digitalWrite(LED_BUILTIN, n & 1);
  Serial_print("n="); Serial_printInt(n); Serial_print(" t="); Serial_printInt((long)(millis() >= 0)); Serial_println("");
  n++; delay(100);
  if (n == 4) { Serial_println("done"); for (;;) {} }
}
