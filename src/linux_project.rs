use serde_json::Value;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const C_FILES: &[(&str, &str)] = &[
    ("dragon_plugin.h", include_str!("../templates/linux/c/dragon_plugin.h")),
    ("dragon_json.h", include_str!("../templates/linux/c/dragon_json.h")),
    ("dragon_host_gtk.h", include_str!("../templates/linux/c/dragon_host_gtk.h")),
    ("dragon_host_gtk.c", include_str!("../templates/linux/c/dragon_host_gtk.c")),
    ("dragon_platform_gtk.h", include_str!("../templates/linux/c/dragon_platform_gtk.h")),
    ("dragon_platform_gtk.c", include_str!("../templates/linux/c/dragon_platform_gtk.c")),
    ("dragon_renderer_gtk.h", include_str!("../templates/linux/c/dragon_renderer_gtk.h")),
    ("dragon_renderer_gtk.c", include_str!("../templates/linux/c/dragon_renderer_gtk.c")),
    ("main_gtk.c", include_str!("../templates/linux/c/main_gtk.c")),
    ("main_browser.c", include_str!("../templates/linux/c/main_browser.c")),
];
const RENDERER_HTML: &str = include_str!("../templates/linux/ui/renderer.html");
const MAKEFILE_TMPL: &str = include_str!("../templates/linux/Makefile.template");
const ICON_FONT: &[u8] = include_bytes!("../framework/fonts/MaterialIcons-Regular.ttf");

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LinuxBackend {
    Auto,
    WebKit,
    Browser,
}

impl LinuxBackend {
    pub fn parse(s: &str) -> Result<Self, String> {
        match s.trim().to_ascii_lowercase().as_str() {
            "auto" => Ok(LinuxBackend::Auto),
            "webkit" | "webkitgtk" | "gtk" | "gtk3" => Ok(LinuxBackend::WebKit),
            "browser" | "web" | "fallback" => Ok(LinuxBackend::Browser),
            other => Err(format!(
                "unknown Linux backend '{}' (choose from: auto, webkit, browser)",
                other
            )),
        }
    }
}

pub fn backend_from_args(args: &[String]) -> Result<Option<LinuxBackend>, String> {
    if let Some(v) = crate::platforms::flag_value(args, "--backend") {
        return Ok(Some(LinuxBackend::parse(&v)?));
    }
    Ok(None)
}

struct LinuxApp {
    name: String,
    title: String,
    main: String,
    dir: PathBuf,
    width: i64,
    height: i64,
    backend: LinuxBackend,
}

fn write(path: &Path, bytes: &[u8]) -> Result<(), String> {
    if let Some(p) = path.parent() {
        fs::create_dir_all(p).map_err(|e| format!("couldn't create {}: {}", p.display(), e))?;
    }
    fs::write(path, bytes).map_err(|e| format!("couldn't write {}: {}", path.display(), e))
}

fn bin_name(name: &str) -> String {
    let s: String = name
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' { c } else { '_' })
        .collect();
    if s.is_empty() || s.chars().next().unwrap().is_ascii_digit() {
        format!("dragon_{}", s)
    } else {
        s
    }
}

fn c_string(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            _ => o.push(c),
        }
    }
    o.push('"');
    o
}

fn read_app() -> Result<LinuxApp, String> {
    let data = fs::read_to_string("package.json")
        .map_err(|_| "'package.json' not found -- run this inside a Dragon project".to_string())?;
    let j: Value = serde_json::from_str(&data)
        .map_err(|e| format!("'package.json' is invalid JSON: {}", e))?;
    let name = j.get("name").and_then(|v| v.as_str()).unwrap_or("app").to_string();
    let main = j.get("main").and_then(|v| v.as_str()).unwrap_or("lib/main.dgn").to_string();
    let lin = j.get("linux");
    let title = lin
        .and_then(|l| l.get("title"))
        .and_then(|v| v.as_str())
        .unwrap_or(&name)
        .to_string();
    let dir = PathBuf::from(
        lin.and_then(|l| l.get("dir"))
            .and_then(|v| v.as_str())
            .unwrap_or("linux"),
    );
    let width = lin.and_then(|l| l.get("width")).and_then(|v| v.as_i64()).unwrap_or(960);
    let height = lin.and_then(|l| l.get("height")).and_then(|v| v.as_i64()).unwrap_or(680);
    let backend = match lin.and_then(|l| l.get("backend")).and_then(|v| v.as_str()) {
        Some(s) => LinuxBackend::parse(s)?,
        None => LinuxBackend::Auto,
    };
    Ok(LinuxApp {
        name,
        title,
        main,
        dir,
        width,
        height,
        backend,
    })
}

fn copy_tree(src: &Path, dst: &Path) -> Result<(), String> {
    fs::create_dir_all(dst).map_err(|e| e.to_string())?;
    for e in fs::read_dir(src).map_err(|e| e.to_string())?.flatten() {
        let p = e.path();
        let t = dst.join(e.file_name());
        if p.is_dir() {
            copy_tree(&p, &t)?;
        } else {
            fs::copy(&p, &t).map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}

fn collect_c_files(dir: &Path, out: &mut Vec<PathBuf>) {
    let entries = match fs::read_dir(dir) {
        Ok(e) => e,
        Err(_) => return,
    };
    let mut paths: Vec<PathBuf> = entries.flatten().map(|e| e.path()).collect();
    paths.sort();
    for p in paths {
        if p.is_dir() {
            collect_c_files(&p, out);
        } else if p.extension().and_then(|e| e.to_str()) == Some("c") {
            out.push(p);
        }
    }
}

fn which_exists(cmd: &str) -> bool {
    Command::new("which")
        .arg(cmd)
        .output()
        .map(|o| o.status.success())
        .unwrap_or(false)
}

fn pkg_config_exists(pkgs: &[&str]) -> bool {
    Command::new("pkg-config")
        .arg("--exists")
        .args(pkgs)
        .output()
        .map(|o| o.status.success())
        .unwrap_or(false)
}

fn pkg_config_flags(mode: &str, pkgs: &[String]) -> Result<Vec<String>, String> {
    let out = Command::new("pkg-config")
        .arg(mode)
        .args(pkgs)
        .output()
        .map_err(|e| format!("failed to run pkg-config: {}", e))?;
    if !out.status.success() {
        return Err(format!(
            "pkg-config {} {} failed: {}",
            mode,
            pkgs.join(" "),
            String::from_utf8_lossy(&out.stderr).trim()
        ));
    }
    Ok(String::from_utf8_lossy(&out.stdout)
        .split_whitespace()
        .map(|s| s.to_string())
        .collect())
}

fn detect_webkit_pkg() -> Option<&'static str> {
    if !which_exists("pkg-config") {
        return None;
    }
    if pkg_config_exists(&["gtk+-3.0", "webkit2gtk-4.1"]) {
        Some("webkit2gtk-4.1")
    } else if pkg_config_exists(&["gtk+-3.0", "webkit2gtk-4.0"]) {
        Some("webkit2gtk-4.0")
    } else {
        None
    }
}

fn webkit_install_hint() -> &'static str {
    "Install GTK3 + WebKitGTK development headers:\n  \
     Ubuntu/Debian: sudo apt install libgtk-3-dev libwebkit2gtk-4.1-dev\n  \
     Fedora:        sudo dnf install gtk3-devel webkit2gtk4.1-devel\n  \
     Arch:          sudo pacman -S gtk3 webkit2gtk-4.1"
}

pub fn linux_init() -> Result<(), String> {
    let app = read_app()?;
    let src = app.dir.join("src");
    fs::create_dir_all(&src).map_err(|e| format!("couldn't create {}: {}", src.display(), e))?;

    for (name, content) in C_FILES {
        write(&src.join(name), content.as_bytes())?;
    }
    write(&src.join("dragon_app.h"), crate::codegen_c::APP_HEADER.as_bytes())?;

    let app_info = format!(
        "// Generated by `dragon linux init`. Do not edit.\n\
         #ifndef DRAGON_APP_INFO_H\n\
         #define DRAGON_APP_INFO_H\n\
         #define DRAGON_APP_NAME {}\n\
         #define DRAGON_APP_TITLE {}\n\
         #define DRAGON_APP_WIDTH {}\n\
         #define DRAGON_APP_HEIGHT {}\n\
         #endif\n",
        c_string(&bin_name(&app.name)),
        c_string(&app.title),
        app.width,
        app.height
    );
    write(&src.join("dragon_app_info.h"), app_info.as_bytes())?;

    let res_dir = app.dir.join("resources");
    write(&res_dir.join("renderer.html"), RENDERER_HTML.as_bytes())?;
    write(&res_dir.join("MaterialIcons-Regular.ttf"), ICON_FONT)?;

    let assets_out = res_dir.join("assets");
    let _ = fs::remove_dir_all(&assets_out);
    fs::create_dir_all(&assets_out).map_err(|e| e.to_string())?;
    if Path::new("assets").is_dir() {
        copy_tree(Path::new("assets"), &assets_out)?;
    }

    let used = crate::packages::used_packages(&crate::packages::app_root_of(Path::new(&app.main)));
    let plug_dir = src.join("plugins");
    let _ = fs::remove_dir_all(&plug_dir);
    let mut plugin_factories: Vec<String> = Vec::new();
    let mut extra_pkgs: Vec<String> = Vec::new();
    let mut extra_ldflags: Vec<String> = Vec::new();
    for p in &used {
        let c_src = p.root.join("native/linux/c");
        if c_src.is_dir() {
            copy_tree(&c_src, &plug_dir.join(&p.name))?;
        }
        if let Some(factory) = p.linux_str("plugin") {
            plugin_factories.push(factory);
        }
        for pc in p.linux_list("pkgConfig") {
            if !extra_pkgs.contains(&pc) {
                extra_pkgs.push(pc);
            }
        }
        for lf in p.linux_list("ldflags") {
            if !extra_ldflags.contains(&lf) {
                extra_ldflags.push(lf);
            }
        }
    }

    let mut reg = String::from(
        "// Generated by `dragon linux init`. Do not edit.\n\
         #include \"dragon_plugin.h\"\n\
         #include <stddef.h>\n\n",
    );
    for f in &plugin_factories {
        reg.push_str(&format!(
            "extern DragonLinuxPlugin* {}(const DragonPluginContext* ctx);\n",
            f
        ));
    }
    reg.push_str(
        "\nint dragon_plugins_create(const DragonPluginContext* ctx, DragonLinuxPlugin** out_plugins, int max_plugins) {\n\
         \x20   (void)ctx; (void)out_plugins; (void)max_plugins;\n\
         \x20   int n = 0;\n",
    );
    for f in &plugin_factories {
        reg.push_str(&format!(
            "    if (n < max_plugins) {{ DragonLinuxPlugin* p = {}(ctx); if (p) out_plugins[n++] = p; }}\n",
            f
        ));
    }
    reg.push_str("    return n;\n}\n");
    write(&src.join("dragon_plugins.c"), reg.as_bytes())?;

    let bname = bin_name(&app.name);
    let makefile = MAKEFILE_TMPL
        .replace("__APP_NAME__", &bname)
        .replace("__EXTRA_PKG_CONFIG__", &extra_pkgs.join(" "))
        .replace("__EXTRA_LDFLAGS__", &extra_ldflags.join(" "));
    write(&app.dir.join("Makefile"), makefile.as_bytes())?;
    write(&app.dir.join(".gitignore"), b"build/\n")?;

    println!("Linux project written to {}/  (see docs/LINUX.md)", app.dir.display());
    if !used.is_empty() {
        println!(
            "  packages: {}",
            used.iter().map(|p| p.name.as_str()).collect::<Vec<_>>().join(", ")
        );
    }
    let missing: Vec<&str> = used
        .iter()
        .filter(|p| p.manifest.get("linux").is_none())
        .map(|p| p.name.as_str())
        .collect();
    if !missing.is_empty() {
        println!(
            "  note: no Linux implementation in: {} (their native calls will report 'unsupported')",
            missing.join(", ")
        );
    }
    Ok(())
}

pub fn linux_build(release: bool, backend_override: Option<LinuxBackend>) -> Result<PathBuf, String> {
    use crate::codegen_c::{compile_app, CrossBuildOptions, CrossTarget};

    linux_init()?;
    let app = read_app()?;
    let build_dir = app.dir.join("build");
    fs::create_dir_all(&build_dir).map_err(|e| e.to_string())?;

    if !cfg!(target_os = "linux") {
        return Err(format!(
            "Building a Linux desktop binary requires a Linux host. The project files are ready in {}/ -- run `dragon build --platform linux` on Linux.",
            app.dir.display()
        ));
    }

    let opts = CrossBuildOptions {
        targets: vec![CrossTarget::Linux],
        android_api: 24,
        ios_min_version: "16.0".into(),
        make_xcframework: false,
        jni_package: None,
        jni_class: None,
    };
    println!("Compiling {} to native Linux shared library...", app.main);
    compile_app(Path::new(&app.main), &build_dir.join("dragon_app"), false, &opts, false)?;

    let so_path = build_dir.join("libdragon_app.so");
    if !so_path.is_file() {
        return Err(format!(
            "expected {} after compiling, but it is missing",
            so_path.display()
        ));
    }

    let res_out = build_dir.join("resources");
    let _ = fs::remove_dir_all(&res_out);
    copy_tree(&app.dir.join("resources"), &res_out)?;

    let wanted = match backend_override {
        Some(b) => b,
        None => match std::env::var("DRAGON_LINUX_BACKEND") {
            Ok(v) if !v.trim().is_empty() => LinuxBackend::parse(&v)?,
            _ => app.backend,
        },
    };

    let webkit_pkg = detect_webkit_pkg();
    let effective = match wanted {
        LinuxBackend::WebKit => {
            if webkit_pkg.is_none() {
                return Err(format!(
                    "GTK3 + WebKitGTK development headers not found, and `--backend webkit` was requested.\n\
                     The compiled app library is ready at {}.\n{}\n\
                     Or build with `--backend browser` for the zero-dependency fallback.",
                    so_path.display(),
                    webkit_install_hint()
                ));
            }
            LinuxBackend::WebKit
        }
        LinuxBackend::Browser => LinuxBackend::Browser,
        LinuxBackend::Auto => {
            if webkit_pkg.is_some() {
                LinuxBackend::WebKit
            } else {
                println!(
                    "  [linux] GTK3/WebKitGTK dev headers not found -- falling back to zero-dependency browser window backend."
                );
                println!("  [linux] {}", webkit_install_hint().replace('\n', "\n  [linux] "));
                LinuxBackend::Browser
            }
        }
    };

    let used = crate::packages::used_packages(&crate::packages::app_root_of(Path::new(&app.main)));
    let mut extra_pkgs: Vec<String> = Vec::new();
    let mut extra_ldflags: Vec<String> = Vec::new();
    for p in &used {
        for pc in p.linux_list("pkgConfig") {
            if !extra_pkgs.contains(&pc) {
                extra_pkgs.push(pc);
            }
        }
        for lf in p.linux_list("ldflags") {
            if !extra_ldflags.contains(&lf) {
                extra_ldflags.push(lf);
            }
        }
    }

    let cc = if which_exists("gcc") {
        "gcc"
    } else if which_exists("clang") {
        "clang"
    } else {
        "cc"
    };

    let src = app.dir.join("src");
    let mut plugin_srcs = Vec::new();
    collect_c_files(&src.join("plugins"), &mut plugin_srcs);

    let out_bin = build_dir.join(bin_name(&app.name));
    let mut cmd = Command::new(cc);
    if release {
        cmd.args(["-O2", "-DNDEBUG"]);
    } else {
        cmd.args(["-O0", "-g"]);
    }
    cmd.arg("-I").arg(&src);

    let backend_label = match effective {
        LinuxBackend::WebKit => {
            let wk = webkit_pkg.unwrap();
            if wk == "webkit2gtk-4.0" {
                cmd.arg("-DDGN_SOUP2");
            }
            cmd.arg(src.join("main_gtk.c"))
                .arg(src.join("dragon_host_gtk.c"))
                .arg(src.join("dragon_platform_gtk.c"))
                .arg(src.join("dragon_renderer_gtk.c"))
                .arg(src.join("dragon_plugins.c"));
            for ps in &plugin_srcs {
                cmd.arg(ps);
            }
            let mut pkgs = vec!["gtk+-3.0".to_string(), wk.to_string()];
            pkgs.extend(extra_pkgs.clone());
            cmd.args(pkg_config_flags("--cflags", &pkgs)?);
            cmd.arg("-L")
                .arg(&build_dir)
                .arg("-ldragon_app")
                .arg("-Wl,-rpath,$ORIGIN");
            cmd.args(pkg_config_flags("--libs", &pkgs)?);
            cmd.args(&extra_ldflags);
            cmd.args(["-lm", "-lpthread", "-o"]).arg(&out_bin);
            wk
        }
        LinuxBackend::Browser | LinuxBackend::Auto => {
            cmd.arg(src.join("main_browser.c"))
                .arg(src.join("dragon_plugins.c"));
            for ps in &plugin_srcs {
                cmd.arg(ps);
            }
            if !extra_pkgs.is_empty() && which_exists("pkg-config") {
                cmd.args(pkg_config_flags("--cflags", &extra_pkgs)?);
            }
            cmd.arg("-L")
                .arg(&build_dir)
                .arg("-ldragon_app")
                .arg("-Wl,-rpath,$ORIGIN");
            if !extra_pkgs.is_empty() && which_exists("pkg-config") {
                cmd.args(pkg_config_flags("--libs", &extra_pkgs)?);
            }
            cmd.args(&extra_ldflags);
            cmd.args(["-lm", "-lpthread", "-o"]).arg(&out_bin);
            "browser"
        }
    };

    println!("  [linux] Building host executable ({}) with {}...", backend_label, cc);
    let st = cmd
        .status()
        .map_err(|e| format!("failed to launch {}: {}", cc, e))?;
    if !st.success() {
        return Err(format!("Linux host build failed ({} exited with non-zero status)", cc));
    }

    println!("Built {} (backend: {})", out_bin.display(), backend_label);
    Ok(out_bin)
}

pub fn linux_run(release: bool, backend_override: Option<LinuxBackend>) -> Result<(), String> {
    if !cfg!(target_os = "linux") {
        linux_init()?;
        return Err(
            "Running a Linux app requires Linux. Project files were generated; run `dragon run --platform linux` on Linux."
                .into(),
        );
    }
    let exe = linux_build(release, backend_override)?;
    let st = Command::new(&exe)
        .status()
        .map_err(|e| format!("couldn't start {}: {}", exe.display(), e))?;
    if !st.success() {
        return Err(format!("{} exited with {}", exe.display(), st));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_linux_backends() {
        assert_eq!(LinuxBackend::parse("auto").unwrap(), LinuxBackend::Auto);
        assert_eq!(LinuxBackend::parse("webkit").unwrap(), LinuxBackend::WebKit);
        assert_eq!(LinuxBackend::parse("WebKitGTK").unwrap(), LinuxBackend::WebKit);
        assert_eq!(LinuxBackend::parse("gtk3").unwrap(), LinuxBackend::WebKit);
        assert_eq!(LinuxBackend::parse("browser").unwrap(), LinuxBackend::Browser);
        assert_eq!(LinuxBackend::parse("fallback").unwrap(), LinuxBackend::Browser);
        assert!(LinuxBackend::parse("qt").is_err());
    }

    #[test]
    fn reads_backend_flag_variants() {
        let a = vec!["dragon".into(), "build".into(), "--backend".into(), "browser".into()];
        assert_eq!(backend_from_args(&a).unwrap(), Some(LinuxBackend::Browser));
        let b = vec!["dragon".into(), "run".into(), "--backend=webkit".into()];
        assert_eq!(backend_from_args(&b).unwrap(), Some(LinuxBackend::WebKit));
        let c = vec!["dragon".into(), "run".into()];
        assert_eq!(backend_from_args(&c).unwrap(), None);
    }

    #[test]
    fn sanitizes_bin_name_and_c_string() {
        assert_eq!(bin_name("md-notes"), "md-notes");
        assert_eq!(bin_name("My App!"), "My_App_");
        assert_eq!(bin_name("123app"), "dragon_123app");
        assert_eq!(c_string("Hi \"Dragon\"\\n"), "\"Hi \\\"Dragon\\\"\\\\n\"");
    }
}
