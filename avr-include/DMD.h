#ifndef DRAGON_DMD_H
#define DRAGON_DMD_H
#include <Arduino.h>
/* One 32x16 1/4-scan HUB12 panel, byte-interleaved rows 12,8,4,0.
   Choose enable polarity for the actual board. Uses hardware SPI, dedicated bus. */
int DMD_begin(uint8_t a,uint8_t b,uint8_t latch,uint8_t oe,uint8_t enableHigh,uint8_t pixelsActiveLow);
void DMD_clear(void);
void DMD_pixel(uint8_t x,uint8_t y,uint8_t on);
void DMD_scan(void);
void DMD_text(int x,int y,const char *text);
void DMD_blank(void);
int DMD_autoRefresh(void);
void DMD_stopRefresh(void);
#ifdef __cplusplus
class DragonDMD {
public:
    int begin(uint8_t a,uint8_t b,uint8_t latch,uint8_t oe,uint8_t enableHigh,uint8_t pixelsActiveLow) { return DMD_begin(a,b,latch,oe,enableHigh,pixelsActiveLow); }
    void clear() { DMD_clear(); }
    void pixel(uint8_t x,uint8_t y,uint8_t on) { DMD_pixel(x,y,on); }
    void scan() { DMD_scan(); }
    void text(int x,int y,const char *value) { DMD_text(x,y,value); }
    int autoRefresh() { return DMD_autoRefresh(); }
    void stopRefresh() { DMD_stopRefresh(); }
};
static DragonDMD DMD;
#endif
#endif
