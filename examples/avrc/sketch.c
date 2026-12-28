/* An Arduino sketch written in C: no main(), setup() and loop() like the Arduino core expects.
   dragon -c examples/avrc/sketch.c --target avr-uno -o sketch.hex */
#include <Arduino.h>
void setup(void) {
    Serial_begin(115200);
    pinMode(LED_BUILTIN, OUTPUT);
}
void loop(void) {
    digitalWrite(LED_BUILTIN, HIGH); delay(250);
    digitalWrite(LED_BUILTIN, LOW);  delay(250);
    Serial_print("uptime ms: "); Serial_printlnInt((long)millis());
}
