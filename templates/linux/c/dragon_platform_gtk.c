#include "dragon_platform_gtk.h"
#include "dragon_json.h"
#include "dragon_plugin.h"

#include <libsoup/soup.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/utsname.h>
#include <unistd.h>

#define MAX_LINUX_PLUGINS 32

struct DragonPlatformGtk {
    DragonHostGtk*     host;
    GtkWindow*         window;
    char*              docs_dir;
    SoupSession*       soup;
    DragonLinuxPlugin* plugins[MAX_LINUX_PLUGINS];
    int                plugin_count;
};

static char* json_quote(const char* s) {
    GString* out = g_string_new("\"");
    if (s) {
        for (const char* p = s; *p; p++) {
            switch (*p) {
                case '"':  g_string_append(out, "\\\""); break;
                case '\\': g_string_append(out, "\\\\"); break;
                case '\b': g_string_append(out, "\\b");  break;
                case '\f': g_string_append(out, "\\f");  break;
                case '\n': g_string_append(out, "\\n");  break;
                case '\r': g_string_append(out, "\\r");  break;
                case '\t': g_string_append(out, "\\t");  break;
                default:
                    if ((unsigned char)*p < 0x20) {
                        g_string_append_printf(out, "\\u%04x", (unsigned char)*p);
                    } else {
                        g_string_append_c(out, *p);
                    }
                    break;
            }
        }
    }
    g_string_append_c(out, '"');
    return g_string_free(out, FALSE);
}

static void plugin_reply_bridge(void* ud, const char* id, const char* result_json) {
    DragonPlatformGtk* p = (DragonPlatformGtk*)ud;
    dragon_host_reply_async(p->host, id, result_json ? result_json : "");
}

/* ── HTTP via libsoup (3.0 or 2.4) ─────────────────────────────────────── */

typedef struct {
    DragonPlatformGtk* platform;
    char*              id;
    SoupMessage*       msg;
} HttpReqCtx;

typedef struct {
    SoupMessage* msg;
    char*        content_type;
} HeaderIterCtx;

static void on_req_header(const char* key, const char* val_raw, void* ud) {
    HeaderIterCtx* hctx = (HeaderIterCtx*)ud;
    if (!val_raw || val_raw[0] != '"') return;
    char* val = dgn_json_decode_string_slice(val_raw, val_raw + strlen(val_raw));
    if (!val) return;
    if (g_ascii_strcasecmp(key, "Content-Type") == 0) {
        g_free(hctx->content_type);
        hctx->content_type = g_strdup(val);
    }
#ifndef DGN_SOUP2
    soup_message_headers_replace(soup_message_get_request_headers(hctx->msg), key, val);
#else
    soup_message_headers_replace(hctx->msg->request_headers, key, val);
#endif
    free(val);
}

static void on_body_part(const char* item_raw, void* ud) {
    GByteArray* body_buf = (GByteArray*)ud;
    char* text = dgn_json_get_string(item_raw, "text");
    char* b64 = dgn_json_get_string(item_raw, "base64");
    if (text) {
        g_byte_array_append(body_buf, (const guint8*)text, (guint)strlen(text));
    } else if (b64) {
        gsize dlen = 0;
        guchar* dec = g_base64_decode(b64, &dlen);
        if (dec && dlen > 0) g_byte_array_append(body_buf, dec, (guint)dlen);
        g_free(dec);
    }
    free(text);
    free(b64);
}

static void append_header_json(const char* name, const char* value, gpointer ud) {
    GString* hdrs = (GString*)ud;
    if (hdrs->len > 1) g_string_append_c(hdrs, ',');
    char* qk = json_quote(name);
    char* qv = json_quote(value);
    g_string_append(hdrs, qk);
    g_string_append_c(hdrs, ':');
    g_string_append(hdrs, qv);
    g_free(qk);
    g_free(qv);
}

#ifndef DGN_SOUP2
static gboolean accept_any_cert(SoupMessage* msg, GTlsCertificate* cert, GTlsCertificateFlags errors, gpointer ud) {
    (void)msg; (void)cert; (void)errors; (void)ud;
    return TRUE;
}

static void on_http_finished(GObject* source, GAsyncResult* res, gpointer ud) {
    HttpReqCtx* ctx = (HttpReqCtx*)ud;
    GError* err = NULL;
    GBytes* bytes = soup_session_send_and_read_finish(SOUP_SESSION(source), res, &err);

    if (err) {
        char* qe = json_quote(err->message);
        char* out = g_strdup_printf("{\"status\":0,\"error\":%s}", qe);
        dragon_host_reply_async(ctx->platform->host, ctx->id, out);
        g_free(out);
        g_free(qe);
        g_error_free(err);
    } else {
        guint status = soup_message_get_status(ctx->msg);
        gsize len = 0;
        const char* raw = bytes ? (const char*)g_bytes_get_data(bytes, &len) : "";
        char* body_str = g_strndup(raw ? raw : "", len);
        char* qb = json_quote(body_str);

        GString* hdrs = g_string_new("{");
        SoupMessageHeaders* rh = soup_message_get_response_headers(ctx->msg);
        if (rh) soup_message_headers_foreach(rh, append_header_json, hdrs);
        g_string_append_c(hdrs, '}');

        char* out = g_strdup_printf("{\"status\":%u,\"body\":%s,\"headers\":%s}", status, qb, hdrs->str);
        dragon_host_reply_async(ctx->platform->host, ctx->id, out);

        g_free(out);
        g_string_free(hdrs, TRUE);
        g_free(qb);
        g_free(body_str);
        if (bytes) g_bytes_unref(bytes);
    }

    g_object_unref(ctx->msg);
    g_free(ctx->id);
    g_free(ctx);
}
#else
static void on_http_finished_soup2(SoupSession* session, SoupMessage* msg, gpointer ud) {
    (void)session;
    HttpReqCtx* ctx = (HttpReqCtx*)ud;
    if (msg->status_code < 100) {
        char* qe = json_quote(msg->reason_phrase ? msg->reason_phrase : "HTTP error");
        char* out = g_strdup_printf("{\"status\":0,\"error\":%s}", qe);
        dragon_host_reply_async(ctx->platform->host, ctx->id, out);
        g_free(out);
        g_free(qe);
    } else {
        char* body_str = g_strndup(msg->response_body->data ? msg->response_body->data : "", (gsize)msg->response_body->length);
        char* qb = json_quote(body_str);
        GString* hdrs = g_string_new("{");
        if (msg->response_headers) soup_message_headers_foreach(msg->response_headers, append_header_json, hdrs);
        g_string_append_c(hdrs, '}');
        char* out = g_strdup_printf("{\"status\":%u,\"body\":%s,\"headers\":%s}", msg->status_code, qb, hdrs->str);
        dragon_host_reply_async(ctx->platform->host, ctx->id, out);
        g_free(out);
        g_string_free(hdrs, TRUE);
        g_free(qb);
        g_free(body_str);
    }
    g_free(ctx->id);
    g_free(ctx);
}
#endif

static void handle_http(DragonPlatformGtk* p, const char* id, const char* args_json) {
    char* method = dgn_json_get_string(args_json, "method");
    char* url = dgn_json_get_string(args_json, "url");
    if (!url || !*url) {
        dragon_host_reply_async(p->host, id, "{\"status\":0,\"error\":\"missing url\"}");
        free(method);
        free(url);
        return;
    }

    SoupMessage* msg = soup_message_new(method && *method ? method : "GET", url);
    if (!msg) {
        dragon_host_reply_async(p->host, id, "{\"status\":0,\"error\":\"invalid url\"}");
        free(method);
        free(url);
        return;
    }

    HeaderIterCtx hctx = { msg, NULL };
    char* headers_raw = dgn_json_get_raw(args_json, "headers");
    if (headers_raw && headers_raw[0] == '{') {
        dgn_json_foreach_object(headers_raw, on_req_header, &hctx);
    }
    free(headers_raw);

    GByteArray* body_buf = NULL;
    char* parts_raw = dgn_json_get_raw(args_json, "bodyParts");
    if (parts_raw && parts_raw[0] == '[') {
        body_buf = g_byte_array_new();
        dgn_json_foreach_array(parts_raw, on_body_part, body_buf);
    }
    free(parts_raw);

    if (body_buf) {
        gsize blen = body_buf->len;
        guint8* raw = g_byte_array_free(body_buf, FALSE);
#ifndef DGN_SOUP2
        GBytes* gb = g_bytes_new_take(raw, blen);
        soup_message_set_request_body_from_bytes(msg, hctx.content_type ? hctx.content_type : "application/octet-stream", gb);
        g_bytes_unref(gb);
#else
        soup_message_set_request(msg, hctx.content_type ? hctx.content_type : "application/octet-stream", SOUP_MEMORY_TAKE, (char*)raw, blen);
#endif
    } else {
        char* body = dgn_json_get_string(args_json, "body");
        if (body && g_ascii_strcasecmp(method ? method : "GET", "GET") != 0) {
            gsize blen = strlen(body);
            char* gbody = g_strdup(body);
            free(body);
#ifndef DGN_SOUP2
            GBytes* gb = g_bytes_new_take(gbody, blen);
            soup_message_set_request_body_from_bytes(msg, hctx.content_type ? hctx.content_type : "text/plain; charset=utf-8", gb);
            g_bytes_unref(gb);
#else
            soup_message_set_request(msg, hctx.content_type ? hctx.content_type : "text/plain; charset=utf-8", SOUP_MEMORY_TAKE, gbody, blen);
#endif
        } else {
            free(body);
        }
    }

    int timeout_ms = dgn_json_get_int(args_json, "timeout", 30000);
    guint timeout_sec = (guint)((timeout_ms + 999) / 1000);
    if (timeout_sec < 1) timeout_sec = 1;
    soup_session_set_timeout(p->soup, timeout_sec);

    gboolean insecure = dgn_json_get_bool(args_json, "insecure", 0) ? TRUE : FALSE;

    HttpReqCtx* ctx = g_new0(HttpReqCtx, 1);
    ctx->platform = p;
    ctx->id = g_strdup(id);
    ctx->msg = msg;

#ifndef DGN_SOUP2
    if (insecure) {
        g_signal_connect(msg, "accept-certificate", G_CALLBACK(accept_any_cert), NULL);
    }
    soup_session_send_and_read_async(p->soup, msg, G_PRIORITY_DEFAULT, NULL, on_http_finished, ctx);
#else
    g_object_set(p->soup, "ssl-strict", !insecure, NULL);
    soup_session_queue_message(p->soup, msg, on_http_finished_soup2, ctx);
#endif

    g_free(hctx.content_type);
    free(method);
    free(url);
}

/* ── Clipboard ─────────────────────────────────────────────────────────── */

typedef struct {
    DragonPlatformGtk* platform;
    char*              id;
} ClipCtx;

static void on_clipboard_text(GtkClipboard* cb, const gchar* text, gpointer ud) {
    (void)cb;
    ClipCtx* ctx = (ClipCtx*)ud;
    char* qt = json_quote(text ? text : "");
    char* out = g_strdup_printf("{\"text\":%s}", qt);
    dragon_host_reply_async(ctx->platform->host, ctx->id, out);
    g_free(out);
    g_free(qt);
    g_free(ctx->id);
    g_free(ctx);
}

/* ── Native GTK dialogs (pickFile, datePicker, timePicker) ─────────────── */

static void handle_pick_file(DragonPlatformGtk* p, const char* id, const char* args_json) {
    GtkFileChooserNative* dlg = gtk_file_chooser_native_new(
        "Open File",
        p->window,
        GTK_FILE_CHOOSER_ACTION_OPEN,
        "_Open",
        "_Cancel"
    );
    char* mime = dgn_json_get_string(args_json, "mime");
    if (mime && *mime && strcmp(mime, "*/*") != 0) {
        GtkFileFilter* f = gtk_file_filter_new();
        gtk_file_filter_set_name(f, mime);
        gtk_file_filter_add_mime_type(f, mime);
        gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), f);

        GtkFileFilter* all = gtk_file_filter_new();
        gtk_file_filter_set_name(all, "All files");
        gtk_file_filter_add_pattern(all, "*");
        gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), all);
    }
    free(mime);

    gint resp = gtk_native_dialog_run(GTK_NATIVE_DIALOG(dlg));
    if (resp == GTK_RESPONSE_ACCEPT) {
        char* path = gtk_file_chooser_get_filename(GTK_FILE_CHOOSER(dlg));
        char* name = path ? g_path_get_basename(path) : g_strdup("");
        char* qp = json_quote(path ? path : "");
        char* qn = json_quote(name ? name : "");
        char* out = g_strdup_printf("{\"path\":%s,\"name\":%s}", qp, qn);
        dragon_host_reply_async(p->host, id, out);
        g_free(out);
        g_free(qp);
        g_free(qn);
        g_free(name);
        g_free(path);
    } else {
        dragon_host_reply_async(p->host, id, "");
    }
    g_object_unref(dlg);
}

static void handle_date_picker(DragonPlatformGtk* p, const char* id, const char* args_json) {
    GtkWidget* dlg = gtk_dialog_new_with_buttons(
        "Select date",
        p->window,
        GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT,
        "_Cancel", GTK_RESPONSE_CANCEL,
        "_OK", GTK_RESPONSE_OK,
        NULL
    );
    GtkWidget* cal = gtk_calendar_new();
    char* init = dgn_json_get_string(args_json, "initial");
    if (init && *init) {
        int y = 0, m = 0, d = 0;
        if (sscanf(init, "%d-%d-%d", &y, &m, &d) == 3 && y > 1900 && m >= 1 && m <= 12 && d >= 1 && d <= 31) {
            gtk_calendar_select_month(GTK_CALENDAR(cal), (guint)(m - 1), (guint)y);
            gtk_calendar_select_day(GTK_CALENDAR(cal), (guint)d);
        }
    }
    free(init);

    GtkWidget* area = gtk_dialog_get_content_area(GTK_DIALOG(dlg));
    gtk_container_set_border_width(GTK_CONTAINER(area), 12);
    gtk_box_pack_start(GTK_BOX(area), cal, TRUE, TRUE, 0);
    gtk_widget_show_all(dlg);

    if (gtk_dialog_run(GTK_DIALOG(dlg)) == GTK_RESPONSE_OK) {
        guint y = 0, m = 0, d = 0;
        gtk_calendar_get_date(GTK_CALENDAR(cal), &y, &m, &d);
        char* out = g_strdup_printf("{\"date\":\"%04u-%02u-%02u\"}", y, m + 1, d);
        dragon_host_reply_async(p->host, id, out);
        g_free(out);
    } else {
        dragon_host_reply_async(p->host, id, "");
    }
    gtk_widget_destroy(dlg);
}

static void handle_time_picker(DragonPlatformGtk* p, const char* id, const char* args_json) {
    GtkWidget* dlg = gtk_dialog_new_with_buttons(
        "Select time",
        p->window,
        GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT,
        "_Cancel", GTK_RESPONSE_CANCEL,
        "_OK", GTK_RESPONSE_OK,
        NULL
    );
    int hh = 12, mm = 0;
    char* init = dgn_json_get_string(args_json, "initial");
    if (init && *init) {
        int h = 0, m = 0;
        if (sscanf(init, "%d:%d", &h, &m) == 2 && h >= 0 && h <= 23 && m >= 0 && m <= 59) {
            hh = h; mm = m;
        }
    }
    free(init);

    GtkWidget* row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget* sh = gtk_spin_button_new_with_range(0, 23, 1);
    GtkWidget* sm = gtk_spin_button_new_with_range(0, 59, 1);
    gtk_spin_button_set_value(GTK_SPIN_BUTTON(sh), hh);
    gtk_spin_button_set_value(GTK_SPIN_BUTTON(sm), mm);
    gtk_box_pack_start(GTK_BOX(row), sh, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(row), gtk_label_new(":"), FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(row), sm, FALSE, FALSE, 0);

    GtkWidget* area = gtk_dialog_get_content_area(GTK_DIALOG(dlg));
    gtk_container_set_border_width(GTK_CONTAINER(area), 12);
    gtk_box_pack_start(GTK_BOX(area), row, TRUE, TRUE, 0);
    gtk_widget_show_all(dlg);

    if (gtk_dialog_run(GTK_DIALOG(dlg)) == GTK_RESPONSE_OK) {
        int h = gtk_spin_button_get_value_as_int(GTK_SPIN_BUTTON(sh));
        int m = gtk_spin_button_get_value_as_int(GTK_SPIN_BUTTON(sm));
        char* out = g_strdup_printf("{\"time\":\"%02d:%02d\"}", h, m);
        dragon_host_reply_async(p->host, id, out);
        g_free(out);
    } else {
        dragon_host_reply_async(p->host, id, "");
    }
    gtk_widget_destroy(dlg);
}

/* ── Main platform dispatch ────────────────────────────────────────────── */

static void handle_one_call(const char* call_json, void* ud) {
    DragonPlatformGtk* p = (DragonPlatformGtk*)ud;
    if (!call_json || call_json[0] != '{') return;

    char* id = dgn_json_get_string(call_json, "id");
    char* method = dgn_json_get_string(call_json, "method");
    char* args_raw = dgn_json_get_raw(call_json, "args");
    const char* args = (args_raw && args_raw[0]) ? args_raw : "{}";
    const char* cid = id ? id : "";
    const char* m = method ? method : "";

    if (strcmp(m, "http") == 0) {
        handle_http(p, cid, args);
    } else if (strcmp(m, "clipboard.set") == 0) {
        char* txt = dgn_json_get_string(args, "text");
        GtkClipboard* cb = gtk_clipboard_get(GDK_SELECTION_CLIPBOARD);
        gtk_clipboard_set_text(cb, txt ? txt : "", -1);
        free(txt);
    } else if (strcmp(m, "clipboard.get") == 0) {
        ClipCtx* ctx = g_new0(ClipCtx, 1);
        ctx->platform = p;
        ctx->id = g_strdup(cid);
        GtkClipboard* cb = gtk_clipboard_get(GDK_SELECTION_CLIPBOARD);
        gtk_clipboard_request_text(cb, on_clipboard_text, ctx);
    } else if (strcmp(m, "openUrl") == 0) {
        char* url = dgn_json_get_string(args, "url");
        if (url && *url) {
            GError* err = NULL;
            if (!gtk_show_uri_on_window(p->window, url, GDK_CURRENT_TIME, &err)) {
                if (err) g_error_free(err);
                char* argv[] = { "xdg-open", url, NULL };
                g_spawn_async(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL);
            }
        }
        free(url);
        dragon_host_reply_async(p->host, cid, "true");
    } else if (strcmp(m, "share") == 0) {
        char* txt = dgn_json_get_string(args, "text");
        GtkClipboard* cb = gtk_clipboard_get(GDK_SELECTION_CLIPBOARD);
        gtk_clipboard_set_text(cb, txt ? txt : "", -1);
        free(txt);
        dragon_host_show_toast(p->host, "Copied to clipboard");
    } else if (strcmp(m, "toast") == 0) {
        char* msg = dgn_json_get_string(args, "message");
        if (msg) dragon_host_show_toast(p->host, msg);
        free(msg);
    } else if (strcmp(m, "notify") == 0) {
        char* title = dgn_json_get_string(args, "title");
        char* body = dgn_json_get_string(args, "body");
        char* bin = g_find_program_in_path("notify-send");
        if (bin) {
            char* argv[] = { bin, title ? title : "Notification", body ? body : "", NULL };
            g_spawn_async(NULL, argv, NULL, 0, NULL, NULL, NULL, NULL);
            g_free(bin);
        } else {
            char* combined = g_strdup_printf("%s%s%s", title ? title : "", (title && body && *body) ? " — " : "", body ? body : "");
            dragon_host_show_toast(p->host, combined);
            g_free(combined);
        }
        free(title);
        free(body);
    } else if (strcmp(m, "deviceInfo") == 0) {
        struct utsname u;
        memset(&u, 0, sizeof(u));
        uname(&u);
        char hostbuf[128] = "linux";
        gethostname(hostbuf, sizeof(hostbuf) - 1);
        char* qm = json_quote(hostbuf);
        char* qr = json_quote(u.release[0] ? u.release : "Linux");
        char* out = g_strdup_printf("{\"platform\":\"linux\",\"model\":%s,\"manufacturer\":\"Linux\",\"release\":%s}", qm, qr);
        dragon_host_reply_async(p->host, cid, out);
        g_free(out);
        g_free(qm);
        g_free(qr);
    } else if (strcmp(m, "permission.check") == 0 || strcmp(m, "permission.request") == 0) {
        dragon_host_reply_async(p->host, cid, "{\"granted\":true}");
    } else if (strcmp(m, "pickFile") == 0) {
        handle_pick_file(p, cid, args);
    } else if (strcmp(m, "datePicker") == 0) {
        handle_date_picker(p, cid, args);
    } else if (strcmp(m, "timePicker") == 0) {
        handle_time_picker(p, cid, args);
    } else if (strcmp(m, "takePhoto") == 0 || strcmp(m, "location") == 0) {
        char* err = g_strdup_printf("{\"error\":\"%s is not available on Linux yet\"}", m);
        dragon_host_reply_async(p->host, cid, err);
        g_free(err);
    } else if (strcmp(m, "exit") == 0) {
        if (p->window) gtk_window_close(p->window);
    } else if (
        strcmp(m, "haptic") == 0 ||
        strcmp(m, "vibrate") == 0 ||
        strcmp(m, "notify.cancel") == 0 ||
        strcmp(m, "statusBar") == 0 ||
        strcmp(m, "orientation") == 0
    ) {
        /* Desktop no-ops */
    } else {
        int handled = 0;
        for (int i = 0; i < p->plugin_count; i++) {
            DragonLinuxPlugin* pl = p->plugins[i];
            if (pl && pl->name_prefix && g_str_has_prefix(m, pl->name_prefix) && pl->handle) {
                if (pl->handle(pl, m, args, cid, plugin_reply_bridge, p)) {
                    handled = 1;
                    break;
                }
            }
        }
        if (!handled) {
            dragon_host_reply_async(p->host, cid, "");
        }
    }

    free(args_raw);
    free(id);
    free(method);
}

DragonPlatformGtk* dragon_platform_new(DragonHostGtk* host, GtkWindow* window, const char* docs_dir) {
    DragonPlatformGtk* p = g_new0(DragonPlatformGtk, 1);
    p->host = host;
    p->window = window;
    p->docs_dir = g_strdup(docs_dir ? docs_dir : "");
    p->soup = soup_session_new();

    DragonPluginContext pctx;
    pctx.docs_dir = p->docs_dir;
    pctx.gtk_window = window;
    p->plugin_count = dragon_plugins_create(&pctx, p->plugins, MAX_LINUX_PLUGINS);
    return p;
}

void dragon_platform_free(DragonPlatformGtk* p) {
    if (!p) return;
    for (int i = 0; i < p->plugin_count; i++) {
        if (p->plugins[i] && p->plugins[i]->destroy) {
            p->plugins[i]->destroy(p->plugins[i]);
        }
    }
    if (p->soup) g_object_unref(p->soup);
    g_free(p->docs_dir);
    g_free(p);
}

void dragon_platform_handle_calls(DragonPlatformGtk* p, const char* calls_json) {
    if (!p || !calls_json || strlen(calls_json) <= 2) return;
    dgn_json_foreach_array(calls_json, handle_one_call, p);
}
