#include "dragon_renderer_gtk.h"
#include "dragon_host_gtk.h"

#include <jsc/jsc.h>
#include <webkit2/webkit2.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct DragonRendererGtk {
    GtkWindow*      window;
    WebKitWebView*  webview;
    DragonHostGtk*  host;
    JSCContext*     jsc;
    char*           resources_dir;
    gboolean        page_ready;
};

static const char* mime_for_path(const char* path) {
    if (!path) return "application/octet-stream";
    const char* dot = strrchr(path, '.');
    if (!dot) return "application/octet-stream";
    if (g_ascii_strcasecmp(dot, ".html") == 0) return "text/html; charset=utf-8";
    if (g_ascii_strcasecmp(dot, ".css") == 0)  return "text/css; charset=utf-8";
    if (g_ascii_strcasecmp(dot, ".js") == 0)   return "application/javascript; charset=utf-8";
    if (g_ascii_strcasecmp(dot, ".json") == 0) return "application/json; charset=utf-8";
    if (g_ascii_strcasecmp(dot, ".ttf") == 0)  return "font/ttf";
    if (g_ascii_strcasecmp(dot, ".otf") == 0)  return "font/otf";
    if (g_ascii_strcasecmp(dot, ".woff2") == 0) return "font/woff2";
    if (g_ascii_strcasecmp(dot, ".png") == 0)  return "image/png";
    if (g_ascii_strcasecmp(dot, ".jpg") == 0 || g_ascii_strcasecmp(dot, ".jpeg") == 0) return "image/jpeg";
    if (g_ascii_strcasecmp(dot, ".gif") == 0)  return "image/gif";
    if (g_ascii_strcasecmp(dot, ".webp") == 0) return "image/webp";
    if (g_ascii_strcasecmp(dot, ".svg") == 0)  return "image/svg+xml";
    return "application/octet-stream";
}

static gboolean detect_dark_theme(void) {
    GtkSettings* st = gtk_settings_get_default();
    if (st) {
        gboolean prefer_dark = FALSE;
        gchar* theme_name = NULL;
        g_object_get(st, "gtk-application-prefer-dark-theme", &prefer_dark, "gtk-theme-name", &theme_name, NULL);
        if (prefer_dark) { g_free(theme_name); return TRUE; }
        if (theme_name) {
            gboolean has_dark = (strstr(theme_name, "dark") != NULL || strstr(theme_name, "Dark") != NULL);
            g_free(theme_name);
            if (has_dark) return TRUE;
        }
    }
    gchar* out = NULL;
    if (g_spawn_command_line_sync("gsettings get org.gnome.desktop.interface color-scheme", &out, NULL, NULL, NULL)) {
        gboolean dark = (out && strstr(out, "prefer-dark") != NULL);
        g_free(out);
        if (dark) return TRUE;
    }
    return FALSE;
}

static void run_js(WebKitWebView* webview, const char* script) {
    if (!webview || !script) return;
#if WEBKIT_CHECK_VERSION(2, 40, 0)
    webkit_web_view_evaluate_javascript(webview, script, -1, NULL, NULL, NULL, NULL, NULL);
#else
    webkit_web_view_run_javascript(webview, script, NULL, NULL, NULL);
#endif
}

static char* js_string_literal(const char* s) {
    GString* out = g_string_new("\"");
    if (s) {
        for (const unsigned char* p = (const unsigned char*)s; *p; p++) {
            /* Escape U+2028 / U+2029 so JS string literals never fail to parse */
            if (p[0] == 0xE2 && p[1] == 0x80 && (p[2] == 0xA8 || p[2] == 0xA9)) {
                g_string_append(out, p[2] == 0xA8 ? "\\u2028" : "\\u2029");
                p += 2;
                continue;
            }
            switch (*p) {
                case '"':  g_string_append(out, "\\\""); break;
                case '\\': g_string_append(out, "\\\\"); break;
                case '\n': g_string_append(out, "\\n");  break;
                case '\r': g_string_append(out, "\\r");  break;
                case '\t': g_string_append(out, "\\t");  break;
                default:
                    if (*p < 0x20) g_string_append_printf(out, "\\u%04x", *p);
                    else g_string_append_c(out, (char)*p);
                    break;
            }
        }
    }
    g_string_append_c(out, '"');
    return g_string_free(out, FALSE);
}

static void on_host_frame(void* ud, const char* frame_json) {
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    if (!r || !r->webview || !r->page_ready || !frame_json) return;
    char* lit = js_string_literal(frame_json);
    GString* js = g_string_new("window.__dragonApplyFrame && window.__dragonApplyFrame(");
    g_string_append(js, lit);
    g_string_append(js, ");");
    run_js(r->webview, js->str);
    g_string_free(js, TRUE);
    g_free(lit);
}

static void on_host_toast(void* ud, const char* message) {
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    if (!r || !r->webview || !r->page_ready || !message) return;
    char* lit = js_string_literal(message);
    GString* js = g_string_new("window.__dragonToast && window.__dragonToast(");
    g_string_append(js, lit);
    g_string_append(js, ");");
    run_js(r->webview, js->str);
    g_string_free(js, TRUE);
    g_free(lit);
}

static void finish_stream_file(WebKitURISchemeRequest* req, const char* full_path) {
    gchar* data = NULL;
    gsize len = 0;
    GError* err = NULL;
    if (!g_file_get_contents(full_path, &data, &len, &err)) {
        GError* nf = g_error_new(G_IO_ERROR, G_IO_ERROR_NOT_FOUND, "Not found: %s", full_path);
        webkit_uri_scheme_request_finish_error(req, nf);
        g_error_free(nf);
        if (err) g_error_free(err);
        return;
    }
    GInputStream* stream = g_memory_input_stream_new_from_data(data, (gssize)len, g_free);
    webkit_uri_scheme_request_finish(req, stream, (gint64)len, mime_for_path(full_path));
    g_object_unref(stream);
}

static void on_dragon_uri_scheme(WebKitURISchemeRequest* req, gpointer ud) {
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    const char* uri = webkit_uri_scheme_request_get_uri(req);
    const char* path = webkit_uri_scheme_request_get_path(req);
    if (!path) path = "/";

    if (strcmp(path, "/") == 0 || strcmp(path, "/index.html") == 0) {
        char* p = g_build_filename(r->resources_dir, "renderer.html", NULL);
        finish_stream_file(req, p);
        g_free(p);
        return;
    }
    if (strcmp(path, "/icons.ttf") == 0) {
        char* p = g_build_filename(r->resources_dir, "MaterialIcons-Regular.ttf", NULL);
        finish_stream_file(req, p);
        g_free(p);
        return;
    }
    if (g_str_has_prefix(path, "/asset/")) {
        char* rel = g_uri_unescape_string(path + 7, NULL);
        if (!rel || strstr(rel, "..") != NULL) {
            GError* fe = g_error_new(G_IO_ERROR, G_IO_ERROR_PERMISSION_DENIED, "Forbidden");
            webkit_uri_scheme_request_finish_error(req, fe);
            g_error_free(fe);
            g_free(rel);
            return;
        }
        char* p = g_build_filename(r->resources_dir, "assets", rel, NULL);
        finish_stream_file(req, p);
        g_free(p);
        g_free(rel);
        return;
    }
    if (g_str_has_prefix(path, "/file")) {
        const char* q = uri ? strstr(uri, "path=") : NULL;
        if (q) {
            q += 5;
            const char* amp = strchr(q, '&');
            char* raw = amp ? g_strndup(q, (gsize)(amp - q)) : g_strdup(q);
            char* local = g_uri_unescape_string(raw, NULL);
            g_free(raw);
            if (local && *local) {
                finish_stream_file(req, local);
                g_free(local);
                return;
            }
            g_free(local);
        }
    }
    GError* nf = g_error_new(G_IO_ERROR, G_IO_ERROR_NOT_FOUND, "Unknown dragon:// path: %s", path);
    webkit_uri_scheme_request_finish_error(req, nf);
    g_error_free(nf);
}

static void on_script_message(WebKitUserContentManager* ucm, WebKitJavascriptResult* res, gpointer ud) {
    (void)ucm;
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    JSCValue* js_val = webkit_javascript_result_get_js_value(res);
    if (!js_val || !jsc_value_is_string(js_val)) return;

    char* json = jsc_value_to_string(js_val);
    if (!json) return;

    JSCValue* msg = jsc_value_new_from_json(r->jsc, json);
    g_free(json);
    if (!msg || !jsc_value_is_object(msg)) {
        if (msg) g_object_unref(msg);
        return;
    }

    JSCValue* tv = jsc_value_object_get_property(msg, "type");
    char* type = (tv && jsc_value_is_string(tv)) ? jsc_value_to_string(tv) : NULL;
    if (tv) g_object_unref(tv);

    if (type) {
        if (strcmp(type, "ready") == 0) {
            r->page_ready = TRUE;
            JSCValue* mv = jsc_value_object_get_property(msg, "media");
            char* mjson = (mv && jsc_value_is_object(mv)) ? jsc_value_to_json(mv, 0) : NULL;
            if (mv) g_object_unref(mv);
            if (!mjson) {
                int w = 960, h = 680;
                gtk_window_get_size(r->window, &w, &h);
                int scale = gtk_widget_get_scale_factor(GTK_WIDGET(r->window));
                mjson = g_strdup_printf(
                    "{\"width\":%d,\"height\":%d,\"pixelRatio\":%d,\"top\":0,\"bottom\":0,\"left\":0,\"right\":0,\"keyboard\":0,\"brightness\":\"%s\",\"textScale\":1.0,\"locale\":\"en_US\"}",
                    w, h, scale > 0 ? scale : 1, detect_dark_theme() ? "dark" : "light"
                );
            }
            dragon_host_start(r->host, mjson);
            g_free(mjson);
        } else if (strcmp(type, "event") == 0) {
            JSCValue* pv = jsc_value_object_get_property(msg, "payload");
            char* payload = (pv && jsc_value_is_string(pv)) ? jsc_value_to_string(pv) : NULL;
            if (pv) g_object_unref(pv);
            if (payload) dragon_host_event(r->host, payload);
            g_free(payload);
        } else if (strcmp(type, "back") == 0) {
            dragon_host_back(r->host);
        } else if (strcmp(type, "media") == 0) {
            JSCValue* mv = jsc_value_object_get_property(msg, "media");
            char* mjson = (mv && jsc_value_is_object(mv)) ? jsc_value_to_json(mv, 0) : NULL;
            if (mv) g_object_unref(mv);
            if (mjson) dragon_host_set_media(r->host, mjson);
            g_free(mjson);
        }
        g_free(type);
    }

    g_object_unref(msg);
}

static gboolean on_decide_policy(
    WebKitWebView* webview,
    WebKitPolicyDecision* decision,
    WebKitPolicyDecisionType type,
    gpointer ud
) {
    (void)webview;
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    if (type == WEBKIT_POLICY_DECISION_TYPE_NAVIGATION_ACTION ||
        type == WEBKIT_POLICY_DECISION_TYPE_NEW_WINDOW_ACTION) {
        WebKitNavigationPolicyDecision* nav = WEBKIT_NAVIGATION_POLICY_DECISION(decision);
        WebKitNavigationAction* act = webkit_navigation_policy_decision_get_navigation_action(nav);
        WebKitURIRequest* req = webkit_navigation_action_get_request(act);
        const char* uri = webkit_uri_request_get_uri(req);
        if (uri && !g_str_has_prefix(uri, "dragon://")) {
            GError* err = NULL;
            if (!gtk_show_uri_on_window(r->window, uri, GDK_CURRENT_TIME, &err)) {
                if (err) g_error_free(err);
            }
            webkit_policy_decision_ignore(decision);
            return TRUE;
        }
    }
    return FALSE;
}

static gboolean on_context_menu(
    WebKitWebView* webview,
    WebKitContextMenu* menu,
    GdkEvent* event,
    WebKitHitTestResult* hit,
    gpointer ud
) {
    (void)webview; (void)menu; (void)event; (void)ud;
    if (getenv("DRAGON_INSPECTOR") != NULL) return FALSE;
    if (hit && webkit_hit_test_result_context_is_editable(hit)) return FALSE;
    return TRUE;
}

static gboolean on_focus_in(GtkWidget* w, GdkEventFocus* e, gpointer ud) {
    (void)w; (void)e;
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    dragon_host_lifecycle(r->host, "resumed");
    return FALSE;
}

static gboolean on_focus_out(GtkWidget* w, GdkEventFocus* e, gpointer ud) {
    (void)w; (void)e;
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    dragon_host_lifecycle(r->host, "paused");
    return FALSE;
}

static void on_window_destroy(GtkWidget* w, gpointer ud) {
    (void)w;
    DragonRendererGtk* r = (DragonRendererGtk*)ud;
    r->page_ready = FALSE;
    dragon_host_lifecycle(r->host, "detached");
    gtk_main_quit();
}

DragonRendererGtk* dragon_renderer_new(
    const char* app_name,
    const char* title,
    int width,
    int height,
    const char* resources_dir
) {
    DragonRendererGtk* r = g_new0(DragonRendererGtk, 1);
    r->resources_dir = g_strdup(resources_dir ? resources_dir : "resources");
    r->jsc = jsc_context_new();

    r->window = GTK_WINDOW(gtk_window_new(GTK_WINDOW_TOPLEVEL));
    gtk_window_set_title(r->window, title && *title ? title : "Dragon App");
    gtk_window_set_default_size(r->window, width > 0 ? width : 960, height > 0 ? height : 680);
    gtk_widget_set_size_request(GTK_WIDGET(r->window), width < 320 ? width : 320, height < 480 ? height : 480);

    r->host = dragon_host_new(r->window, app_name, on_host_frame, on_host_toast, r);

    WebKitWebContext* wctx = webkit_web_context_get_default();
    webkit_web_context_register_uri_scheme(wctx, "dragon", on_dragon_uri_scheme, r, NULL);
    WebKitSecurityManager* sm = webkit_web_context_get_security_manager(wctx);
    if (sm) {
        webkit_security_manager_register_uri_scheme_as_secure(sm, "dragon");
        webkit_security_manager_register_uri_scheme_as_cors_enabled(sm, "dragon");
    }

    WebKitUserContentManager* ucm = webkit_user_content_manager_new();
    webkit_user_content_manager_register_script_message_handler(ucm, "dragon");
    g_signal_connect(ucm, "script-message-received::dragon", G_CALLBACK(on_script_message), r);

    r->webview = WEBKIT_WEB_VIEW(webkit_web_view_new_with_user_content_manager(ucm));
    g_object_unref(ucm);

    WebKitSettings* settings = webkit_web_view_get_settings(r->webview);
    webkit_settings_set_enable_smooth_scrolling(settings, TRUE);
    gboolean inspector = (getenv("DRAGON_INSPECTOR") != NULL);
    webkit_settings_set_enable_developer_extras(settings, inspector);
    webkit_settings_set_enable_write_console_messages_to_stdout(settings, inspector);

    g_signal_connect(r->webview, "decide-policy", G_CALLBACK(on_decide_policy), r);
    g_signal_connect(r->webview, "context-menu", G_CALLBACK(on_context_menu), r);
    g_signal_connect(r->window, "focus-in-event", G_CALLBACK(on_focus_in), r);
    g_signal_connect(r->window, "focus-out-event", G_CALLBACK(on_focus_out), r);
    g_signal_connect(r->window, "destroy", G_CALLBACK(on_window_destroy), r);

    gtk_container_add(GTK_CONTAINER(r->window), GTK_WIDGET(r->webview));
    webkit_web_view_load_uri(r->webview, "dragon://app/index.html");
    return r;
}

void dragon_renderer_show(DragonRendererGtk* r) {
    if (!r || !r->window) return;
    gtk_widget_show_all(GTK_WIDGET(r->window));
}

void dragon_renderer_free(DragonRendererGtk* r) {
    if (!r) return;
    dragon_host_free(r->host);
    if (r->jsc) g_object_unref(r->jsc);
    g_free(r->resources_dir);
    g_free(r);
}
