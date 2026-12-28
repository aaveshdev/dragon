#ifndef DRAGON_PLATFORM_GTK_H
#define DRAGON_PLATFORM_GTK_H

#include <gtk/gtk.h>
#include "dragon_host_gtk.h"

typedef struct DragonPlatformGtk DragonPlatformGtk;

DragonPlatformGtk* dragon_platform_new(DragonHostGtk* host, GtkWindow* window, const char* docs_dir);
void dragon_platform_free(DragonPlatformGtk* platform);
void dragon_platform_handle_calls(DragonPlatformGtk* platform, const char* calls_json);

#endif /* DRAGON_PLATFORM_GTK_H */
