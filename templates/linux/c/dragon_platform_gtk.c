#include "dragon_platform_gtk.h"
#include "dragon_plugin.h"

#include <jsc/jsc.h>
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
    JSCContext*        jsc;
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

static char* jsc_str_prop(JSCValue* obj, const char* key) {
    if (!obj || !jsc_value_is_object(obj)) return NULL;
    JSCValue* v = jsc_value_object_get_property(obj, key);
    char* out = NULL;
    if (v && jsc_value_is_string(v)) {
        out = jsc_value_to_string(v);
    }
    if (v) g_object_unref(v);
    return out;
}

static gboolean jsc_bool_prop(JSCValue* obj, const char* key, gboolean def) {
    if (!obj || !jsc_value_is_object(obj)) return def;
    JSCValue* v = jsc_value_object_get_property(obj, key);
    gboolean out = def;
    if (v && jsc_value_is_boolean(v)) {
        out = jsc_value_to_boolean(v);
    }
    if (v) g_object_unref(v);
    return out;
}

static int jsc_int_prop(JSCValue* obj, const char* key, int def) {
    if (!obj || !jsc_value_is_object(obj)) return def;
    JSCValue* v = jsc_value_object_get_property(obj, key);
    int out = def;
    if (v && jsc_value_is_number(v)) {
        out = jsc_value_to_int32(v);
    }
    if (v) g_object_unref(v);
    return out;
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

static void handle_http(DragonPlatformGtk* p, const char* id, JSCValue* args) {
    char* method = jsc_str_prop(args, "method");
    char* url = jsc_str_prop(args, "url");
    if (!url || !*url) {
        dragon_host_reply_async(p->host, id, "{\"status\":0,\"error\":\"missing url\"}");
        g_free(method);
        g_free(url);
        return;
    }

    SoupMessage* msg = soup_message_new(method && *method ? method : "GET", url);
    if (!msg) {
        dragon_host_reply_async(p->host, id, "{\"status\":0,\"error\":\"invalid url\"}");
        g_free(method);
        g_free(url);
        return;
    }

    char* content_type = NULL;
    JSCValue* headers = args ? jsc_value_object_get_property(args, "headers") : NULL;
    if (headers && jsc_value_is_object(headers)) {
        char** keys = jsc_value_object_enumerate_properties(headers);
        if (keys) {
            for (char** k = keys; *k; k++) {
                char* val = jsc_str_prop(headers, *k);
                if (val) {
                    if (g_ascii_strcasecmp(*k, "Content-Type") == 0) {
                        g_free(content_type);
                        content_type = g_strdup(val);
                    }
#ifndef DGN_SOUP2
                    soup_message_headers_replace(soup_message_get_request_headers(msg), *k, val);
#else
                    soup_message_headers_replace(msg->request_headers, *k, val);
#endif
                    g_free(val);
                }
            }
            g_strfreev(keys);
        }
    }
    if (headers) g_object_unref(headers);

    GByteArray* body_buf = NULL;
    JSCValue* parts = args ? jsc_value_object_get_property(args, "bodyParts") : NULL;
    if (parts && jsc_value_is_array(parts)) {
        body_buf = g_byte_array_new();
        JSCValue* len_v = jsc_value_object_get_property(parts, "length");
        guint n = len_v ? (guint)jsc_value_to_int32(len_v) : 0;
        if (len_v) g_object_unref(len_v);
        for (guint i = 0; i < n; i++) {
            JSCValue* part = jsc_value_object_get_property_at_index(parts, i);
            char* text = jsc_str_prop(part, "text");
            char* b64 = jsc_str_prop(part, "base64");
            if (text) {
                g_byte_array_append(body_buf, (const guint8*)text, (guint)strlen(text));
            } else if (b64) {
                gsize dlen = 0;
                guchar* dec = g_base64_decode(b64, &dlen);
                if (dec && dlen > 0) g_byte_array_append(body_buf, dec, (guint)dlen);
                g_free(dec);
            }
            g_free(text);
            g_free(b64);
            if (part) g_object_unref(part);
        }
    }
    if (parts) g_object_unref(parts);

    if (body_buf) {
        gsize blen = body_buf->len;
        guint8* raw = g_byte_array_free(body_buf, FALSE);
#ifndef DGN_SOUP2
        GBytes* gb = g_bytes_new_take(raw, blen);
        soup_message_set_request_body_from_bytes(msg, content_type ? content_type : "application/octet-stream", gb);
        g_bytes_unref(gb);
#else
        soup_message_set_request(msg, content_type ? content_type : "application/octet-stream", SOUP_MEMORY_TAKE, (char*)raw, blen);
#endif
    } else {
        char* body = jsc_str_prop(args, "body");
        if (body && g_ascii_strcasecmp(method ? method : "GET", "GET") != 0) {
            gsize blen = strlen(body);
#ifndef DGN_SOUP2
            GBytes* gb = g_bytes_new_take(body, blen);
            soup_message_set_request_body_from_bytes(msg, content_type ? content_type : "text/plain; charset=utf-8", gb);
            g_bytes_unref(gb);
#else
            soup_message_set_request(msg, content_type ? content_type : "text/plain; charset=utf-8", SOUP_MEMORY_TAKE, body, blen);
#endif
        } else {
            g_free(body);
        }
    }

    int timeout_ms = jsc_int_prop(args, "timeout", 30000);
    guint timeout_sec = (guint)((timeout_ms + 999) / 1000);
    if (timeout_sec < 1) timeout_sec = 1;
    soup_session_set_timeout(p->soup, timeout_sec);

    gboolean insecure = jsc_bool_prop(args, "insecure", FALSE);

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

    g_free(content_type);
    g_free(method);
    g_free(url);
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

static void handle_pick_file(DragonPlatformGtk* p, const char* id, JSCValue* args) {
    GtkFileChooserNative* dlg = gtk_file_chooser_native_new(
        "Open File",
        p->window,
        GTK_FILE_CHOOSER_ACTION_OPEN,
        "_Open",
        "_Cancel"
    );
    char* mime = jsc_str_prop(args, "mime");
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
    g_free(mime);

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

static void handle_date_picker(DragonPlatformGtk* p, const char* id, JSCValue* args) {
    GtkWidget* dlg = gtk_dialog_new_with_buttons(
        "Select date",
        p->window,
        GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT,
        "_Cancel", GTK_RESPONSE_CANCEL,
        "_OK", GTK_RESPONSE_OK,
        NULL
    );
    GtkWidget* cal = gtk_calendar_new();
    char* init = jsc_str_prop(args, "initial");
    if (init && *init) {
        int y = 0, m = 0, d = 0;
        if (sscanf(init, "%d-%d-%d", &y, &m, &d) == 3 && y > 1900 && m >= 1 && m <= 12 && d >= 1 && d <= 31) {
            gtk_calendar_select_month(GTK_CALENDAR(cal), (guint)(m - 1), (guint)y);
            gtk_calendar_select_day(GTK_CALENDAR(cal), (guint)d);
        }
    }
    g_free(init);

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

static void handle_time_picker(DragonPlatformGtk* p, const char* id, JSCValue* args) {
    GtkWidget* dlg = gtk_dialog_new_with_buttons(
        "Select time",
        p->window,
        GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT,
        "_Cancel", GTK_RESPONSE_CANCEL,
        "_OK", GTK_RESPONSE_OK,
        NULL
    );
    int hh = 12, mm = 0;
    char* init = jsc_str_prop(args, "initial");
    if (init && *init) {
        int h = 0, m = 0;
        if (sscanf(init, "%d:%d", &h, &m) == 2 && h >= 0 && h <= 23 && m >= 0 && m <= 59) {
            hh = h; mm = m;
        }
    }
    g_free(init);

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

static void handle_one_call(DragonPlatformGtk* p, JSCValue* call) {
    char* id = jsc_str_prop(call, "id");
    char* method = jsc_str_prop(call, "method");
    JSCValue* args = jsc_value_object_get_property(call, "args");
    if (!id) id = g_strdup("");
    if (!method) method = g_strdup("");

    if (strcmp(method, "http") == 0) {
        handle_http(p, id, args);
    } else if (strcmp(method, "clipboard.set") == 0) {
        char* txt = jsc_str_prop(args, "text");
        GtkClipboard* cb = gtk_clipboard_get(GDK_SELECTION_CLIPBOARD);
        gtk_clipboard_set_text(cb, txt ? txt : "", -1);
        g_free(txt);
    } else if (strcmp(method, "clipboard.get") == 0) {
        ClipCtx* ctx = g_new0(ClipCtx, 1);
        ctx->platform = p;
        ctx->id = g_strdup(id);
        GtkClipboard* cb = gtk_clipboard_get(GDK_SELECTION_CLIPBOARD);
        gtk_clipboard_request_text(cb, on_clipboard_text, ctx);
    } else if (strcmp(method, "openUrl") == 0) {
        char* url = jsc_str_prop(args, "url");
        if (url && *url) {
            GError* err = NULL;
            if (!gtk_show_uri_on_window(p->window, url, GDK_CURRENT_TIME, &err)) {
                if (err) g_error_free(err);
                char* argv[] = { "xdg-open", url, NULL };
                g_spawn_async(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL);
            }
        }
        g_free(url);
        dragon_host_reply_async(p->host, id, "true");
    } else if (strcmp(method, "share") == 0) {
        char* txt = jsc_str_prop(args, "text");
        GtkClipboard* cb = gtk_clipboard_get(GDK_SELECTION_CLIPBOARD);
        gtk_clipboard_set_text(cb, txt ? txt : "", -1);
        g_free(txt);
        dragon_host_show_toast(p->host, "Copied to clipboard");
    } else if (strcmp(method, "toast") == 0) {
        char* msg = jsc_str_prop(args, "message");
        if (msg) dragon_host_show_toast(p->host, msg);
        g_free(msg);
    } else if (strcmp(method, "notify") == 0) {
        char* title = jsc_str_prop(args, "title");
        char* body = jsc_str_prop(args, "body");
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
        g_free(title);
        g_free(body);
    } else if (strcmp(method, "deviceInfo") == 0) {
        struct utsname u;
        memset(&u, 0, sizeof(u));
        uname(&u);
        char hostbuf[128] = "linux";
        gethostname(hostbuf, sizeof(hostbuf) - 1);
        char* qm = json_quote(hostbuf);
        char* qr = json_quote(u.release[0] ? u.release : "Linux");
        char* out = g_strdup_printf("{\"platform\":\"linux\",\"model\":%s,\"manufacturer\":\"Linux\",\"release\":%s}", qm, qr);
        dragon_host_reply_async(p->host, id, out);
        g_free(out);
        g_free(qm);
        g_free(qr);
    } else if (strcmp(method, "permission.check") == 0 || strcmp(method, "permission.request") == 0) {
        dragon_host_reply_async(p->host, id, "{\"granted\":true}");
    } else if (strcmp(method, "pickFile") == 0) {
        handle_pick_file(p, id, args);
    } else if (strcmp(method, "datePicker") == 0) {
        handle_date_picker(p, id, args);
    } else if (strcmp(method, "timePicker") == 0) {
        handle_time_picker(p, id, args);
    } else if (strcmp(method, "takePhoto") == 0 || strcmp(method, "location") == 0) {
        char* err = g_strdup_printf("{\"error\":\"%s is not available on Linux yet\"}", method);
        dragon_host_reply_async(p->host, id, err);
        g_free(err);
    } else if (strcmp(method, "exit") == 0) {
        if (p->window) gtk_window_close(p->window);
    } else if (
        strcmp(method, "haptic") == 0 ||
        strcmp(method, "vibrate") == 0 ||
        strcmp(method, "notify.cancel") == 0 ||
        strcmp(method, "statusBar") == 0 ||
        strcmp(method, "orientation") == 0
    ) {
        /* Desktop no-ops */
    } else {
        int handled = 0;
        char* args_json = (args && !jsc_value_is_undefined(args)) ? jsc_value_to_json(args, 0) : g_strdup("{}");
        for (int i = 0; i < p->plugin_count; i++) {
            DragonLinuxPlugin* pl = p->plugins[i];
            if (pl && pl->name_prefix && g_str_has_prefix(method, pl->name_prefix) && pl->handle) {
                if (pl->handle(pl, method, args_json ? args_json : "{}", id, plugin_reply_bridge, p)) {
                    handled = 1;
                    break;
                }
            }
        }
        g_free(args_json);
        if (!handled) {
            dragon_host_reply_async(p->host, id, "");
        }
    }

    if (args) g_object_unref(args);
    g_free(id);
    g_free(method);
}

DragonPlatformGtk* dragon_platform_new(DragonHostGtk* host, GtkWindow* window, const char* docs_dir) {
    DragonPlatformGtk* p = g_new0(DragonPlatformGtk, 1);
    p->host = host;
    p->window = window;
    p->docs_dir = g_strdup(docs_dir ? docs_dir : "");
    p->jsc = jsc_context_new();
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
    if (p->jsc) g_object_unref(p->jsc);
    g_free(p->docs_dir);
    g_free(p);
}

void dragon_platform_handle_calls(DragonPlatformGtk* p, const char* calls_json) {
    if (!p || !calls_json || strlen(calls_json) <= 2) return;
    JSCValue* arr = jsc_value_new_from_json(p->jsc, calls_json);
    if (!arr || !jsc_value_is_array(arr)) {
        if (arr) g_object_unref(arr);
        return;
    }
    JSCValue* len_v = jsc_value_object_get_property(arr, "length");
    guint n = len_v ? (guint)jsc_value_to_int32(len_v) : 0;
    if (len_v) g_object_unref(len_v);
    for (guint i = 0; i < n; i++) {
        JSCValue* item = jsc_value_object_get_property_at_index(arr, i);
        if (item && jsc_value_is_object(item)) {
            handle_one_call(p, item);
        }
        if (item) g_object_unref(item);
    }
    g_object_unref(arr);
}
