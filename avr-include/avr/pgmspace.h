#ifndef _AVR_PGMSPACE_H
#define _AVR_PGMSPACE_H
#include <stdint.h>
/* This compiler copies initialised data and strings into SRAM at reset, so "program memory" reads are plain loads. */
#define PROGMEM
#define PSTR(s) (s)
#define pgm_read_byte(a) (*(const uint8_t *)(a))
#define pgm_read_word(a) (*(const uint16_t *)(a))
#define pgm_read_dword(a) (*(const uint32_t *)(a))
#define pgm_read_ptr(a) (*(const void * const *)(a))
#define pgm_read_byte_near(a) pgm_read_byte(a)
#define pgm_read_word_near(a) pgm_read_word(a)
#define memcpy_P memcpy
#define strlen_P strlen
#define strcpy_P strcpy
#define strcmp_P strcmp
#endif
