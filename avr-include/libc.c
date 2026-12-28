/* Freestanding C library for the AVR back end. Only the functions a program uses end up in the image. */
typedef unsigned int size_t;
void *memcpy(void *dst, const void *src, size_t n) {
    unsigned char *d = (unsigned char *)dst; const unsigned char *s = (const unsigned char *)src;
    while (n--) { *d++ = *s++; }
    return dst;
}
void *memmove(void *dst, const void *src, size_t n) {
    unsigned char *d = (unsigned char *)dst; const unsigned char *s = (const unsigned char *)src;
    if (d < s) { while (n--) { *d++ = *s++; } }
    else { d += n; s += n; while (n--) { *--d = *--s; } }
    return dst;
}
void *memset(void *dst, int c, size_t n) {
    unsigned char *d = (unsigned char *)dst;
    while (n--) { *d++ = (unsigned char)c; }
    return dst;
}
int memcmp(const void *a, const void *b, size_t n) {
    const unsigned char *x = (const unsigned char *)a; const unsigned char *y = (const unsigned char *)b;
    while (n--) { if (*x != *y) { return *x - *y; } x++; y++; }
    return 0;
}
size_t strlen(const char *s) { size_t n = 0; while (s[n]) { n++; } return n; }
char *strcpy(char *dst, const char *src) { char *d = dst; while ((*d++ = *src++)) { } return dst; }
char *strncpy(char *dst, const char *src, size_t n) {
    size_t i = 0;
    while (i < n && src[i]) { dst[i] = src[i]; i++; }
    while (i < n) { dst[i] = 0; i++; }
    return dst;
}
int strcmp(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return (unsigned char)*a - (unsigned char)*b;
}
int strncmp(const char *a, const char *b, size_t n) {
    while (n && *a && *a == *b) { a++; b++; n--; }
    if (n == 0) { return 0; }
    return (unsigned char)*a - (unsigned char)*b;
}
char *strchr(const char *s, int c) {
    while (*s) { if (*s == (char)c) { return (char *)s; } s++; }
    return c == 0 ? (char *)s : (char *)0;
}
char *strcat(char *dst, const char *src) { char *d = dst; while (*d) { d++; } while ((*d++ = *src++)) { } return dst; }
int abs(int v) { return v < 0 ? -v : v; }
long labs(long v) { return v < 0 ? -v : v; }
int atoi(const char *s) {
    int sign = 1; int v = 0;
    while (*s == ' ') { s++; }
    if (*s == '-') { sign = -1; s++; } else if (*s == '+') { s++; }
    while (*s >= '0' && *s <= '9') { v = v * 10 + (*s - '0'); s++; }
    return sign * v;
}
