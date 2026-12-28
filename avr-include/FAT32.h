#ifndef DRAGON_FAT32_H
#define DRAGON_FAT32_H
#include <SD.h>
/* One open short-name file. No long filenames or directory creation. */
int FAT_begin(uint8_t cs);
int FAT_mount(void);
int FAT_open(const char *path);
int FAT_create(const char *path); /* fail if exists; parent directory must exist */
int FAT_append(uint8_t value); /* append one byte; allocates clusters as required */
void FAT_close(void);
uint32_t FAT_size(void);
uint32_t FAT_position(void);
int FAT_seek(uint32_t position);
int FAT_read(void);
int FAT_overwrite(uint8_t value);
int FAT_error(void);
#ifdef __cplusplus
class FAT32Class {
public:
    int begin(uint8_t cs) { return FAT_begin(cs); }
    int open(const char *path) { return FAT_open(path); }
    int create(const char *path) { return FAT_create(path); }
    int append(uint8_t v) { return FAT_append(v); }
    void close() { FAT_close(); }
    uint32_t size() { return FAT_size(); }
    uint32_t position() { return FAT_position(); }
    int seek(uint32_t p) { return FAT_seek(p); }
    int read() { return FAT_read(); }
    int overwrite(uint8_t v) { return FAT_overwrite(v); }
    int error() { return FAT_error(); }
};
static FAT32Class FAT32;
#endif
#endif
