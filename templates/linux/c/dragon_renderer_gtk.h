#ifndef DRAGON_RENDERER_GTK_H
#define DRAGON_RENDERER_GTK_H

#include <gtk/gtk.h>

typedef struct DragonRendererGtk DragonRendererGtk;

DragonRendererGtk* dragon_renderer_new(
    const char* app_name,
    const char* title,
    int width,
    int height,
    const char* resources_dir
);
void dragon_renderer_show(DragonRendererGtk* r);
void dragon_renderer_free(DragonRendererGtk* r);

#endif /* DRAGON_RENDERER_GTK_H */
