# Linux desktop

Dragon apps can run as standalone native Linux desktop apps. The pipeline matches Android, iOS, and Windows: your `.dgn`
code is transpiled to C and compiled into a native shared library (`libdragon_app.so`) exporting the 11 `dgn_app_*` C ABI
entry points, with no `.dgn` source and no interpreter shipped in the built app.

A thin C host executable links directly against `libdragon_app.so` using `$ORIGIN` rpath (so `linux/build/` is relocatable)
and drives the [Dragon UI renderer protocol](RENDERER_PROTOCOL.md).

## Backends

The Linux host supports two backends selectable via `--backend auto|webkit|browser`, `DRAGON_LINUX_BACKEND`, or
`package.json` (`"linux": { "backend": "..." }`):

| Backend | Dependencies | Transport & Window | Platform Handlers |
| --- | --- | --- | --- |
| **`webkit`** *(default when headers are installed)* | `gtk+-3.0` + `webkit2gtk-4.1` (or `webkit2gtk-4.0`) | Native `GtkWindow` + `WebKitWebView` over in-process `dragon://` URI scheme & JS script messages (zero TCP ports) | `libsoup` async HTTP, `GtkClipboard`, `GtkFileChooserNative`, `GtkCalendar` / `GtkSpinButton` dialogs, `notify-send`, `xdg-open` |
| **`browser`** *(automatic fallback when GTK3/WebKitGTK dev headers are absent)* | Pure POSIX C (`libc`, `-lpthread`, `-lm` only) | Authenticated ephemeral `127.0.0.1:0` loopback socket (random 128-bit token) opening a frameless Chromium/Chrome/Brave/Edge `--app=` window (or `xdg-open`) | `curl` HTTP, `wl-copy`/`wl-paste`/`xclip`/`xsel` clipboard, `zenity`/`kdialog` file/date/time pickers, `notify-send`, `xdg-open` |

In default `--backend auto` mode, `dragon build` / `dragon run` automatically uses `webkit` when GTK3 + WebKitGTK
development headers are detected via `pkg-config`, and seamlessly falls back to `browser` with an install hint otherwise.

### Installing GTK3 + WebKitGTK headers (recommended for native windows)

- **Ubuntu / Debian:** `sudo apt install libgtk-3-dev libwebkit2gtk-4.1-dev`
- **Fedora:** `sudo dnf install gtk3-devel webkit2gtk4.1-devel`
- **Arch Linux:** `sudo pacman -S gtk3 webkit2gtk-4.1`

If you do not want to install desktop dev headers (or are building in a minimal container/CI), `--backend browser` works
out of the box with only `gcc`/`clang`.

## Using it

```bash
dragon create myapp                          # android + ios + windows + linux by default
dragon create myapp --platforms linux        # Linux desktop only
cd myapp
dragon build --platform linux                # builds linux/build/libdragon_app.so + host executable
dragon run --platform linux                  # builds and launches the Linux desktop window
dragon run                                   # on Linux, defaults to "linux" when declared in package.json

# Direct Linux subcommands & backend selection:
dragon linux init                            # regenerate linux/ host sources, Makefile, and plugin registry
dragon linux build [--backend auto|webkit|browser] [--release]
dragon linux run   [--backend auto|webkit|browser] [--release]
```

Building a Linux host executable requires a Linux machine with `gcc` or `clang`. On non-Linux hosts, `dragon linux init`
still generates the `linux/` project files so you can build them on Linux.

## Project layout

```text
linux/
  Makefile                    standalone build file (supports BACKEND=auto|webkit|browser)
  src/
    dragon_app.h              C ABI header for libdragon_app.so
    dragon_app_info.h         generated: app name, window title, initial width/height
    dragon_json.h             zero-dependency JSON parser for host and platform channels
    dragon_plugin.h           C plugin interface for Linux packages
    dragon_plugins.c          generated: plugin factory registry
    dragon_host_gtk.{h,c}     GTK3 single-thread C ABI host & tick loop
    dragon_platform_gtk.{h,c} GTK3/libsoup platform channel handlers
    dragon_renderer_gtk.{h,c} WebKitGTK window, dragon:// scheme, JS bridge
    main_gtk.c                GTK3 + WebKitGTK entry point
    main_browser.c            zero-dependency POSIX C fallback host
    plugins/<pkg>/            C sources copied from packages (native/linux/c)
  resources/
    renderer.html             Dragon UI desktop renderer
    MaterialIcons-Regular.ttf icon font
    assets/                   copied from project assets/
  build/                      generated relocatable bundle (executable + libdragon_app.so + resources/)
```

You can ship or move the entire `linux/build/` directory anywhere on a compatible Linux machine — the executable locates
`libdragon_app.so` via `$ORIGIN` rpath and loads `resources/` relative to `/proc/self/exe`.

## package.json

```json
{
  "platforms": ["android", "ios", "windows", "linux"],
  "linux": {
    "title": "My App",
    "width": 960,
    "height": 680,
    "dir": "linux",
    "backend": "auto"
  }
}
```

All fields inside `"linux"` are optional (`width` defaults to `960`, `height` to `680`, `dir` to `"linux"`, `backend` to `"auto"`).

## Plugins for Linux

A Dragon package can add native Linux handlers via a `"linux"` section in its `package.json` and C sources under `native/linux/c/`:

```json
{
  "linux": {
    "plugin": "my_plugin_create",
    "pkgConfig": ["libnotify"],
    "ldflags": ["-lm"]
  }
}
```

Implement the factory function matching `dragon_plugin.h`:

```c
#include "dragon_plugin.h"
#include <stdlib.h>

static int my_handle(DragonLinuxPlugin* self, const char* method, const char* args_json,
                     const char* call_id, DragonPluginReplyFn reply, void* reply_ctx) {
    (void)self; (void)method; (void)args_json;
    reply(reply_ctx, call_id, "{\"ok\":true}");
    return 1;
}

static void my_destroy(DragonLinuxPlugin* self) { free(self); }

DragonLinuxPlugin* my_plugin_create(const DragonPluginContext* ctx) {
    (void)ctx;
    DragonLinuxPlugin* p = calloc(1, sizeof(DragonLinuxPlugin));
    p->name_prefix = "my.";
    p->handle = my_handle;
    p->destroy = my_destroy;
    return p;
}
```

## Behaviour & environment variables

- **Platform identity:** `RT.platform` is `"linux"` (`isDesktop()` returns `True`). App data (`Prefs`, `RT.docs_dir`) is stored under `$XDG_DATA_HOME/<app>/dragon_docs` (defaulting to `~/.local/share/<app>/dragon_docs`).
- **Navigation:** `Escape` and `Alt+Left` trigger `dgn_app_back()` (closing open overlays/drawers first or popping routes).
- **Theme:** Follows the desktop `prefers-color-scheme` / GTK dark-theme preference when `App(themeMode: "system")` is used.
- **Debugging:** Set `DRAGON_INSPECTOR=1` with the `webkit` backend to enable the WebKitGTK developer inspector.
- **Headless testing:** Set `DRAGON_HEADLESS=1` with the `browser` backend to print the authenticated loopback URL to stdout without launching a browser window.
- **Not available yet:** `takePhoto` and `location` reply with an error JSON object.
