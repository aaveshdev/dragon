#ifndef DRAGON_HOST_GTK_H
#define DRAGON_HOST_GTK_H

#include <gtk/gtk.h>

typedef struct DragonHostGtk DragonHostGtk;

typedef void (*DragonFrameCallback)(void* user_data, const char* frame_json);
typedef void (*DragonToastCallback)(void* user_data, const char* message);

DragonHostGtk* dragon_host_new(
    GtkWindow* window,
    const char* app_name,
    DragonFrameCallback on_frame,
    DragonToastCallback on_toast,
    void* user_data
);
void dragon_host_free(DragonHostGtk* host);

void dragon_host_start(DragonHostGtk* host, const char* media_json);
void dragon_host_event(DragonHostGtk* host, const char* payload);
void dragon_host_back(DragonHostGtk* host);
void dragon_host_set_media(DragonHostGtk* host, const char* media_json);
void dragon_host_lifecycle(DragonHostGtk* host, const char* state);

/* Safe to call from any thread; schedules delivery on the GTK main loop. */
void dragon_host_reply_async(DragonHostGtk* host, const char* id, const char* result_json);
void dragon_host_show_toast(DragonHostGtk* host, const char* message);

#endif /* DRAGON_HOST_GTK_H */
