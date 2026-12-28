#ifndef DRAGON_APP_H
#define DRAGON_APP_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
const char* dgn_app_init(const char* docs_dir, const char* media_json);
const char* dgn_app_render(void);
int         dgn_app_event(const char* event);
int         dgn_app_is_dirty(void);
int64_t     dgn_app_tick(int64_t now_ms);
const char* dgn_app_platform_calls(void);
int         dgn_app_platform_result(const char* id, const char* json);
int         dgn_app_back(void);
int         dgn_app_set_media(const char* media_json);
int         dgn_app_lifecycle(const char* state);
const char* dgn_app_last_error(void);
#ifdef __cplusplus
}
#endif
#endif
