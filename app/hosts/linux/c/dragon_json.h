#ifndef DRAGON_JSON_H
#define DRAGON_JSON_H

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

static inline const char* dgn_json_skip_ws(const char* p) {
    while (p && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) p++;
    return p;
}

static inline const char* dgn_json_skip_string(const char* p) {
    if (!p || *p != '"') return p;
    p++;
    while (*p) {
        if (*p == '\\' && p[1]) { p += 2; continue; }
        if (*p == '"') return p + 1;
        p++;
    }
    return p;
}

static inline const char* dgn_json_skip_value(const char* p) {
    p = dgn_json_skip_ws(p);
    if (!p || !*p) return p;
    if (*p == '"') return dgn_json_skip_string(p);
    if (*p == '{' || *p == '[') {
        char open = *p, close = (open == '{') ? '}' : ']';
        int depth = 0;
        while (*p) {
            if (*p == '"') { p = dgn_json_skip_string(p); continue; }
            if (*p == open) depth++;
            else if (*p == close) { depth--; if (depth == 0) return p + 1; }
            p++;
        }
        return p;
    }
    while (*p && *p != ',' && *p != '}' && *p != ']' && *p != ' ' && *p != '\t' && *p != '\r' && *p != '\n') p++;
    return p;
}

static inline int dgn_json_hex4(const char* p, unsigned int* out) {
    unsigned int v = 0;
    for (int i = 0; i < 4; i++) {
        unsigned char c = (unsigned char)p[i];
        if (!c) return 0;
        v <<= 4;
        if (c >= '0' && c <= '9') v |= (unsigned int)(c - '0');
        else if (c >= 'a' && c <= 'f') v |= (unsigned int)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') v |= (unsigned int)(c - 'A' + 10);
        else return 0;
    }
    *out = v;
    return 1;
}

static inline size_t dgn_json_encode_utf8(unsigned int cp, char* dst) {
    if (cp <= 0x7F) {
        dst[0] = (char)cp;
        return 1;
    } else if (cp <= 0x7FF) {
        dst[0] = (char)(0xC0 | (cp >> 6));
        dst[1] = (char)(0x80 | (cp & 0x3F));
        return 2;
    } else if (cp <= 0xFFFF) {
        dst[0] = (char)(0xE0 | (cp >> 12));
        dst[1] = (char)(0x80 | ((cp >> 6) & 0x3F));
        dst[2] = (char)(0x80 | (cp & 0x3F));
        return 3;
    } else if (cp <= 0x10FFFF) {
        dst[0] = (char)(0xF0 | (cp >> 18));
        dst[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
        dst[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
        dst[3] = (char)(0x80 | (cp & 0x3F));
        return 4;
    }
    return 0;
}

static inline char* dgn_json_decode_string_slice(const char* s, const char* e) {
    if (!s || !e || e <= s || *s != '"') return NULL;
    s++;
    if (e > s && e[-1] == '"') e--;
    size_t max_len = (size_t)(e - s) * 4 + 1;
    char* out = (char*)malloc(max_len);
    if (!out) return NULL;
    size_t j = 0;
    while (s < e) {
        if (*s == '\\' && s + 1 < e) {
            s++;
            switch (*s) {
                case '"':  out[j++] = '"';  s++; break;
                case '\\': out[j++] = '\\'; s++; break;
                case '/':  out[j++] = '/';  s++; break;
                case 'b':  out[j++] = '\b'; s++; break;
                case 'f':  out[j++] = '\f'; s++; break;
                case 'n':  out[j++] = '\n'; s++; break;
                case 'r':  out[j++] = '\r'; s++; break;
                case 't':  out[j++] = '\t'; s++; break;
                case 'u': {
                    unsigned int cp = 0;
                    if (s + 5 <= e && dgn_json_hex4(s + 1, &cp)) {
                        s += 5;
                        if (cp >= 0xD800 && cp <= 0xDBFF && s + 6 <= e && s[0] == '\\' && s[1] == 'u') {
                            unsigned int lo = 0;
                            if (dgn_json_hex4(s + 2, &lo) && lo >= 0xDC00 && lo <= 0xDFFF) {
                                cp = 0x10000 + (((cp - 0xD800) << 10) | (lo - 0xDC00));
                                s += 6;
                            }
                        }
                        j += dgn_json_encode_utf8(cp, out + j);
                    } else {
                        out[j++] = *s++;
                    }
                    break;
                }
                default:
                    out[j++] = *s++;
                    break;
            }
        } else {
            out[j++] = *s++;
        }
    }
    out[j] = '\0';
    return out;
}

static inline char* dgn_json_get_raw(const char* obj, const char* key) {
    if (!obj || !key) return NULL;
    const char* p = dgn_json_skip_ws(obj);
    if (!p || *p != '{') return NULL;
    p++;
    while (*p) {
        p = dgn_json_skip_ws(p);
        if (*p == '}' || !*p) break;
        if (*p != '"') break;
        const char* ks = p;
        const char* ke = dgn_json_skip_string(p);
        char* k = dgn_json_decode_string_slice(ks, ke);
        p = dgn_json_skip_ws(ke);
        if (*p != ':') { free(k); break; }
        p = dgn_json_skip_ws(p + 1);
        const char* vs = p;
        const char* ve = dgn_json_skip_value(p);
        if (k && strcmp(k, key) == 0) {
            free(k);
            if (ve <= vs) return NULL;
            size_t n = (size_t)(ve - vs);
            char* out = (char*)malloc(n + 1);
            if (!out) return NULL;
            memcpy(out, vs, n);
            out[n] = '\0';
            return out;
        }
        free(k);
        p = dgn_json_skip_ws(ve);
        if (*p == ',') p++;
    }
    return NULL;
}

static inline char* dgn_json_get_string(const char* obj, const char* key) {
    char* raw = dgn_json_get_raw(obj, key);
    if (!raw) return NULL;
    if (raw[0] != '"') { free(raw); return NULL; }
    char* dec = dgn_json_decode_string_slice(raw, raw + strlen(raw));
    free(raw);
    return dec;
}

static inline int dgn_json_get_int(const char* obj, const char* key, int def) {
    char* raw = dgn_json_get_raw(obj, key);
    if (!raw) return def;
    int v = (raw[0] == '-' || isdigit((unsigned char)raw[0])) ? atoi(raw) : def;
    free(raw);
    return v;
}

static inline int dgn_json_get_bool(const char* obj, const char* key, int def) {
    char* raw = dgn_json_get_raw(obj, key);
    if (!raw) return def;
    int v = def;
    if (strcmp(raw, "true") == 0) v = 1;
    else if (strcmp(raw, "false") == 0) v = 0;
    free(raw);
    return v;
}

typedef void (*DgnJsonArrayCb)(const char* item_raw, void* ud);
typedef void (*DgnJsonObjectCb)(const char* key, const char* val_raw, void* ud);

static inline void dgn_json_foreach_array(const char* arr, DgnJsonArrayCb cb, void* ud) {
    if (!arr || !cb) return;
    const char* p = dgn_json_skip_ws(arr);
    if (!p || *p != '[') return;
    p++;
    while (*p) {
        p = dgn_json_skip_ws(p);
        if (*p == ']' || !*p) break;
        const char* vs = p;
        const char* ve = dgn_json_skip_value(p);
        if (ve > vs) {
            size_t n = (size_t)(ve - vs);
            char* item = (char*)malloc(n + 1);
            if (item) {
                memcpy(item, vs, n);
                item[n] = '\0';
                cb(item, ud);
                free(item);
            }
        }
        p = dgn_json_skip_ws(ve);
        if (*p == ',') p++;
    }
}

static inline void dgn_json_foreach_object(const char* obj, DgnJsonObjectCb cb, void* ud) {
    if (!obj || !cb) return;
    const char* p = dgn_json_skip_ws(obj);
    if (!p || *p != '{') return;
    p++;
    while (*p) {
        p = dgn_json_skip_ws(p);
        if (*p == '}' || !*p) break;
        if (*p != '"') break;
        const char* ks = p;
        const char* ke = dgn_json_skip_string(p);
        char* k = dgn_json_decode_string_slice(ks, ke);
        p = dgn_json_skip_ws(ke);
        if (*p != ':') { free(k); break; }
        p = dgn_json_skip_ws(p + 1);
        const char* vs = p;
        const char* ve = dgn_json_skip_value(p);
        if (k && ve > vs) {
            size_t n = (size_t)(ve - vs);
            char* val = (char*)malloc(n + 1);
            if (val) {
                memcpy(val, vs, n);
                val[n] = '\0';
                cb(k, val, ud);
                free(val);
            }
        }
        free(k);
        p = dgn_json_skip_ws(ve);
        if (*p == ',') p++;
    }
}

#endif
