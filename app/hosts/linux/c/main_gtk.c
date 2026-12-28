#include "dragon_app_info.h"
#include "dragon_renderer_gtk.h"

#include <gtk/gtk.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static char* find_resources_dir(void) {
    char exe[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (n > 0) {
        exe[n] = '\0';
        char* dir = g_path_get_dirname(exe);
        char* cand = g_build_filename(dir, "resources", NULL);
        if (g_file_test(cand, G_FILE_TEST_IS_DIR)) {
            g_free(dir);
            return cand;
        }
        g_free(cand);
        cand = g_build_filename(dir, "..", "resources", NULL);
        g_free(dir);
        if (g_file_test(cand, G_FILE_TEST_IS_DIR)) {
            return cand;
        }
        g_free(cand);
    }
    return g_strdup("resources");
}

int main(int argc, char** argv) {
    gtk_init(&argc, &argv);

    char* resources = find_resources_dir();
    DragonRendererGtk* renderer = dragon_renderer_new(
        DRAGON_APP_NAME,
        DRAGON_APP_TITLE,
        DRAGON_APP_WIDTH,
        DRAGON_APP_HEIGHT,
        resources
    );
    g_free(resources);

    dragon_renderer_show(renderer);
    gtk_main();

    dragon_renderer_free(renderer);
    return 0;
}
