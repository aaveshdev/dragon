#![cfg(target_os = "linux")]

use std::ffi::{CStr, CString};
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::os::raw::{c_char, c_int};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde_json::Value;

struct TempDir(PathBuf);

impl TempDir {
    fn new(tag: &str) -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = std::env::temp_dir().join(format!(
            "dragon_linux_test_{}_{}_{}",
            tag,
            std::process::id(),
            nanos
        ));
        fs::create_dir_all(&dir).expect("create temp dir");
        TempDir(dir)
    }
    fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

struct ChildGuard(Option<Child>);

impl ChildGuard {
    fn new(c: Child) -> Self {
        Self(Some(c))
    }
    fn wait_with_timeout(&mut self, timeout: Duration) -> Option<std::process::ExitStatus> {
        let child = self.0.as_mut()?;
        let start = Instant::now();
        while start.elapsed() < timeout {
            if let Ok(Some(st)) = child.try_wait() {
                self.0 = None;
                return Some(st);
            }
            std::thread::sleep(Duration::from_millis(25));
        }
        None
    }
}

impl Drop for ChildGuard {
    fn drop(&mut self) {
        if let Some(mut c) = self.0.take() {
            let _ = c.kill();
            let _ = c.wait();
        }
    }
}

fn dragon_bin() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_dragon"))
}

fn http_request(host_port: &str, method: &str, path: &str, body: &str) -> (u16, Vec<u8>) {
    let mut stream = TcpStream::connect(host_port).expect("connect to loopback server");
    stream
        .set_read_timeout(Some(Duration::from_secs(5)))
        .expect("set read timeout");
    let req = format!(
        "{} {} HTTP/1.1\r\nHost: {}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
        method,
        path,
        host_port,
        body.len(),
        body
    );
    stream.write_all(req.as_bytes()).expect("write request");
    let mut raw = Vec::new();
    stream.read_to_end(&mut raw).expect("read response");
    let sep = raw
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .expect("HTTP header separator");
    let head = String::from_utf8_lossy(&raw[..sep]);
    let status = head
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse::<u16>().ok())
        .expect("HTTP status code");
    (status, raw[sep + 4..].to_vec())
}

fn find_button_handler(node: &Value) -> Option<String> {
    if node.get("type").and_then(|v| v.as_str()) == Some("button") {
        if let Some(id) = node.get("onPressed").and_then(|v| v.as_str()) {
            return Some(id.to_string());
        }
    }
    if let Some(obj) = node.as_object() {
        for v in obj.values() {
            if let Some(found) = find_button_handler(v) {
                return Some(found);
            }
        }
    } else if let Some(arr) = node.as_array() {
        for v in arr {
            if let Some(found) = find_button_handler(v) {
                return Some(found);
            }
        }
    }
    None
}

fn verify_rpath_has_origin(bin: &Path) {
    let out = Command::new("readelf").args(["-d"]).arg(bin).output();
    if let Ok(o) = out {
        if o.status.success() {
            let text = String::from_utf8_lossy(&o.stdout);
            assert!(
                text.contains("$ORIGIN"),
                "expected $ORIGIN in ELF dynamic section of {}, got:\n{}",
                bin.display(),
                text
            );
        }
    }
}

#[test]
fn linux_scaffold_build_abi_and_backends() {
    let tmp = TempDir::new("e2e");
    let dragon = dragon_bin();

    // 1. Scaffold a Linux-only Dragon project
    let create = Command::new(&dragon)
        .args(["create", "test_linux_app", "--platforms", "linux"])
        .current_dir(tmp.path())
        .output()
        .expect("run dragon create");
    assert!(
        create.status.success(),
        "dragon create failed:\nstdout:\n{}\nstderr:\n{}",
        String::from_utf8_lossy(&create.stdout),
        String::from_utf8_lossy(&create.stderr)
    );

    let proj = tmp.path().join("test_linux_app");
    let pkg: Value =
        serde_json::from_str(&fs::read_to_string(proj.join("package.json")).unwrap()).unwrap();
    assert_eq!(pkg["platforms"], serde_json::json!(["linux"]));
    assert_eq!(pkg["linux"]["width"], 960);
    assert_eq!(pkg["linux"]["height"], 680);

    for rel in [
        "linux/Makefile",
        "linux/src/dragon_app.h",
        "linux/src/dragon_app_info.h",
        "linux/src/dragon_plugins.c",
        "linux/src/main_gtk.c",
        "linux/src/main_browser.c",
        "linux/resources/renderer.html",
        "linux/resources/MaterialIcons-Regular.ttf",
    ] {
        assert!(proj.join(rel).is_file(), "missing scaffolded file: {}", rel);
    }

    // Write a compact app that exposes RT.platform and an interactive counter
    let app_src = r#"import "dragon/ui" as *

class ProbeApp extends Component {
    func state() { return {count: 0} }

    func build(ctx, s) {
        inc = func() { ctx.set({count: s.count + 1}) }
        return Screen(
            topBar: TopBar(title: Text("Linux Probe")),
            body: Col([
                Text("platform=" + RT.platform),
                Text("count=" + str(s.count)),
                Button("Increment", onTap: inc)
            ], gap: 12)
        )
    }
}

func main() {
    runApp(App(title: "Linux Probe", home: ProbeApp()))
}
"#;
    fs::write(proj.join("lib/main.dgn"), app_src).expect("write probe main.dgn");

    // 2. Build zero-dependency browser fallback backend
    let build_browser = Command::new(&dragon)
        .args(["build", "--platform", "linux", "--backend", "browser"])
        .current_dir(&proj)
        .output()
        .expect("run dragon build --backend browser");
    assert!(
        build_browser.status.success(),
        "browser backend build failed:\nstdout:\n{}\nstderr:\n{}",
        String::from_utf8_lossy(&build_browser.stdout),
        String::from_utf8_lossy(&build_browser.stderr)
    );

    let build_dir = proj.join("linux/build");
    let so_path = build_dir.join("libdragon_app.so");
    let exe_path = build_dir.join("test_linux_app");
    assert!(so_path.is_file(), "libdragon_app.so missing");
    assert!(exe_path.is_file(), "host executable missing");
    assert!(build_dir.join("resources/renderer.html").is_file());
    assert!(build_dir.join("resources/MaterialIcons-Regular.ttf").is_file());
    verify_rpath_has_origin(&exe_path);

    // 3. Load libdragon_app.so directly and verify all 11 C ABI exports + RT.platform + events
    unsafe {
        type FnInit = unsafe extern "C" fn(*const c_char, *const c_char) -> *const c_char;
        type FnRender = unsafe extern "C" fn() -> *const c_char;
        type FnEvent = unsafe extern "C" fn(*const c_char) -> c_int;
        type FnIsDirty = unsafe extern "C" fn() -> c_int;
        type FnTick = unsafe extern "C" fn(i64) -> i64;
        type FnPlatformCalls = unsafe extern "C" fn() -> *const c_char;
        type FnPlatformResult = unsafe extern "C" fn(*const c_char, *const c_char) -> c_int;
        type FnBack = unsafe extern "C" fn() -> c_int;
        type FnSetMedia = unsafe extern "C" fn(*const c_char) -> c_int;
        type FnLifecycle = unsafe extern "C" fn(*const c_char) -> c_int;
        type FnLastError = unsafe extern "C" fn() -> *const c_char;

        let lib = libloading::Library::new(&so_path).expect("dlopen libdragon_app.so");
        let init: libloading::Symbol<FnInit> = lib.get(b"dgn_app_init").expect("dgn_app_init");
        let render: libloading::Symbol<FnRender> =
            lib.get(b"dgn_app_render").expect("dgn_app_render");
        let event: libloading::Symbol<FnEvent> = lib.get(b"dgn_app_event").expect("dgn_app_event");
        let _is_dirty: libloading::Symbol<FnIsDirty> =
            lib.get(b"dgn_app_is_dirty").expect("dgn_app_is_dirty");
        let _tick: libloading::Symbol<FnTick> = lib.get(b"dgn_app_tick").expect("dgn_app_tick");
        let _pcalls: libloading::Symbol<FnPlatformCalls> = lib
            .get(b"dgn_app_platform_calls")
            .expect("dgn_app_platform_calls");
        let _pres: libloading::Symbol<FnPlatformResult> = lib
            .get(b"dgn_app_platform_result")
            .expect("dgn_app_platform_result");
        let _back: libloading::Symbol<FnBack> = lib.get(b"dgn_app_back").expect("dgn_app_back");
        let _set_media: libloading::Symbol<FnSetMedia> =
            lib.get(b"dgn_app_set_media").expect("dgn_app_set_media");
        let _lifecycle: libloading::Symbol<FnLifecycle> =
            lib.get(b"dgn_app_lifecycle").expect("dgn_app_lifecycle");
        let last_err: libloading::Symbol<FnLastError> =
            lib.get(b"dgn_app_last_error").expect("dgn_app_last_error");

        let docs_dir = tmp.path().join("docs");
        fs::create_dir_all(&docs_dir).unwrap();
        let c_docs = CString::new(docs_dir.to_str().unwrap()).unwrap();
        let c_media = CString::new(
            r#"{"width":960,"height":680,"pixelRatio":1,"top":0,"bottom":0,"left":0,"right":0,"keyboard":0,"brightness":"light","textScale":1.0,"locale":"en_US"}"#,
        )
        .unwrap();

        let err_ptr = init(c_docs.as_ptr(), c_media.as_ptr());
        let err_str = CStr::from_ptr(err_ptr).to_string_lossy();
        assert!(err_str.is_empty(), "dgn_app_init returned error: {}", err_str);

        let frame1_str = CStr::from_ptr(render()).to_string_lossy().into_owned();
        let frame1: Value = serde_json::from_str(&frame1_str).expect("valid frame 1 JSON");
        assert_eq!(frame1["v"], 1);
        assert!(frame1.get("error").is_none() || frame1["error"].is_null());
        assert!(
            frame1_str.contains("platform=linux"),
            "expected RT.platform == linux in frame, got: {}",
            frame1_str
        );
        assert!(frame1_str.contains("count=0"));

        let btn_id = find_button_handler(&frame1["root"]).expect("button onPressed handler id");
        let c_evt = CString::new(btn_id).unwrap();
        assert_eq!(event(c_evt.as_ptr()), 1, "dgn_app_event should return 1");

        let frame2_str = CStr::from_ptr(render()).to_string_lossy().into_owned();
        assert!(
            frame2_str.contains("count=1"),
            "expected count=1 after tap, got: {}",
            frame2_str
        );
        let le = CStr::from_ptr(last_err()).to_string_lossy();
        assert!(le.is_empty(), "unexpected dgn_app_last_error: {}", le);
    }

    // 4. Exercise browser fallback host in DRAGON_HEADLESS=1 mode
    let mut child = Command::new(&exe_path)
        .env("DRAGON_HEADLESS", "1")
        .env("XDG_DATA_HOME", tmp.path().join("xdg_data"))
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("spawn browser host headless");
    let stdout = child.stdout.take().expect("child stdout");
    let mut stderr = child.stderr.take().expect("child stderr");
    let mut guard = ChildGuard::new(child);

    let mut line = String::new();
    let mut reader = BufReader::new(stdout);
    reader
        .read_line(&mut line)
        .expect("read listening URL line");
    let url = match line
        .split_whitespace()
        .find(|w| w.starts_with("http://127.0.0.1:"))
    {
        Some(u) => u,
        None => {
            let mut err_buf = String::new();
            let _ = stderr.read_to_string(&mut err_buf);
            let st = guard.wait_with_timeout(Duration::from_secs(2));
            panic!(
                "listening URL not found in stdout={:?}, stderr={:?}, status={:?}",
                line, err_buf, st
            );
        }
    };
    let rest = url.strip_prefix("http://").unwrap();
    let (host_port, query) = rest.split_once("/?token=").expect("url format");
    let token = query.trim();
    assert_eq!(token.len(), 32, "expected 128-bit hex token");

    // Unauthenticated API access must be rejected with 403
    let (unauth_status, _) = http_request(host_port, "GET", "/api/frame", "");
    assert_eq!(unauth_status, 403, "unauthenticated /api/frame must be 403");

    // Authenticated frame fetch must succeed and contain platform=linux
    let (frame_status, frame_body) =
        http_request(host_port, "GET", &format!("/api/frame?token={}", token), "");
    assert_eq!(frame_status, 200);
    let body_str = String::from_utf8_lossy(&frame_body);
    assert!(body_str.contains("platform=linux"));
    assert!(body_str.contains("count=0"));

    // Font asset serves cleanly
    let (font_status, font_body) = http_request(host_port, "GET", "/icons.ttf", "");
    assert_eq!(font_status, 200);
    assert!(font_body.len() > 1024, "expected MaterialIcons TTF bytes");

    // Clean shutdown via /api/close
    let (close_status, _) =
        http_request(host_port, "POST", &format!("/api/close?token={}", token), "");
    assert_eq!(close_status, 200);
    let exit = guard
        .wait_with_timeout(Duration::from_secs(5))
        .expect("browser host should exit cleanly after /api/close");
    assert!(exit.success(), "browser host exited with {}", exit);

    // 5. If GTK3 + WebKitGTK dev headers are installed, also build and inspect the webkit backend
    let has_webkit = Command::new("pkg-config")
        .args(["--exists", "gtk+-3.0", "webkit2gtk-4.1"])
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
        || Command::new("pkg-config")
            .args(["--exists", "gtk+-3.0", "webkit2gtk-4.0"])
            .status()
            .map(|s| s.success())
            .unwrap_or(false);

    if has_webkit {
        let build_wk = Command::new(&dragon)
            .args(["build", "--platform", "linux", "--backend", "webkit"])
            .current_dir(&proj)
            .output()
            .expect("run dragon build --backend webkit");
        assert!(
            build_wk.status.success(),
            "webkit backend build failed:\nstdout:\n{}\nstderr:\n{}",
            String::from_utf8_lossy(&build_wk.stdout),
            String::from_utf8_lossy(&build_wk.stderr)
        );
        verify_rpath_has_origin(&exe_path);
        let ldd = Command::new("ldd").arg(&exe_path).output().expect("run ldd");
        assert!(ldd.status.success());
        let ldd_out = String::from_utf8_lossy(&ldd.stdout);
        assert!(
            ldd_out.contains("libdragon_app.so"),
            "expected libdragon_app.so in ldd:\n{}",
            ldd_out
        );
        assert!(
            ldd_out.contains("libwebkit2gtk"),
            "expected libwebkit2gtk in ldd:\n{}",
            ldd_out
        );
        assert!(
            ldd_out.contains("libgtk-3"),
            "expected libgtk-3 in ldd:\n{}",
            ldd_out
        );
    }
}

#[test]
fn linux_multiplatform_and_invalid_backend_handling() {
    let tmp = TempDir::new("multi");
    let dragon = dragon_bin();

    let create = Command::new(&dragon)
        .args(["create", "multi_app", "--platforms", "android,linux"])
        .current_dir(tmp.path())
        .output()
        .expect("run dragon create multi");
    assert!(
        create.status.success(),
        "multi-platform create failed:\n{}",
        String::from_utf8_lossy(&create.stderr)
    );

    let proj = tmp.path().join("multi_app");
    assert!(proj.join("android").is_dir());
    assert!(proj.join("linux").is_dir());

    let bad = Command::new(&dragon)
        .args(["build", "--platform", "linux", "--backend", "bogus"])
        .current_dir(&proj)
        .output()
        .expect("run dragon build bogus backend");
    assert!(!bad.status.success(), "expected failure for unknown backend");
    let err = String::from_utf8_lossy(&bad.stderr);
    assert!(
        err.contains("unknown Linux backend"),
        "expected helpful error message, got: {}",
        err
    );
}
