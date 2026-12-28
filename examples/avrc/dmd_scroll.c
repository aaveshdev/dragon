/* Scrolling text on a P10 (HUB12) 32x16 single-colour LED panel, "DMD", from an Arduino Uno / Nano.
   Written for Dragon's C-to-AVR compiler, no other compiler needed:
       dragon -c dmd_scroll.c --target avr-uno -o dmd_scroll.hex

   Wiring (same pins as the Freetronics DMD library):
       panel nOE -> D9      panel A  -> D6     panel B    -> D7
       panel CLK -> D13     panel SCLK(latch) -> D8        panel R (data) -> D11
       panel GND -> Uno GND, and power the panel from its own 5 V supply (a P10 panel can draw several amps;
       never run it from the Uno's 5 V pin) with that supply's ground joined to the Uno's GND.
   Edit TEXT and SPEED_MS below.  Letters, digits, space, - . !  */
#include <Arduino.h>

#define TEXT "      DRAGON DIRECT      "
#define SPEED_MS 45         /* milliseconds per scrolled column */
#define PANELS 1            /* 32x16 panels chained side by side (1 .. 4) */

#define WIDTH (32 * PANELS)
#define ROWBYTES (4 * PANELS)
#define FB_BYTES (16 * ROWBYTES)

/* 5x7 glyphs, five column bytes each, bit 0 = top row */
static const uint8_t font[][5] = {
    {0x7E, 0x09, 0x09, 0x09, 0x7E}, /* A */
    {0x7F, 0x49, 0x49, 0x49, 0x36}, /* B */
    {0x3E, 0x41, 0x41, 0x41, 0x22}, /* C */
    {0x7F, 0x41, 0x41, 0x41, 0x3E}, /* D */
    {0x7F, 0x49, 0x49, 0x49, 0x41}, /* E */
    {0x7F, 0x09, 0x09, 0x09, 0x01}, /* F */
    {0x3E, 0x41, 0x49, 0x49, 0x7A}, /* G */
    {0x7F, 0x08, 0x08, 0x08, 0x7F}, /* H */
    {0x00, 0x41, 0x7F, 0x41, 0x00}, /* I */
    {0x20, 0x40, 0x40, 0x40, 0x3F}, /* J */
    {0x7F, 0x08, 0x14, 0x22, 0x41}, /* K */
    {0x7F, 0x40, 0x40, 0x40, 0x40}, /* L */
    {0x7F, 0x02, 0x0C, 0x02, 0x7F}, /* M */
    {0x7F, 0x02, 0x0C, 0x10, 0x7F}, /* N */
    {0x3E, 0x41, 0x41, 0x41, 0x3E}, /* O */
    {0x7F, 0x09, 0x09, 0x09, 0x06}, /* P */
    {0x3E, 0x41, 0x51, 0x21, 0x5E}, /* Q */
    {0x7F, 0x09, 0x19, 0x29, 0x46}, /* R */
    {0x46, 0x49, 0x49, 0x49, 0x31}, /* S */
    {0x01, 0x01, 0x7F, 0x01, 0x01}, /* T */
    {0x3F, 0x40, 0x40, 0x40, 0x3F}, /* U */
    {0x1F, 0x20, 0x40, 0x20, 0x1F}, /* V */
    {0x7F, 0x20, 0x18, 0x20, 0x7F}, /* W */
    {0x63, 0x14, 0x08, 0x14, 0x63}, /* X */
    {0x03, 0x04, 0x78, 0x04, 0x03}, /* Y */
    {0x61, 0x51, 0x49, 0x45, 0x43}, /* Z */
    {0x3E, 0x51, 0x49, 0x45, 0x3E}, /* 0 */
    {0x00, 0x42, 0x7F, 0x40, 0x00}, /* 1 */
    {0x42, 0x61, 0x51, 0x49, 0x46}, /* 2 */
    {0x21, 0x41, 0x45, 0x4B, 0x31}, /* 3 */
    {0x18, 0x14, 0x12, 0x7F, 0x10}, /* 4 */
    {0x27, 0x45, 0x45, 0x45, 0x39}, /* 5 */
    {0x3C, 0x4A, 0x49, 0x49, 0x30}, /* 6 */
    {0x01, 0x71, 0x09, 0x05, 0x03}, /* 7 */
    {0x36, 0x49, 0x49, 0x49, 0x36}, /* 8 */
    {0x06, 0x49, 0x49, 0x29, 0x1E}, /* 9 */
    {0x08, 0x08, 0x08, 0x08, 0x08}, /* - */
    {0x00, 0x60, 0x60, 0x00, 0x00}, /* . */
    {0x00, 0x00, 0x5F, 0x00, 0x00}, /* ! */
    {0x00, 0x00, 0x00, 0x00, 0x00}, /* space */
};
static const char charset[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-.! ";

static uint8_t shown[FB_BYTES];   /* what the interrupt scans out: bit 0 = LED on */
static uint8_t back[FB_BYTES];

static int char_index(char c) {
    for (int i = 0; charset[i]; i++) if (charset[i] == c) return i;
    return 36;                     /* unknown characters show as space */
}

#ifdef DMD_TRACE
static void spi_put(uint8_t b) { Serial_write(b); }
#else
static void spi_put(uint8_t b) { SPDR = b; while (!(SPSR & _BV(SPIF))) { } }
#endif

/* shift out and show one of the four scan groups: rows s, s+4, s+8, s+12 */
static void scan_group(uint8_t s) {
    PORTB &= (uint8_t)~_BV(1);                       /* D9 low: outputs off while shifting */
    for (uint8_t i = 0; i < ROWBYTES; i++) {
        spi_put((uint8_t)~shown[(s + 12) * ROWBYTES + i]);
        spi_put((uint8_t)~shown[(s + 8) * ROWBYTES + i]);
        spi_put((uint8_t)~shown[(s + 4) * ROWBYTES + i]);
        spi_put((uint8_t)~shown[s * ROWBYTES + i]);
    }
    PORTB |= _BV(0); PORTB &= (uint8_t)~_BV(0);      /* D8 pulse: latch */
    if (s & 1) PORTD |= _BV(6); else PORTD &= (uint8_t)~_BV(6);   /* A = D6 */
    if (s & 2) PORTD |= _BV(7); else PORTD &= (uint8_t)~_BV(7);   /* B = D7 */
    PORTB |= _BV(1);                                 /* D9 high: outputs on */
}

#ifndef DMD_TRACE
ISR(TIMER1_COMPA_vect) {
    static uint8_t s = 0;
    scan_group(s);
    s = (s + 1) & 3;
}
#endif

static void set_pixel(uint8_t x, uint8_t y) { back[y * ROWBYTES + (x >> 3)] |= (uint8_t)(0x80 >> (x & 7)); }

static int text_len(void) { int n = 0; while ((TEXT)[n]) n++; return n; }

/* draw the window starting at text column `pos` into the back buffer, glyphs doubled vertically */
static void render(int pos, int total_cols) {
    memset(back, 0, FB_BYTES);
    for (uint8_t x = 0; x < WIDTH; x++) {
        int c = (pos + x) % total_cols;
        int ch = c / 6, col = c % 6;
        if (col == 5) continue;
        uint8_t bits = font[char_index((TEXT)[ch])][col];
        for (uint8_t y = 0; y < 7; y++)
            if (bits & (1 << y)) { set_pixel(x, 1 + 2 * y); set_pixel(x, 2 + 2 * y); }
    }
}

#ifndef DMD_TRACE
static void panel_start(void) {
    DDRD |= _BV(6) | _BV(7);                         /* A, B */
    DDRB |= _BV(0) | _BV(1) | _BV(2) | _BV(3) | _BV(5);   /* SCLK, nOE, SS (must be output), MOSI, CLK */
    PORTB &= (uint8_t)~_BV(1);
    SPCR = _BV(SPE) | _BV(MSTR);                     /* SPI master, mode 0, MSB first, clock/4 */
    SPSR = _BV(SPI2X);                               /* clock/2 = 8 MHz */
    /* Timer1 CTC, /8, one scan group every 1.5 ms (full frame about 165 Hz) */
    TCCR1A = 0; TCCR1B = _BV(WGM12) | _BV(CS11);
    OCR1A = 2999; TCNT1 = 0; TIMSK1 = _BV(OCIE1A);
}
#endif

void setup(void) {
#ifndef DMD_TRACE
    panel_start();
#else
    Serial_begin(115200);
#endif
}

void loop(void) {
    int total = text_len() * 6;
    for (int pos = 0; pos < total; pos++) {
        render(pos, total);
#ifdef DMD_TRACE
        memcpy(shown, back, FB_BYTES);
        for (uint8_t s = 0; s < 4; s++) scan_group(s);
#else
        cli(); memcpy(shown, back, FB_BYTES); sei();
        delay(SPEED_MS);
#endif
    }
}
