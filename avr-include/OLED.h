#ifndef DRAGON_OLED_H
#define DRAGON_OLED_H
#include <Wire.h>
/* SSD1306 128x64 I2C panels, page mode, internal charge pump. No full framebuffer. */
int OLED_begin(uint8_t addr);
int OLED_clear(void);
int OLED_cursor(uint8_t page,uint8_t column);
int OLED_column(uint8_t value); /* eight vertical pixels */
int OLED_print(const char *text); /* digits and uppercase A-Z */
int OLED_on(uint8_t on);
#endif
