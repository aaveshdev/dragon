#include "dragon_host_gtk.h"
#include "dragon_platform_gtk.h"
#include "dragon_app.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct DragonHostGtk {
    GtkWindow*          window;
    DragonPlatformGtk*  platform;
    DragonFrameCallback on_frame;
    DragonToastCallback on_toast;
    void*               user_data;
    char*               docs_dir;
    char*               last_frame;
    char*               last_media;
    guint               timer_id;
    gboolean            started;
    gboolean            fatal;
    gboolean            destroyed;
};

static char* make_error_frame(const char* err) {
    GString* s = g_string_new("{\"v\":1,\"error\":\"");
    for (const char* p = err ? err : "Unknown error"; *p; p++) {
        switch (*p) {
            case '"':  g_string_append(s, "\\\""); break;
            case '\\': g_string_append(s, "\\\\"); break;
            case '\n': g_string_append(s, "\\n");  break;
            case '\r': g_string_append(s, "\\r");  break;
            case '\t': g_string_append(s, "\\t");  break;
            default:
                if ((unsigned char)*p < 0x20) {
                    g_string_append_printf(s, "\\u%04x", (unsigned char)*p);
                } else {
                    g_string_append_c(s, *p);
                }
                break;
        }
    }
    g_string_append(s, "\"}");
    return g_string_free(s, FALSE);
}

static void host_refresh(DragonHostGtk* h, gboolean force) {
    if (!h || h->fatal || h->destroyed) return;
    const char* txt = dgn_app_render();
    if (!txt) txt = "";
    if (!force && h->last_frame && strcmp(h->last_frame, txt) == 0) {
        return;
    }
    g_free(h->last_frame);
    h->last_frame = g_strdup(txt);
    if (h->on_frame) {
        h->on_frame(h->user_data, h->last_frame);
    }
}

static void host_drain_platform(DragonHostGtk* h) {
    if (!h || h->fatal || h->destroyed) return;
    const char* calls = dgn_app_platform_calls();
    if (!calls || strlen(calls) <= 2) return;
    char* copy = g_strdup(calls);
    dragon_platform_handle_calls(h->platform, copy);
    g_free(copy);
}

static gboolean host_tick_cb(gpointer data);

static void host_schedule_tick(DragonHostGtk* h, guint delay_ms) {
    if (!h || h->destroyed || h->fatal) return;
    if (h->timer_id != 0) {
        g_source_remove(h->timer_id);
        h->timer_id = 0;
    }
    h->timer_id = g_timeout_add(delay_ms, host_tick_cb, h);
}

static gboolean host_tick_cb(gpointer data) {
    DragonHostGtk* h = (DragonHostGtk*)data;
    h->timer_id = 0;
    if (h->destroyed || h->fatal) return G_SOURCE_REMOVE;

    int64_t now_ms = g_get_real_time() / 1000;
    int64_t next = dgn_app_tick(now_ms);
    if (dgn_app_is_dirty()) {
        host_refresh(h, FALSE);
    }
    host_drain_platform(h);

    guint delay = (next >= 0 && next < 100) ? (guint)(next < 8 ? 8 : next) : 100;
    host_schedule_tick(h, delay);
    return G_SOURCE_REMOVE;
}

DragonHostGtk* dragon_host_new(
    GtkWindow* window,
    const char* app_name,
    DragonFrameCallback on_frame,
    DragonToastCallback on_toast,
    void* user_data
) {
    DragonHostGtk* h = g_new0(DragonHostGtk, 1);
    h->window = window;
    h->on_frame = on_frame;
    h->on_toast = on_toast;
    h->user_data = user_data;

    const char* data_dir = g_get_user_data_dir();
    h->docs_dir = g_build_filename(data_dir, app_name && *app_name ? app_name : "dragon_app", "dragon_docs", NULL);
    g_mkdir_with_parents(h->docs_dir, 0700);

    h->platform = dragon_platform_new(h, window, h->docs_dir);
    return h;
}

void dragon_host_free(DragonHostGtk* h) {
    if (!h) return;
    h->destroyed = TRUE;
    if (h->timer_id != 0) {
        g_source_remove(h->timer_id);
        h->timer_id = 0;
    }
    dragon_platform_free(h->platform);
    g_free(h->docs_dir);
    g_free(h->last_frame);
    g_free(h->last_media);
    g_free(h);
}

void dragon_host_start(DragonHostGtk* h, const char* media_json) {
    if (!h || h->destroyed) return;
    if (h->started) {
        if (media_json && *media_json) {
            dragon_host_set_media(h, media_json);
        }
        host_refresh(h, TRUE);
        return;
    }
    h->started = TRUE;
    g_free(h->last_media);
    h->last_media = g_strdup(media_json ? media_json : "");

    const char* err = dgn_app_init(h->docs_dir, h->last_media);
    if (err && *err) {
        h->fatal = TRUE;
        char* ef = make_error_frame(err);
        if (h->on_frame) h->on_frame(h->user_data, ef);
        g_free(ef);
        return;
    }
    host_refresh(h, TRUE);
    host_drain_platform(h);
    host_schedule_tick(h, 16);
}

void dragon_host_event(DragonHostGtk* h, const char* payload) {
    if (!h || !h->started || h->fatal || h->destroyed || !payload || !*payload) return;
    dgn_app_event(payload);
    host_refresh(h, FALSE);
    host_drain_platform(h);
}

void dragon_host_back(DragonHostGtk* h) {
    if (!h || !h->started || h->fatal || h->destroyed) return;
    dgn_app_back();
    host_refresh(h, FALSE);
    host_drain_platform(h);
}

void dragon_host_set_media(DragonHostGtk* h, const char* media_json) {
    if (!h || !h->started || h->fatal || h->destroyed || !media_json) return;
    if (h->last_media && strcmp(h->last_media, media_json) == 0) return;
    g_free(h->last_media);
    h->last_media = g_strdup(media_json);
    dgn_app_set_media(media_json);
    host_refresh(h, FALSE);
}

void dragon_host_lifecycle(DragonHostGtk* h, const char* state) {
    if (!h || !h->started || h->fatal || h->destroyed || !state) return;
    dgn_app_lifecycle(state);
    if (strcmp(state, "resumed") == 0) {
        host_refresh(h, FALSE);
    }
}

typedef struct {
    DragonHostGtk* host;
    char*          id;
    char*          json;
} AsyncReplyData;

static gboolean deliver_reply_idle(gpointer data) {
    AsyncReplyData* r = (AsyncReplyData*)data;
    if (r->host && !r->host->destroyed && !r->host->fatal && r->host->started) {
        dgn_app_platform_result(r->id ? r->id : "", r->json ? r->json : "");
        host_refresh(r->host, FALSE);
        host_drain_platform(r->host);
    }
    g_free(r->id);
    g_free(r->json);
    g_free(r);
    return G_SOURCE_REMOVE;
}

void dragon_host_reply_async(DragonHostGtk* host, const char* id, const char* result_json) {
    if (!host || host->destroyed) return;
    AsyncReplyData* r = g_new0(AsyncReplyData, 1);
    r->host = host;
    r->id = g_strdup(id ? id : "");
    r->json = g_strdup(result_json ? result_json : "");
    g_idle_add(deliver_reply_idle, r);
}

typedef struct {
    DragonHostGtk* host;
    char*          msg;
} AsyncToastData;

static gboolean deliver_toast_idle(gpointer data) {
    AsyncToastData* t = (AsyncToastData*)data;
    if (t->host && !t->host->destroyed && t->host->on_toast && t->msg) {
        t->host->on_toast(t->host->user_data, t->msg);
    }
    g_free(t->msg);
    g_free(t);
    return G_SOURCE_REMOVE;
}

void dragon_host_show_toast(DragonHostGtk* host, const char* message) {
    if (!host || host->destroyed || !message) return;
    AsyncToastData* t = g_new0(AsyncToastData, 1);
    t->host = host;
    t->msg = g_strdup(message);
    g_idle_add(deliver_toast_idle, t);
}
