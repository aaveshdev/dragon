#ifndef DRAGON_PLUGIN_H
#define DRAGON_PLUGIN_H

#ifdef __cplusplus
extern "C" {
#endif

typedef struct DragonPluginContext {
    const char* docs_dir;
    void*       gtk_window; /* GtkWindow* on webkit backend; NULL on browser backend */
} DragonPluginContext;

typedef void (*DragonPluginReply)(void* user_data, const char* id, const char* result_json);

typedef struct DragonLinuxPlugin {
    const char* name_prefix; /* e.g. "audio." or "web." */
    int (*handle)(
        struct DragonLinuxPlugin* self,
        const char* method,
        const char* args_json,
        const char* id,
        DragonPluginReply reply,
        void* reply_user_data
    );
    void (*destroy)(struct DragonLinuxPlugin* self);
    void* state;
} DragonLinuxPlugin;

typedef DragonLinuxPlugin* (*DragonLinuxPluginFactory)(const DragonPluginContext* ctx);

/* Generated in dragon_plugins.c from package.json imports. */
int dragon_plugins_create(
    const DragonPluginContext* ctx,
    DragonLinuxPlugin** out_plugins,
    int max_plugins
);

#ifdef __cplusplus
}
#endif

#endif /* DRAGON_PLUGIN_H */
