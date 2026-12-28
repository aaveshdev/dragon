/*
 * Zero-dependency POSIX C fallback host for Dragon Linux desktop apps.
 * Compiles with only libc, POSIX sockets, -lpthread, -lm, and libdragon_app.so
 * (no GTK3 or WebKitGTK headers required).
 *
 * Runs all 11 dgn_app_* C ABI calls strictly on the main thread, exposes an
 * authenticated ephemeral 127.0.0.1:0 loopback bridge to resources/renderer.html,
 * and opens a frameless desktop window via Chromium/Chrome/Brave/Edge --app=
 * (falling back to xdg-open).
 */
#define _POSIX_C_SOURCE 200809L

#include "dragon_app.h"
#include "dragon_app_info.h"
#include "dragon_plugin.h"

#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <dirent.h>
#include <strings.h>
#include <unistd.h>

#define MAX_PLUGINS 32
#define MAX_TOASTS  32

/* ── dynamic string buffer ─────────────────────────────────────────────── */

typedef struct {
    char*  data;
    size_t len;
    size_t cap;
} StrBuf;

static void sb_init(StrBuf* sb) {
    sb->cap = 256;
    sb->len = 0;
    sb->data = (char*)malloc(sb->cap);
    if (sb->data) sb->data[0] = '\0';
}

static void sb_reserve(StrBuf* sb, size_t extra) {
    if (sb->len + extra + 1 <= sb->cap) return;
    size_t ncap = sb->cap ? sb->cap * 2 : 256;
    while (ncap < sb->len + extra + 1) ncap *= 2;
    sb->data = (char*)realloc(sb->data, ncap);
    sb->cap = ncap;
}

static void sb_append_n(StrBuf* sb, const char* s, size_t n) {
    if (!s || n == 0) return;
    sb_reserve(sb, n);
    memcpy(sb->data + sb->len, s, n);
    sb->len += n;
    sb->data[sb->len] = '\0';
}

static void sb_append(StrBuf* sb, const char* s) {
    if (s) sb_append_n(sb, s, strlen(s));
}

static void sb_append_char(StrBuf* sb, char c) {
    sb_reserve(sb, 1);
    sb->data[sb->len++] = c;
    sb->data[sb->len] = '\0';
}

static void sb_append_json_str(StrBuf* sb, const char* s) {
    sb_append_char(sb, '"');
    if (s) {
        for (const unsigned char* p = (const unsigned char*)s; *p; p++) {
            switch (*p) {
                case '"':  sb_append(sb, "\\\""); break;
                case '\\': sb_append(sb, "\\\\"); break;
                case '\b': sb_append(sb, "\\b");  break;
                case '\f': sb_append(sb, "\\f");  break;
                case '\n': sb_append(sb, "\\n");  break;
                case '\r': sb_append(sb, "\\r");  break;
                case '\t': sb_append(sb, "\\t");  break;
                default:
                    if (*p < 0x20) {
                        char esc[8];
                        snprintf(esc, sizeof(esc), "\\u%04x", *p);
                        sb_append(sb, esc);
                    } else {
                        sb_append_char(sb, (char)*p);
                    }
                    break;
            }
        }
    }
    sb_append_char(sb, '"');
}

static void sb_free(StrBuf* sb) {
    free(sb->data);
    sb->data = NULL;
    sb->len = sb->cap = 0;
}

/* ── tiny JSON helpers (zero external deps) ────────────────────────────── */

static const char* skip_ws(const char* p) {
    while (p && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) p++;
    return p;
}

static const char* skip_json_string(const char* p) {
    if (!p || *p != '"') return p;
    p++;
    while (*p) {
        if (*p == '\\' && p[1]) { p += 2; continue; }
        if (*p == '"') return p + 1;
        p++;
    }
    return p;
}

static const char* skip_json_value(const char* p) {
    p = skip_ws(p);
    if (!p || !*p) return p;
    if (*p == '"') return skip_json_string(p);
    if (*p == '{' || *p == '[') {
        char open = *p, close = (open == '{') ? '}' : ']';
        int depth = 0;
        while (*p) {
            if (*p == '"') { p = skip_json_string(p); continue; }
            if (*p == open) depth++;
            else if (*p == close) { depth--; p++; if (depth == 0) return p; continue; }
            p++;
        }
        return p;
    }
    while (*p && *p != ',' && *p != '}' && *p != ']' && !isspace((unsigned char)*p)) p++;
    return p;
}

static char* decode_json_string(const char* start, const char* end) {
    StrBuf sb;
    sb_init(&sb);
    const char* p = start;
    if (p < end && *p == '"') p++;
    while (p < end && *p != '"') {
        if (*p == '\\' && p + 1 < end) {
            p++;
            switch (*p) {
                case '"':  sb_append_char(&sb, '"'); break;
                case '\\': sb_append_char(&sb, '\\'); break;
                case '/':  sb_append_char(&sb, '/'); break;
                case 'b':  sb_append_char(&sb, '\b'); break;
                case 'f':  sb_append_char(&sb, '\f'); break;
                case 'n':  sb_append_char(&sb, '\n'); break;
                case 'r':  sb_append_char(&sb, '\r'); break;
                case 't':  sb_append_char(&sb, '\t'); break;
                case 'u':
                    if (p + 4 < end) {
                        char hex[5] = { p[1], p[2], p[3], p[4], 0 };
                        unsigned int cp = (unsigned int)strtoul(hex, NULL, 16);
                        if (cp < 0x80) sb_append_char(&sb, (char)cp);
                        else if (cp < 0x800) {
                            sb_append_char(&sb, (char)(0xC0 | (cp >> 6)));
                            sb_append_char(&sb, (char)(0x80 | (cp & 0x3F)));
                        } else {
                            sb_append_char(&sb, (char)(0xE0 | (cp >> 12)));
                            sb_append_char(&sb, (char)(0x80 | ((cp >> 6) & 0x3F)));
                            sb_append_char(&sb, (char)(0x80 | (cp & 0x3F)));
                        }
                        p += 4;
                    }
                    break;
                default: sb_append_char(&sb, *p); break;
            }
            p++;
        } else {
            sb_append_char(&sb, *p++);
        }
    }
    return sb.data;
}

static const char* json_find_value(const char* obj, const char* key, const char** out_end) {
    const char* p = skip_ws(obj);
    if (!p || *p != '{') return NULL;
    p++;
    size_t klen = strlen(key);
    while (*p) {
        p = skip_ws(p);
        if (*p == '}' || !*p) break;
        if (*p != '"') break;
        const char* ks = p;
        const char* ke = skip_json_string(p);
        char* kdec = decode_json_string(ks, ke);
        p = skip_ws(ke);
        if (*p != ':') { free(kdec); break; }
        p = skip_ws(p + 1);
        const char* vs = p;
        const char* ve = skip_json_value(p);
        if (strlen(kdec) == klen && strcmp(kdec, key) == 0) {
            free(kdec);
            if (out_end) *out_end = ve;
            return vs;
        }
        free(kdec);
        p = skip_ws(ve);
        if (*p == ',') p++;
    }
    return NULL;
}

static char* json_get_string(const char* obj, const char* key) {
    const char* ve = NULL;
    const char* vs = json_find_value(obj, key, &ve);
    if (!vs || *vs != '"') return NULL;
    return decode_json_string(vs, ve);
}

static char* json_get_raw(const char* obj, const char* key) {
    const char* ve = NULL;
    const char* vs = json_find_value(obj, key, &ve);
    if (!vs || !ve) return NULL;
    size_t n = (size_t)(ve - vs);
    char* out = (char*)malloc(n + 1);
    memcpy(out, vs, n);
    out[n] = '\0';
    return out;
}

static int json_get_bool(const char* obj, const char* key, int def) {
    const char* vs = json_find_value(obj, key, NULL);
    if (!vs) return def;
    if (strncmp(vs, "true", 4) == 0) return 1;
    if (strncmp(vs, "false", 5) == 0) return 0;
    return def;
}

static int json_get_int(const char* obj, const char* key, int def) {
    const char* vs = json_find_value(obj, key, NULL);
    if (!vs || (!isdigit((unsigned char)*vs) && *vs != '-')) return def;
    return atoi(vs);
}

/* ── global host state ─────────────────────────────────────────────────── */

typedef struct ReplyNode {
    char* id;
    char* json;
    struct ReplyNode* next;
} ReplyNode;

static char              g_token[64];
static char              g_resources_dir[PATH_MAX + 32];
static char              g_docs_dir[PATH_MAX];
static volatile sig_atomic_t g_should_exit = 0;
static pid_t             g_browser_pid = -1;

static pthread_mutex_t   g_queue_mu = PTHREAD_MUTEX_INITIALIZER;
static ReplyNode*        g_reply_head = NULL;
static ReplyNode*        g_reply_tail = NULL;
static char*             g_toasts[MAX_TOASTS];
static int               g_toast_count = 0;

static DragonLinuxPlugin* g_plugins[MAX_PLUGINS];
static int                g_plugin_count = 0;

static void enqueue_reply(const char* id, const char* json) {
    ReplyNode* n = (ReplyNode*)calloc(1, sizeof(ReplyNode));
    n->id = strdup(id ? id : "");
    n->json = strdup(json ? json : "");
    pthread_mutex_lock(&g_queue_mu);
    if (g_reply_tail) g_reply_tail->next = n;
    else g_reply_head = n;
    g_reply_tail = n;
    pthread_mutex_unlock(&g_queue_mu);
}

static void enqueue_toast(const char* msg) {
    if (!msg || !*msg) return;
    pthread_mutex_lock(&g_queue_mu);
    if (g_toast_count < MAX_TOASTS) {
        g_toasts[g_toast_count++] = strdup(msg);
    }
    pthread_mutex_unlock(&g_queue_mu);
}

static void plugin_reply_cb(void* ud, const char* id, const char* result_json) {
    (void)ud;
    enqueue_reply(id, result_json ? result_json : "");
}

/* ── utility helpers ───────────────────────────────────────────────────── */

static int mkdir_p(const char* path) {
    char tmp[PATH_MAX];
    snprintf(tmp, sizeof(tmp), "%s", path);
    size_t len = strlen(tmp);
    if (len == 0) return -1;
    if (tmp[len - 1] == '/') tmp[len - 1] = '\0';
    for (char* p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = '\0';
            mkdir(tmp, 0700);
            *p = '/';
        }
    }
    return mkdir(tmp, 0700);
}

static int find_in_path(const char* prog, char* out, size_t out_sz) {
    const char* path_env = getenv("PATH");
    if (!path_env) path_env = "/usr/local/bin:/usr/bin:/bin";
    char* copy = strdup(path_env);
    char* save = NULL;
    for (char* dir = strtok_r(copy, ":", &save); dir; dir = strtok_r(NULL, ":", &save)) {
        char cand[PATH_MAX];
        snprintf(cand, sizeof(cand), "%s/%s", dir, prog);
        if (access(cand, X_OK) == 0) {
            snprintf(out, out_sz, "%s", cand);
            free(copy);
            return 1;
        }
    }
    free(copy);
    return 0;
}

static int run_cmd_capture(char* const argv[], const char* stdin_data, char** out_stdout) {
    int in_pipe[2] = { -1, -1 };
    int out_pipe[2] = { -1, -1 };
    if (stdin_data && pipe(in_pipe) != 0) return -1;
    if (out_stdout && pipe(out_pipe) != 0) {
        if (in_pipe[0] >= 0) { close(in_pipe[0]); close(in_pipe[1]); }
        return -1;
    }

    pid_t pid = fork();
    if (pid < 0) {
        if (in_pipe[0] >= 0) { close(in_pipe[0]); close(in_pipe[1]); }
        if (out_pipe[0] >= 0) { close(out_pipe[0]); close(out_pipe[1]); }
        return -1;
    }
    if (pid == 0) {
        if (stdin_data) {
            dup2(in_pipe[0], STDIN_FILENO);
            close(in_pipe[0]); close(in_pipe[1]);
        }
        if (out_stdout) {
            dup2(out_pipe[1], STDOUT_FILENO);
            close(out_pipe[0]); close(out_pipe[1]);
        }
        int devnull = open("/dev/null", O_WRONLY);
        if (devnull >= 0) { dup2(devnull, STDERR_FILENO); close(devnull); }
        execv(argv[0], argv);
        _exit(127);
    }

    if (stdin_data) {
        close(in_pipe[0]);
        size_t n = strlen(stdin_data);
        size_t off = 0;
        while (off < n) {
            ssize_t w = write(in_pipe[1], stdin_data + off, n - off);
            if (w <= 0) break;
            off += (size_t)w;
        }
        close(in_pipe[1]);
    }
    if (out_stdout) {
        close(out_pipe[1]);
        StrBuf sb;
        sb_init(&sb);
        char buf[4096];
        ssize_t r;
        while ((r = read(out_pipe[0], buf, sizeof(buf))) > 0) {
            sb_append_n(&sb, buf, (size_t)r);
        }
        close(out_pipe[0]);
        *out_stdout = sb.data;
    }
    int status = 0;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

static void spawn_detached(char* const argv[]) {
    pid_t pid = fork();
    if (pid == 0) {
        int devnull = open("/dev/null", O_RDWR);
        if (devnull >= 0) {
            dup2(devnull, STDIN_FILENO);
            dup2(devnull, STDOUT_FILENO);
            dup2(devnull, STDERR_FILENO);
            close(devnull);
        }
        execv(argv[0], argv);
        _exit(127);
    }
}

/* ── async platform workers ────────────────────────────────────────────── */


/* ── media bridge: calls that the page (HTML5 media engine) answers ─────── */
typedef struct PageCall {
    char* id;
    char* method;
    char* args_raw;
    struct PageCall* next;
} PageCall;
static PageCall* g_pc_head = NULL;
static PageCall* g_pc_tail = NULL;

static void enqueue_page_call(const char* id, const char* method, const char* args) {
    PageCall* n = (PageCall*)calloc(1, sizeof(PageCall));
    n->id = strdup(id ? id : "");
    n->method = strdup(method ? method : "");
    n->args_raw = strdup(args ? args : "{}");
    pthread_mutex_lock(&g_queue_mu);
    if (g_pc_tail) g_pc_tail->next = n; else g_pc_head = n;
    g_pc_tail = n;
    pthread_mutex_unlock(&g_queue_mu);
}

static int is_page_method(const char* m) {
    return strncmp(m, "audio.", 6) == 0 || strncmp(m, "subtitle.", 9) == 0 ||
           strcmp(m, "media.art") == 0 || strcmp(m, "media.enrich") == 0 ||
           strcmp(m, "media.fullscreen") == 0 || strcmp(m, "media.query") == 0;
}

static void url_encode_path(const char* in, StrBuf* out) {
    static const char hex[] = "0123456789ABCDEF";
    for (const unsigned char* p = (const unsigned char*)in; *p; p++) {
        if (isalnum(*p) || *p == '-' || *p == '_' || *p == '.' || *p == '~' || *p == '/') sb_append_char(out, (char)*p);
        else { sb_append_char(out, '%'); sb_append_char(out, hex[*p >> 4]); sb_append_char(out, hex[*p & 15]); }
    }
}

static int has_ext(const char* name, const char* list) {
    const char* dot = strrchr(name, '.');
    if (!dot || !dot[1]) return 0;
    char e[16];
    size_t n = strlen(dot + 1);
    if (n >= sizeof(e)) return 0;
    for (size_t i = 0; i <= n; i++) e[i] = (char)tolower((unsigned char)dot[1 + i]);
    const char* p = list;
    while (*p) {
        const char* sp = strchr(p, ' ');
        size_t l = sp ? (size_t)(sp - p) : strlen(p);
        if (l == n && strncmp(p, e, l) == 0) return 1;
        if (!sp) break;
        p = sp + 1;
    }
    return 0;
}
#define AUDIO_EXTS "mp3 flac ogg oga opus m4a aac wav wma aiff alac"
#define VIDEO_EXTS "mp4 mkv webm mov avi m4v wmv flv mpg mpeg ts ogv 3gp"

static unsigned int djb2(const char* s) {
    unsigned int h = 5381;
    while (*s) h = ((h << 5) + h) + (unsigned char)*s++;
    return h;
}

typedef struct { StrBuf* sb; int count; } ScanCtx;

static void scan_add_file(ScanCtx* c, const char* path, const char* dirpath, off_t size, time_t mtime) {
    const char* slash = strrchr(path, '/');
    const char* name = slash ? slash + 1 : path;
    int video = has_ext(name, VIDEO_EXTS);
    if (!video && !has_ext(name, AUDIO_EXTS)) return;
    char title[512];
    snprintf(title, sizeof(title), "%s", name);
    char* dot = strrchr(title, '.'); if (dot) *dot = '\0';
    for (char* q = title; *q; q++) if (*q == '_') *q = ' ';
    char artist[512] = "";
    char* sep = strstr(title, " - ");
    char* ttl = title;
    if (sep && sep != title) { *sep = '\0'; snprintf(artist, sizeof(artist), "%s", title); ttl = sep + 3; }
    const char* dslash = strrchr(dirpath, '/');
    const char* album = (dslash && dslash[1]) ? dslash + 1 : "Imported";
    char idbuf[32];
    snprintf(idbuf, sizeof(idbuf), "l%x", djb2(path));
    char aid[32];
    snprintf(aid, sizeof(aid), "%x", djb2(album));
    StrBuf* sb = c->sb;
    if (c->count++) sb_append_char(sb, ',');
    sb_append(sb, "{\"id\":"); sb_append_json_str(sb, idbuf);
    sb_append(sb, ",\"uri\":"); sb_append_json_str(sb, path);
    sb_append(sb, ",\"title\":"); sb_append_json_str(sb, ttl);
    sb_append(sb, ",\"artist\":"); sb_append_json_str(sb, artist[0] ? artist : (video ? "" : "Unknown artist"));
    sb_append(sb, ",\"album\":"); sb_append_json_str(sb, album);
    sb_append(sb, ",\"albumId\":"); sb_append_json_str(sb, aid);
    sb_append(sb, ",\"kind\":\""); sb_append(sb, video ? "video" : "audio"); sb_append_char(sb, '"');
    char tail[160];
    snprintf(tail, sizeof(tail), ",\"durationMs\":0,\"track\":%d,\"year\":0,\"added\":%lld,\"size\":%lld,\"name\":",
             c->count, (long long)mtime * 1000, (long long)size);
    sb_append(sb, tail); sb_append_json_str(sb, name);
    sb_append_char(sb, '}');
}

static void scan_dir(ScanCtx* c, const char* dir, int depth) {
    if (depth > 8 || c->count >= 5000) return;
    DIR* d = opendir(dir);
    if (!d) return;
    struct dirent* e;
    while ((e = readdir(d)) != NULL && c->count < 5000) {
        if (e->d_name[0] == '.') continue;
        char full[PATH_MAX];
        if (snprintf(full, sizeof(full), "%s/%s", dir, e->d_name) >= (int)sizeof(full)) continue;
        struct stat st;
        if (stat(full, &st) != 0) continue;
        if (S_ISDIR(st.st_mode)) scan_dir(c, full, depth + 1);
        else if (S_ISREG(st.st_mode)) scan_add_file(c, full, dir, st.st_size, st.st_mtime);
    }
    closedir(d);
}

/* media.pick {folder, multiple} / media.scan {dir}: native file dialog + scan, replies {items:[…]} */
static void media_pick_or_scan(const char* id, const char* method, const char* args_raw) {
    char bin[PATH_MAX];
    char* dir = json_get_string(args_raw, "dir");
    int folder = json_get_bool(args_raw, "folder", 0);
    char* out = NULL;
    if (!(dir && *dir) && strcmp(method, "media.scan") != 0) {
        int rc = -1;
        if (find_in_path("zenity", bin, sizeof(bin))) {
            char* argv[8]; int ai = 0;
            argv[ai++] = bin; argv[ai++] = "--file-selection";
            if (folder) argv[ai++] = "--directory"; else { argv[ai++] = "--multiple"; }
            argv[ai++] = "--separator=\n"; argv[ai++] = "--title=Add media"; argv[ai] = NULL;
            rc = run_cmd_capture(argv, NULL, &out);
        } else if (find_in_path("kdialog", bin, sizeof(bin))) {
            char* argv[8]; int ai = 0;
            argv[ai++] = bin;
            if (folder) argv[ai++] = "--getexistingdirectory";
            else { argv[ai++] = "--getopenfilename"; argv[ai++] = "."; argv[ai++] = "--multiple"; argv[ai++] = "--separate-output"; }
            argv[ai] = NULL;
            rc = run_cmd_capture(argv, NULL, &out);
        }
        if (rc != 0 || !out) { free(out); free(dir); enqueue_reply(id, "{\"items\":[]}"); return; }
    } else if (dir && *dir) {
        out = strdup(dir);
    } else {
        const char* home = getenv("HOME");
        char m[PATH_MAX];
        snprintf(m, sizeof(m), "%s/Music", home ? home : ".");
        out = strdup(m);
    }
    free(dir);
    StrBuf sb; sb_init(&sb);
    sb_append(&sb, "{\"items\":[");
    ScanCtx c = { &sb, 0 };
    char* save = NULL;
    for (char* line = strtok_r(out, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
        size_t l = strlen(line);
        while (l && (line[l - 1] == '\r')) line[--l] = '\0';
        if (!l) continue;
        struct stat st;
        if (stat(line, &st) != 0) continue;
        if (S_ISDIR(st.st_mode)) scan_dir(&c, line, 0);
        else {
            char dcopy[PATH_MAX];
            snprintf(dcopy, sizeof(dcopy), "%s", line);
            char* sl = strrchr(dcopy, '/'); if (sl) *sl = '\0';
            scan_add_file(&c, line, dcopy, st.st_size, st.st_mtime);
        }
    }
    sb_append(&sb, "]}");
    enqueue_reply(id, sb.data);
    sb_free(&sb);
    free(out);
}

typedef struct {
    char* id;
    char* method;
    char* args_raw;
} AsyncCall;

static void* platform_worker_thread(void* arg) {
    AsyncCall* c = (AsyncCall*)arg;
    char bin[PATH_MAX];

    if (strcmp(c->method, "pickFile") == 0) {
        char* out = NULL;
        int rc = -1;
        if (find_in_path("zenity", bin, sizeof(bin))) {
            char* argv[] = { bin, "--file-selection", "--title=Open File", NULL };
            rc = run_cmd_capture(argv, NULL, &out);
        } else if (find_in_path("kdialog", bin, sizeof(bin))) {
            char* argv[] = { bin, "--getopenfilename", ".", NULL };
            rc = run_cmd_capture(argv, NULL, &out);
        }
        if (rc == 0 && out) {
            size_t len = strlen(out);
            while (len > 0 && (out[len - 1] == '\n' || out[len - 1] == '\r')) out[--len] = '\0';
            if (len > 0) {
                const char* slash = strrchr(out, '/');
                const char* name = slash ? slash + 1 : out;
                StrBuf sb;
                sb_init(&sb);
                sb_append(&sb, "{\"path\":");
                sb_append_json_str(&sb, out);
                sb_append(&sb, ",\"name\":");
                sb_append_json_str(&sb, name);
                sb_append_char(&sb, '}');
                enqueue_reply(c->id, sb.data);
                sb_free(&sb);
            } else {
                enqueue_reply(c->id, "");
            }
        } else {
            enqueue_reply(c->id, "");
        }
        free(out);
    } else if (strcmp(c->method, "media.pick") == 0 || strcmp(c->method, "media.scan") == 0) {
        media_pick_or_scan(c->id, c->method, c->args_raw);
    } else if (strcmp(c->method, "datePicker") == 0) {
        char* out = NULL;
        int rc = -1;
        if (find_in_path("zenity", bin, sizeof(bin))) {
            char* argv[] = { bin, "--calendar", "--date-format=%Y-%m-%d", NULL };
            rc = run_cmd_capture(argv, NULL, &out);
        }
        if (rc == 0 && out) {
            size_t len = strlen(out);
            while (len > 0 && (out[len - 1] == '\n' || out[len - 1] == '\r')) out[--len] = '\0';
            if (len > 0) {
                StrBuf sb;
                sb_init(&sb);
                sb_append(&sb, "{\"date\":");
                sb_append_json_str(&sb, out);
                sb_append_char(&sb, '}');
                enqueue_reply(c->id, sb.data);
                sb_free(&sb);
            } else enqueue_reply(c->id, "");
        } else {
            enqueue_reply(c->id, "");
        }
        free(out);
    } else if (strcmp(c->method, "timePicker") == 0) {
        char* init = json_get_string(c->args_raw, "initial");
        char* out = NULL;
        int rc = -1;
        if (find_in_path("zenity", bin, sizeof(bin))) {
            char* entry_arg = NULL;
            StrBuf ea; sb_init(&ea);
            sb_append(&ea, "--entry-text=");
            sb_append(&ea, (init && *init) ? init : "12:00");
            entry_arg = ea.data;
            char* argv[] = { bin, "--entry", "--title=Select time", "--text=Time (HH:MM)", entry_arg, NULL };
            rc = run_cmd_capture(argv, NULL, &out);
            free(entry_arg);
        }
        free(init);
        if (rc == 0 && out) {
            size_t len = strlen(out);
            while (len > 0 && (out[len - 1] == '\n' || out[len - 1] == '\r')) out[--len] = '\0';
            if (len > 0) {
                StrBuf sb; sb_init(&sb);
                sb_append(&sb, "{\"time\":"); sb_append_json_str(&sb, out); sb_append_char(&sb, '}');
                enqueue_reply(c->id, sb.data);
                sb_free(&sb);
            } else enqueue_reply(c->id, "");
        } else enqueue_reply(c->id, "");
        free(out);
    } else if (strcmp(c->method, "clipboard.get") == 0) {
        char* out = NULL;
        int rc = -1;
        if (getenv("WAYLAND_DISPLAY") && find_in_path("wl-paste", bin, sizeof(bin))) {
            char* argv[] = { bin, "-n", NULL };
            rc = run_cmd_capture(argv, NULL, &out);
        } else if (find_in_path("xclip", bin, sizeof(bin))) {
            char* argv[] = { bin, "-selection", "clipboard", "-o", NULL };
            rc = run_cmd_capture(argv, NULL, &out);
        } else if (find_in_path("xsel", bin, sizeof(bin))) {
            char* argv[] = { bin, "--clipboard", "--output", NULL };
            rc = run_cmd_capture(argv, NULL, &out);
        }
        StrBuf sb; sb_init(&sb);
        sb_append(&sb, "{\"text\":");
        sb_append_json_str(&sb, (rc == 0 && out) ? out : "");
        sb_append_char(&sb, '}');
        enqueue_reply(c->id, sb.data);
        sb_free(&sb);
        free(out);
    } else if (strcmp(c->method, "http") == 0) {
        char* url = json_get_string(c->args_raw, "url");
        char* method = json_get_string(c->args_raw, "method");
        char* body = json_get_string(c->args_raw, "body");
        int timeout_ms = json_get_int(c->args_raw, "timeout", 30000);
        int insecure = json_get_bool(c->args_raw, "insecure", 0);

        if (!url || !*url || !find_in_path("curl", bin, sizeof(bin))) {
            enqueue_reply(c->id, "{\"status\":0,\"error\":\"curl not available or missing url\"}");
        } else {
            char max_time[32];
            int sec = (timeout_ms + 999) / 1000;
            if (sec < 1) sec = 1;
            snprintf(max_time, sizeof(max_time), "%d", sec);

            char* argv[64];
            int ai = 0;
            argv[ai++] = bin;
            argv[ai++] = "-sS";
            argv[ai++] = "-w";
            argv[ai++] = "\n__DGN_STATUS__:%{http_code}";
            argv[ai++] = "--max-time";
            argv[ai++] = max_time;
            argv[ai++] = "-X";
            argv[ai++] = (method && *method) ? method : "GET";
            if (insecure) argv[ai++] = "-k";

            char* dyn_hdrs[24];
            int hi = 0;
            char* hdrs_raw = json_get_raw(c->args_raw, "headers");
            if (hdrs_raw && hdrs_raw[0] == '{') {
                const char* p = hdrs_raw + 1;
                while (*p && hi < 24 && ai + 2 < 58) {
                    p = skip_ws(p);
                    if (*p == '}' || !*p) break;
                    if (*p != '"') break;
                    const char* ks = p;
                    const char* ke = skip_json_string(p);
                    char* k = decode_json_string(ks, ke);
                    p = skip_ws(ke);
                    if (*p != ':') { free(k); break; }
                    p = skip_ws(p + 1);
                    const char* vs = p;
                    const char* ve = skip_json_value(p);
                    char* v = (*vs == '"') ? decode_json_string(vs, ve) : NULL;
                    if (v) {
                        StrBuf h; sb_init(&h);
                        sb_append(&h, k); sb_append(&h, ": "); sb_append(&h, v);
                        dyn_hdrs[hi] = h.data;
                        argv[ai++] = "-H";
                        argv[ai++] = dyn_hdrs[hi++];
                    }
                    free(k); free(v);
                    p = skip_ws(ve);
                    if (*p == ',') p++;
                }
            }
            free(hdrs_raw);

            int send_body = (body && strcmp(method ? method : "GET", "GET") != 0);
            if (send_body) {
                argv[ai++] = "--data-binary";
                argv[ai++] = "@-";
            }
            argv[ai++] = url;
            argv[ai] = NULL;

            char* out = NULL;
            int rc = run_cmd_capture(argv, send_body ? body : NULL, &out);
            for (int i = 0; i < hi; i++) free(dyn_hdrs[i]);

            if (rc != 0 || !out) {
                enqueue_reply(c->id, "{\"status\":0,\"error\":\"HTTP request failed\"}");
            } else {
                const char* marker = "\n__DGN_STATUS__:";
                char* pos = strstr(out, marker);
                int status = 0;
                if (pos) {
                    status = atoi(pos + strlen(marker));
                    *pos = '\0';
                }
                StrBuf sb; sb_init(&sb);
                char hdr[64];
                snprintf(hdr, sizeof(hdr), "{\"status\":%d,\"body\":", status);
                sb_append(&sb, hdr);
                sb_append_json_str(&sb, out);
                sb_append(&sb, ",\"headers\":{}}");
                enqueue_reply(c->id, sb.data);
                sb_free(&sb);
            }
            free(out);
        }
        free(url); free(method); free(body);
    }

    free(c->id);
    free(c->method);
    free(c->args_raw);
    free(c);
    return NULL;
}

static void spawn_async_platform(const char* id, const char* method, const char* args_raw) {
    AsyncCall* c = (AsyncCall*)calloc(1, sizeof(AsyncCall));
    c->id = strdup(id ? id : "");
    c->method = strdup(method ? method : "");
    c->args_raw = strdup(args_raw ? args_raw : "{}");
    pthread_t th;
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    if (pthread_create(&th, &attr, platform_worker_thread, c) != 0) {
        enqueue_reply(c->id, "");
        free(c->id); free(c->method); free(c->args_raw); free(c);
    }
    pthread_attr_destroy(&attr);
}

static void copy_to_clipboard_cli(const char* text) {
    char bin[PATH_MAX];
    if (getenv("WAYLAND_DISPLAY") && find_in_path("wl-copy", bin, sizeof(bin))) {
        char* argv[] = { bin, NULL };
        run_cmd_capture(argv, text ? text : "", NULL);
    } else if (find_in_path("xclip", bin, sizeof(bin))) {
        char* argv[] = { bin, "-selection", "clipboard", NULL };
        run_cmd_capture(argv, text ? text : "", NULL);
    } else if (find_in_path("xsel", bin, sizeof(bin))) {
        char* argv[] = { bin, "--clipboard", "--input", NULL };
        run_cmd_capture(argv, text ? text : "", NULL);
    }
}

static void handle_one_platform_call(const char* obj) {
    char* id = json_get_string(obj, "id");
    char* method = json_get_string(obj, "method");
    char* args_raw = json_get_raw(obj, "args");
    if (!id) id = strdup("");
    if (!method) method = strdup("");
    if (!args_raw) args_raw = strdup("{}");

    char bin[PATH_MAX];
    if (strcmp(method, "http") == 0 || strcmp(method, "pickFile") == 0 ||
        strcmp(method, "datePicker") == 0 || strcmp(method, "timePicker") == 0 ||
        strcmp(method, "clipboard.get") == 0 ||
        strcmp(method, "media.pick") == 0 || strcmp(method, "media.scan") == 0) {
        spawn_async_platform(id, method, args_raw);
    } else if (is_page_method(method)) {
        enqueue_page_call(id, method, args_raw);
    } else if (strcmp(method, "clipboard.set") == 0) {
        char* txt = json_get_string(args_raw, "text");
        copy_to_clipboard_cli(txt ? txt : "");
        free(txt);
    } else if (strcmp(method, "openUrl") == 0) {
        char* url = json_get_string(args_raw, "url");
        if (url && *url && find_in_path("xdg-open", bin, sizeof(bin))) {
            char* argv[] = { bin, url, NULL };
            spawn_detached(argv);
        }
        free(url);
        enqueue_reply(id, "true");
    } else if (strcmp(method, "share") == 0) {
        char* txt = json_get_string(args_raw, "text");
        copy_to_clipboard_cli(txt ? txt : "");
        free(txt);
        enqueue_toast("Copied to clipboard");
    } else if (strcmp(method, "toast") == 0) {
        char* msg = json_get_string(args_raw, "message");
        if (msg) enqueue_toast(msg);
        free(msg);
    } else if (strcmp(method, "notify") == 0) {
        char* title = json_get_string(args_raw, "title");
        char* body = json_get_string(args_raw, "body");
        if (find_in_path("notify-send", bin, sizeof(bin))) {
            char* argv[] = { bin, title ? title : "Notification", body ? body : "", NULL };
            spawn_detached(argv);
        } else {
            StrBuf sb; sb_init(&sb);
            if (title) sb_append(&sb, title);
            if (title && body && *body) sb_append(&sb, " — ");
            if (body) sb_append(&sb, body);
            enqueue_toast(sb.data);
            sb_free(&sb);
        }
        free(title); free(body);
    } else if (strcmp(method, "deviceInfo") == 0) {
        struct utsname u;
        memset(&u, 0, sizeof(u));
        uname(&u);
        char hostbuf[128] = "linux";
        gethostname(hostbuf, sizeof(hostbuf) - 1);
        StrBuf sb; sb_init(&sb);
        sb_append(&sb, "{\"platform\":\"linux\",\"model\":");
        sb_append_json_str(&sb, hostbuf);
        sb_append(&sb, ",\"manufacturer\":\"Linux\",\"release\":");
        sb_append_json_str(&sb, u.release[0] ? u.release : "Linux");
        sb_append_char(&sb, '}');
        enqueue_reply(id, sb.data);
        sb_free(&sb);
    } else if (strcmp(method, "permission.check") == 0 || strcmp(method, "permission.request") == 0) {
        enqueue_reply(id, "{\"granted\":true}");
    } else if (strcmp(method, "takePhoto") == 0 || strcmp(method, "location") == 0) {
        StrBuf sb; sb_init(&sb);
        sb_append(&sb, "{\"error\":\"");
        sb_append(&sb, method);
        sb_append(&sb, " is not available on Linux yet\"}");
        enqueue_reply(id, sb.data);
        sb_free(&sb);
    } else if (strcmp(method, "exit") == 0) {
        g_should_exit = 1;
    } else if (
        strcmp(method, "haptic") == 0 || strcmp(method, "vibrate") == 0 ||
        strcmp(method, "notify.cancel") == 0 || strcmp(method, "statusBar") == 0 ||
        strcmp(method, "orientation") == 0
    ) {
        /* Desktop no-ops */
    } else {
        int handled = 0;
        for (int i = 0; i < g_plugin_count; i++) {
            DragonLinuxPlugin* pl = g_plugins[i];
            if (pl && pl->name_prefix && strncmp(method, pl->name_prefix, strlen(pl->name_prefix)) == 0 && pl->handle) {
                if (pl->handle(pl, method, args_raw, id, plugin_reply_cb, NULL)) {
                    handled = 1;
                    break;
                }
            }
        }
        if (!handled) enqueue_reply(id, "");
    }

    free(id);
    free(method);
    free(args_raw);
}

static void drain_pending_replies_and_calls(void) {
    for (int round = 0; round < 4; round++) {
        ReplyNode* list = NULL;
        pthread_mutex_lock(&g_queue_mu);
        list = g_reply_head;
        g_reply_head = g_reply_tail = NULL;
        pthread_mutex_unlock(&g_queue_mu);

        int had_reply = 0;
        while (list) {
            ReplyNode* next = list->next;
            dgn_app_platform_result(list->id, list->json);
            free(list->id);
            free(list->json);
            free(list);
            list = next;
            had_reply = 1;
        }

        const char* calls = dgn_app_platform_calls();
        if (calls && strlen(calls) > 2) {
            char* copy = strdup(calls);
            const char* p = skip_ws(copy);
            if (p && *p == '[') {
                p++;
                while (*p) {
                    p = skip_ws(p);
                    if (*p == ']' || !*p) break;
                    const char* os = p;
                    const char* oe = skip_json_value(p);
                    if (*os == '{' && oe > os) {
                        size_t n = (size_t)(oe - os);
                        char* item = (char*)malloc(n + 1);
                        memcpy(item, os, n);
                        item[n] = '\0';
                        handle_one_platform_call(item);
                        free(item);
                    }
                    p = skip_ws(oe);
                    if (*p == ',') p++;
                }
            }
            free(copy);
        }
        if (!had_reply) break;
    }
}

/* ── tiny loopback HTTP server ─────────────────────────────────────────── */

static void url_decode(const char* src, char* dst, size_t dst_sz) {
    size_t j = 0;
    for (size_t i = 0; src[i] && j + 1 < dst_sz; i++) {
        if (src[i] == '%' && isxdigit((unsigned char)src[i + 1]) && isxdigit((unsigned char)src[i + 2])) {
            char hex[3] = { src[i + 1], src[i + 2], 0 };
            dst[j++] = (char)strtol(hex, NULL, 16);
            i += 2;
        } else if (src[i] == '+') {
            dst[j++] = ' ';
        } else {
            dst[j++] = src[i];
        }
    }
    dst[j] = '\0';
}

static const char* mime_for_path(const char* path) {
    const char* dot = strrchr(path, '.');
    if (!dot) return "application/octet-stream";
    if (strcmp(dot, ".html") == 0) return "text/html; charset=utf-8";
    if (strcmp(dot, ".css") == 0)  return "text/css; charset=utf-8";
    if (strcmp(dot, ".js") == 0)   return "application/javascript; charset=utf-8";
    if (strcmp(dot, ".json") == 0) return "application/json; charset=utf-8";
    if (strcmp(dot, ".ttf") == 0)  return "font/ttf";
    if (strcmp(dot, ".png") == 0)  return "image/png";
    if (strcmp(dot, ".jpg") == 0 || strcmp(dot, ".jpeg") == 0) return "image/jpeg";
    if (strcmp(dot, ".gif") == 0)  return "image/gif";
    if (strcmp(dot, ".webp") == 0) return "image/webp";
    if (strcmp(dot, ".svg") == 0)  return "image/svg+xml";
    return "application/octet-stream";
}

static void write_all(int fd, const void* buf, size_t len) {
    const char* p = (const char*)buf;
    while (len > 0) {
        ssize_t w = write(fd, p, len);
        if (w <= 0) break;
        p += w;
        len -= (size_t)w;
    }
}

static void send_response(int fd, int code, const char* status, const char* ctype, const void* body, size_t len) {
    char hdr[512];
    int n = snprintf(
        hdr, sizeof(hdr),
        "HTTP/1.1 %d %s\r\n"
        "Content-Type: %s\r\n"
        "Content-Length: %zu\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n\r\n",
        code, status, ctype, len
    );
    write_all(fd, hdr, (size_t)n);
    if (body && len > 0) write_all(fd, body, len);
}

static void send_file(int fd, const char* full_path) {
    FILE* f = fopen(full_path, "rb");
    if (!f) {
        send_response(fd, 404, "Not Found", "text/plain", "not found", 9);
        return;
    }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz < 0) { fclose(f); send_response(fd, 500, "Error", "text/plain", "read error", 10); return; }
    char* buf = (char*)malloc((size_t)sz + 1);
    size_t got = fread(buf, 1, (size_t)sz, f);
    fclose(f);
    send_response(fd, 200, "OK", mime_for_path(full_path), buf, got);
    free(buf);
}

static int query_param(const char* query, const char* key, char* out, size_t out_sz) {
    if (!query) return 0;
    size_t klen = strlen(key);
    const char* p = query;
    while (*p) {
        const char* amp = strchr(p, '&');
        size_t seg = amp ? (size_t)(amp - p) : strlen(p);
        if (seg > klen && strncmp(p, key, klen) == 0 && p[klen] == '=') {
            char* raw = (char*)malloc(seg - klen);
            memcpy(raw, p + klen + 1, seg - klen - 1);
            raw[seg - klen - 1] = '\0';
            url_decode(raw, out, out_sz);
            free(raw);
            return 1;
        }
        if (!amp) break;
        p = amp + 1;
    }
    return 0;
}

static int64_t now_ms_epoch(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return (int64_t)tv.tv_sec * 1000 + (int64_t)tv.tv_usec / 1000;
}


typedef struct { int fd; char path[PATH_MAX]; long long rs, re; int has_range; } MediaJob;

static const char* media_mime(const char* path) {
    const char* dot = strrchr(path, '.');
    if (!dot) return "application/octet-stream";
    char e[16]; size_t n = strlen(dot + 1);
    if (n >= sizeof(e)) return "application/octet-stream";
    for (size_t i = 0; i <= n; i++) e[i] = (char)tolower((unsigned char)dot[1 + i]);
    if (!strcmp(e, "mp3")) return "audio/mpeg";
    if (!strcmp(e, "flac")) return "audio/flac";
    if (!strcmp(e, "ogg") || !strcmp(e, "oga") || !strcmp(e, "opus")) return "audio/ogg";
    if (!strcmp(e, "m4a") || !strcmp(e, "aac")) return "audio/mp4";
    if (!strcmp(e, "wav")) return "audio/wav";
    if (!strcmp(e, "mp4") || !strcmp(e, "m4v")) return "video/mp4";
    if (!strcmp(e, "webm")) return "video/webm";
    if (!strcmp(e, "mkv")) return "video/x-matroska";
    if (!strcmp(e, "mov")) return "video/quicktime";
    if (!strcmp(e, "ogv")) return "video/ogg";
    if (!strcmp(e, "vtt")) return "text/vtt";
    if (!strcmp(e, "srt") || !strcmp(e, "ass") || !strcmp(e, "ssa")) return "text/plain; charset=utf-8";
    return "application/octet-stream";
}

/* Streams one (partial) file response on its own thread so a paused <video> never stalls the server loop. */
static void* media_thread(void* arg) {
    MediaJob* j = (MediaJob*)arg;
    int fd = j->fd;
    struct timeval tv = { 15, 0 };
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    FILE* f = fopen(j->path, "rb");
    struct stat st;
    if (!f || fstat(fileno(f), &st) != 0 || !S_ISREG(st.st_mode)) {
        if (f) fclose(f);
        send_response(fd, 404, "Not Found", "text/plain", "not found", 9);
        close(fd); free(j); return NULL;
    }
    long long size = (long long)st.st_size;
    long long a = 0, b = size - 1;
    int partial = 0;
    if (j->has_range) {
        a = j->rs >= 0 ? j->rs : 0;
        if (j->rs < 0 && j->re > 0) { a = size - j->re; if (a < 0) a = 0; b = size - 1; }  /* suffix range */
        else if (j->re >= 0) b = j->re < size - 1 ? j->re : size - 1;
        if (j->rs >= 0 && j->re < 0 && b - a > 8 * 1024 * 1024) b = a + 8 * 1024 * 1024 - 1;
        partial = 1;
    }
    if (size == 0 || a >= size || a > b) {
        char h[200];
        int n = snprintf(h, sizeof(h), "HTTP/1.1 416 Range Not Satisfiable\r\nContent-Range: bytes */%lld\r\nContent-Length: 0\r\nConnection: close\r\n\r\n", size);
        write_all(fd, h, (size_t)n);
        fclose(f); close(fd); free(j); return NULL;
    }
    char h[512];
    int n;
    if (partial) n = snprintf(h, sizeof(h), "HTTP/1.1 206 Partial Content\r\nContent-Type: %s\r\nAccept-Ranges: bytes\r\nContent-Range: bytes %lld-%lld/%lld\r\nContent-Length: %lld\r\nConnection: close\r\n\r\n", media_mime(j->path), a, b, size, b - a + 1);
    else n = snprintf(h, sizeof(h), "HTTP/1.1 200 OK\r\nContent-Type: %s\r\nAccept-Ranges: bytes\r\nContent-Length: %lld\r\nConnection: close\r\n\r\n", media_mime(j->path), size);
    write_all(fd, h, (size_t)n);
    fseeko(f, (off_t)a, SEEK_SET);
    char* buf = (char*)malloc(65536);
    long long left = b - a + 1;
    while (left > 0 && buf) {
        size_t want = left > 65536 ? 65536 : (size_t)left;
        size_t got = fread(buf, 1, want, f);
        if (got == 0) break;
        size_t off = 0;
        while (off < got) {
            ssize_t w = send(fd, buf + off, got - off, MSG_NOSIGNAL);
            if (w <= 0) { left = 0; got = 0; break; }
            off += (size_t)w;
        }
        left -= (long long)got;
    }
    free(buf); fclose(f); close(fd); free(j);
    return NULL;
}

static void serve_media(int fd, const char* path, const char* headers, size_t hdr_len) {
    if (!has_ext(path, AUDIO_EXTS " " VIDEO_EXTS " srt vtt ass ssa")) {
        send_response(fd, 403, "Forbidden", "text/plain", "not a media file", 16);
        return;
    }
    MediaJob* j = (MediaJob*)calloc(1, sizeof(MediaJob));
    j->fd = dup(fd);
    snprintf(j->path, sizeof(j->path), "%s", path);
    j->rs = -1; j->re = -1;
    const char* p = headers; const char* end = headers + hdr_len;
    while (p < end) {
        const char* nl = strstr(p, "\r\n");
        if (!nl || nl >= end) break;
        if ((size_t)(nl - p) > 12 && strncasecmp(p, "Range: bytes=", 13) == 0) {
            const char* v = p + 13;
            j->has_range = 1;
            if (*v == '-') { j->rs = -1; j->re = strtoll(v + 1, NULL, 10); if (j->re <= 0) j->has_range = 0; }
            else { j->rs = strtoll(v, NULL, 10); const char* d = strchr(v, '-'); j->re = (d && d[1] >= '0' && d[1] <= '9') ? strtoll(d + 1, NULL, 10) : -1; }
            break;
        }
        p = nl + 2;
    }
    pthread_t th; pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    if (j->fd < 0 || pthread_create(&th, &attr, media_thread, j) != 0) {
        if (j->fd >= 0) close(j->fd);
        free(j);
        send_response(fd, 500, "Error", "text/plain", "busy", 4);
    }
}

static void handle_client(int fd) {
    char* req = NULL;
    size_t cap = 8192, len = 0;
    req = (char*)malloc(cap);
    size_t hdr_end = 0;
    size_t content_len = 0;

    for (;;) {
        if (len + 4096 >= cap) {
            cap *= 2;
            if (cap > (16u << 20)) break;
            req = (char*)realloc(req, cap);
        }
        ssize_t r = read(fd, req + len, cap - len - 1);
        if (r <= 0) break;
        len += (size_t)r;
        req[len] = '\0';
        if (hdr_end == 0) {
            char* sep = strstr(req, "\r\n\r\n");
            if (sep) {
                hdr_end = (size_t)(sep - req) + 4;
                char* cl = strstr(req, "Content-Length:");
                if (!cl) cl = strstr(req, "content-length:");
                if (cl && cl < sep) content_len = (size_t)strtoul(cl + 15, NULL, 10);
            }
        }
        if (hdr_end > 0 && len >= hdr_end + content_len) break;
    }

    if (hdr_end == 0) { free(req); return; }

    char method[16] = {0}, target[2048] = {0};
    sscanf(req, "%15s %2047s", method, target);

    char* qmark = strchr(target, '?');
    const char* query = NULL;
    if (qmark) { *qmark = '\0'; query = qmark + 1; }
    const char* body = req + hdr_end;

    /* Check auth token (header X-Dragon-Token or query ?token=). */
    char tok[128] = {0};
    int authed = 0;
    if (query_param(query, "token", tok, sizeof(tok)) && strcmp(tok, g_token) == 0) {
        authed = 1;
    } else {
        const char* p = req;
        const char* end = req + hdr_end;
        while (p < end) {
            const char* nl = strstr(p, "\r\n");
            if (!nl || nl >= end) break;
            if ((size_t)(nl - p) > 15 &&
                (strncmp(p, "X-Dragon-Token:", 15) == 0 || strncmp(p, "x-dragon-token:", 15) == 0)) {
                const char* v = p + 15;
                while (v < nl && (*v == ' ' || *v == '\t')) v++;
                size_t vn = (size_t)(nl - v);
                if (vn == strlen(g_token) && memcmp(v, g_token, vn) == 0) {
                    authed = 1;
                    break;
                }
            }
            p = nl + 2;
        }
    }

    if (strcmp(method, "GET") == 0 && strcmp(target, "/icons.ttf") == 0) {
        char p[PATH_MAX + 96];
        snprintf(p, sizeof(p), "%s/MaterialIcons-Regular.ttf", g_resources_dir);
        send_file(fd, p);
        free(req);
        return;
    }
    if (strcmp(method, "GET") == 0 && strncmp(target, "/asset/", 7) == 0) {
        char rel[PATH_MAX];
        url_decode(target + 7, rel, sizeof(rel));
        if (strstr(rel, "..")) {
            send_response(fd, 403, "Forbidden", "text/plain", "forbidden", 9);
        } else {
            char p[PATH_MAX * 2 + 64];
            snprintf(p, sizeof(p), "%s/assets/%s", g_resources_dir, rel);
            send_file(fd, p);
        }
        free(req);
        return;
    }

    if (!authed) {
        send_response(fd, 403, "Forbidden", "text/plain", "unauthorized", 12);
        free(req);
        return;
    }

    drain_pending_replies_and_calls();

    if (strcmp(method, "GET") == 0 && (strcmp(target, "/") == 0 || strcmp(target, "/index.html") == 0)) {
        char p[PATH_MAX + 96];
        snprintf(p, sizeof(p), "%s/renderer.html", g_resources_dir);
        send_file(fd, p);
    } else if (strcmp(method, "GET") == 0 && strcmp(target, "/file") == 0) {
        char fp[PATH_MAX];
        if (query_param(query, "path", fp, sizeof(fp)) && fp[0]) send_file(fd, fp);
        else send_response(fd, 404, "Not Found", "text/plain", "not found", 9);
    } else if (strcmp(method, "GET") == 0 && strcmp(target, "/media") == 0) {
        char fp[PATH_MAX];
        if (query_param(query, "path", fp, sizeof(fp)) && fp[0]) serve_media(fd, fp, req, hdr_end);
        else send_response(fd, 404, "Not Found", "text/plain", "not found", 9);
    } else if (strcmp(method, "GET") == 0 && strcmp(target, "/api/pcalls") == 0) {
        PageCall* list;
        pthread_mutex_lock(&g_queue_mu);
        list = g_pc_head; g_pc_head = g_pc_tail = NULL;
        pthread_mutex_unlock(&g_queue_mu);
        StrBuf sb; sb_init(&sb);
        sb_append_char(&sb, '[');
        int first = 1;
        while (list) {
            PageCall* n = list; list = n->next;
            if (!first) sb_append_char(&sb, ',');
            first = 0;
            sb_append(&sb, "{\"id\":"); sb_append_json_str(&sb, n->id);
            sb_append(&sb, ",\"method\":"); sb_append_json_str(&sb, n->method);
            sb_append(&sb, ",\"args\":"); sb_append(&sb, n->args_raw);
            sb_append_char(&sb, '}');
            free(n->id); free(n->method); free(n->args_raw); free(n);
        }
        sb_append_char(&sb, ']');
        send_response(fd, 200, "OK", "application/json", sb.data, sb.len);
        sb_free(&sb);
    } else if (strcmp(method, "POST") == 0 && strcmp(target, "/api/presult") == 0) {
        char rid[256];
        if (query_param(query, "id", rid, sizeof(rid))) enqueue_reply(rid, body[0] ? body : "null");
        drain_pending_replies_and_calls();
        send_response(fd, 200, "OK", "text/plain", "ok", 2);
    } else if (strcmp(method, "GET") == 0 && strcmp(target, "/api/frame") == 0) {
        const char* frame = dgn_app_render();
        char* frame_copy = strdup(frame ? frame : "{}");
        drain_pending_replies_and_calls();
        send_response(fd, 200, "OK", "application/json", frame_copy, strlen(frame_copy));
        free(frame_copy);
    } else if (strcmp(method, "POST") == 0 && strcmp(target, "/api/event") == 0) {
        dgn_app_event(body);
        drain_pending_replies_and_calls();
        send_response(fd, 200, "OK", "text/plain", "ok", 2);
    } else if (strcmp(method, "POST") == 0 && strcmp(target, "/api/back") == 0) {
        dgn_app_back();
        drain_pending_replies_and_calls();
        send_response(fd, 200, "OK", "text/plain", "ok", 2);
    } else if (strcmp(method, "POST") == 0 && strcmp(target, "/api/media") == 0) {
        dgn_app_set_media(body);
        send_response(fd, 200, "OK", "text/plain", "ok", 2);
    } else if (strcmp(method, "POST") == 0 && strcmp(target, "/api/lifecycle") == 0) {
        dgn_app_lifecycle(body);
        send_response(fd, 200, "OK", "text/plain", "ok", 2);
    } else if (strcmp(method, "POST") == 0 && strcmp(target, "/api/close") == 0) {
        g_should_exit = 1;
        send_response(fd, 200, "OK", "text/plain", "bye", 3);
    } else if (strcmp(method, "POST") == 0 && strcmp(target, "/api/tick") == 0) {
        int64_t now = body[0] ? (int64_t)strtoll(body, NULL, 10) : now_ms_epoch();
        int64_t next = dgn_app_tick(now);
        int dirty = dgn_app_is_dirty();
        drain_pending_replies_and_calls();
        if (dgn_app_is_dirty()) dirty = 1;

        StrBuf sb; sb_init(&sb);
        char head[128];
        snprintf(head, sizeof(head), "{\"next\":%lld,\"dirty\":%s,\"exit\":%s,\"toasts\":[",
                 (long long)next, dirty ? "true" : "false", g_should_exit ? "true" : "false");
        sb_append(&sb, head);

        pthread_mutex_lock(&g_queue_mu);
        for (int i = 0; i < g_toast_count; i++) {
            if (i > 0) sb_append_char(&sb, ',');
            sb_append_json_str(&sb, g_toasts[i]);
            free(g_toasts[i]);
        }
        g_toast_count = 0;
        pthread_mutex_unlock(&g_queue_mu);

        sb_append(&sb, "]}");
        send_response(fd, 200, "OK", "application/json", sb.data, sb.len);
        sb_free(&sb);
    } else {
        send_response(fd, 404, "Not Found", "text/plain", "not found", 9);
    }
    free(req);
}

static void generate_token(void) {
    unsigned char raw[16];
    int fd = open("/dev/urandom", O_RDONLY);
    if (fd >= 0) {
        ssize_t n = read(fd, raw, sizeof(raw));
        (void)n;
        close(fd);
    } else {
        srand((unsigned int)now_ms_epoch() ^ (unsigned int)getpid());
        for (int i = 0; i < 16; i++) raw[i] = (unsigned char)(rand() & 0xff);
    }
    static const char hex[] = "0123456789abcdef";
    for (int i = 0; i < 16; i++) {
        g_token[i * 2] = hex[raw[i] >> 4];
        g_token[i * 2 + 1] = hex[raw[i] & 0x0f];
    }
    g_token[32] = '\0';
}

static void find_resources_dir(void) {
    char exe[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (n > 0) {
        exe[n] = '\0';
        char* slash = strrchr(exe, '/');
        if (slash) *slash = '\0';
        snprintf(g_resources_dir, sizeof(g_resources_dir), "%s/resources", exe);
        struct stat st;
        if (stat(g_resources_dir, &st) == 0 && S_ISDIR(st.st_mode)) return;
        snprintf(g_resources_dir, sizeof(g_resources_dir), "%s/../resources", exe);
        if (stat(g_resources_dir, &st) == 0 && S_ISDIR(st.st_mode)) return;
    }
    snprintf(g_resources_dir, sizeof(g_resources_dir), "resources");
}

static void launch_app_window(int port) {
    char url[256];
    snprintf(url, sizeof(url), "http://127.0.0.1:%d/?token=%s", port, g_token);

    if (getenv("DRAGON_HEADLESS") != NULL) {
        printf("Dragon Linux app (browser backend) listening at %s\n", url);
        fflush(stdout);
        return;
    }

    const char* browsers[] = {
        "chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
        "brave-browser", "microsoft-edge", NULL
    };
    char bin[PATH_MAX];
    for (int i = 0; browsers[i]; i++) {
        if (find_in_path(browsers[i], bin, sizeof(bin))) {
            char app_flag[320];
            char size_flag[64];
            char prof_flag[PATH_MAX + 32];
            snprintf(app_flag, sizeof(app_flag), "--app=%s", url);
            snprintf(size_flag, sizeof(size_flag), "--window-size=%d,%d", DRAGON_APP_WIDTH, DRAGON_APP_HEIGHT);
            snprintf(prof_flag, sizeof(prof_flag), "--user-data-dir=%s/browser_profile", g_docs_dir);

            pid_t pid = fork();
            if (pid == 0) {
                int devnull = open("/dev/null", O_RDWR);
                if (devnull >= 0) {
                    dup2(devnull, STDIN_FILENO);
                    dup2(devnull, STDOUT_FILENO);
                    dup2(devnull, STDERR_FILENO);
                    close(devnull);
                }
                char* argv[] = { bin, app_flag, size_flag, "--new-window", prof_flag, NULL };
                execv(bin, argv);
                _exit(127);
            }
            g_browser_pid = pid;
            return;
        }
    }

    if (find_in_path("xdg-open", bin, sizeof(bin))) {
        char* argv[] = { bin, url, NULL };
        spawn_detached(argv);
    } else {
        printf("Open in your browser: %s\n", url);
        fflush(stdout);
    }
}

static void on_signal(int sig) {
    (void)sig;
    g_should_exit = 1;
}

int main(void) {
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);
    signal(SIGPIPE, SIG_IGN);

    generate_token();
    find_resources_dir();

    const char* xdg = getenv("XDG_DATA_HOME");
    const char* home = getenv("HOME");
    if (xdg && *xdg) {
        snprintf(g_docs_dir, sizeof(g_docs_dir), "%s/%s/dragon_docs", xdg, DRAGON_APP_NAME);
    } else if (home && *home) {
        snprintf(g_docs_dir, sizeof(g_docs_dir), "%s/.local/share/%s/dragon_docs", home, DRAGON_APP_NAME);
    } else {
        snprintf(g_docs_dir, sizeof(g_docs_dir), "/tmp/%s_dragon_docs", DRAGON_APP_NAME);
    }
    mkdir_p(g_docs_dir);

    DragonPluginContext pctx = { g_docs_dir, NULL };
    g_plugin_count = dragon_plugins_create(&pctx, g_plugins, MAX_PLUGINS);

    char media[512];
    snprintf(
        media, sizeof(media),
        "{\"width\":%d,\"height\":%d,\"pixelRatio\":1,\"top\":0,\"bottom\":0,\"left\":0,\"right\":0,\"keyboard\":0,\"brightness\":\"light\",\"textScale\":1.0,\"locale\":\"en_US\"}",
        DRAGON_APP_WIDTH, DRAGON_APP_HEIGHT
    );
    const char* err = dgn_app_init(g_docs_dir, media);
    if (err && *err) {
        fprintf(stderr, "Dragon init error: %s\n", err);
    }
    drain_pending_replies_and_calls();

    int srv = socket(AF_INET, SOCK_STREAM, 0);
    if (srv < 0) { perror("socket"); return 1; }
    int one = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = 0;

    if (bind(srv, (struct sockaddr*)&addr, sizeof(addr)) != 0 || listen(srv, 16) != 0) {
        perror("bind/listen");
        close(srv);
        return 1;
    }

    socklen_t alen = sizeof(addr);
    getsockname(srv, (struct sockaddr*)&addr, &alen);
    int port = ntohs(addr.sin_port);

    launch_app_window(port);

    struct pollfd pfd = { srv, POLLIN, 0 };
    while (!g_should_exit) {
        int rc = poll(&pfd, 1, 100);
        if (rc > 0 && (pfd.revents & POLLIN)) {
            int cfd = accept(srv, NULL, NULL);
            if (cfd >= 0) {
                handle_client(cfd);
                close(cfd);
            }
        }
        drain_pending_replies_and_calls();
        if (g_browser_pid > 0) {
            int st = 0;
            if (waitpid(g_browser_pid, &st, WNOHANG) == g_browser_pid) {
                g_browser_pid = -1;
                break;
            }
        }
    }

    dgn_app_lifecycle("detached");
    close(srv);
    for (int i = 0; i < g_plugin_count; i++) {
        if (g_plugins[i] && g_plugins[i]->destroy) g_plugins[i]->destroy(g_plugins[i]);
    }
    return 0;
}
