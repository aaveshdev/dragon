"""`dragon linux init|build|run` and `build --platform linux`: the linux/ project (C host, Makefile,
renderer page, assets) built against build/libdragon_app.so by Direct. The generated files must equal the ones the
project should contain (stored hashes are not kept; the host templates are copied verbatim), and the host must serve the
app. Needs gcc or clang. Linux only."""
import json, os, re, shutil, signal, subprocess, sys, tempfile, time, urllib.request as u
from pathlib import Path
root = Path(__file__).resolve().parents[1]
def main():
    if not sys.platform.startswith('linux'):
        print('SKIP linux_project requires Linux'); return 0
    if not (shutil.which('gcc') or shutil.which('clang') or shutil.which('cc')):
        print('SKIP linux_project needs a C compiler for the host'); return 0
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    with tempfile.TemporaryDirectory() as t:
        app = Path(t) / 'app'
        shutil.copytree(root / 'examples/counter', app)
        (app / 'assets').mkdir()
        (app / 'assets/x.txt').write_text('asset')
        env = dict(os.environ, DRAGON_HOME=str(root), DRAGON_HEADLESS='1', DRAGON_LINUX_BACKEND='browser')
        run = lambda *a: subprocess.run([dragon, *a], cwd=app, env=env, capture_output=True, text=True, timeout=120)
        r = run('linux', 'init')
        assert r.returncode == 0 and 'Linux project written to' in r.stdout, r.stdout + r.stderr
        for f in ['Makefile', '.gitignore', 'src/main_gtk.c', 'src/main_browser.c', 'src/dragon_app.h', 'src/dragon_app_info.h',
                  'src/dragon_plugins.c', 'resources/renderer.html', 'resources/MaterialIcons-Regular.ttf', 'resources/assets/x.txt']:
            assert (app / 'linux' / f).exists(), f
        assert not (app / 'linux/build').exists()
        for name in ['dragon_host_gtk.c', 'dragon_json.h', 'main_browser.c']:
            assert (app / 'linux/src' / name).read_bytes() == (root / 'app/hosts/linux/c' / name).read_bytes()
        info = (app / 'linux/src/dragon_app_info.h').read_text()
        assert '#define DRAGON_APP_WIDTH 960' in info and 'DRAGON_APP_NAME' in info
        r = run('build', '--platform', 'linux', '--backend', 'browser')
        assert r.returncode == 0 and 'backend: browser' in r.stdout, r.stdout + r.stderr
        exe = next(p for p in (app / 'linux/build').iterdir() if p.is_file() and os.access(p, os.X_OK) and p.suffix == '')
        assert (app / 'linux/build/libdragon_app.so').exists() and (app / 'linux/build/resources/assets/x.txt').exists()
        r = run('linux', 'build', '--backend', 'webkit')
        if 'not found' in r.stdout + r.stderr:
            assert r.returncode != 0 and 'GTK3 + WebKitGTK' in r.stdout + r.stderr
        proc = subprocess.Popen([str(exe)], cwd=app, env=env, stdout=subprocess.PIPE, text=True)
        try:
            line = proc.stdout.readline()
            url = re.search(r'http://127\.0\.0\.1:\d+/\?token=\w+', line).group(0)
            base = url.split('/?')[0]; tok = url.split('token=')[1]
            def get(p, data=None):
                rq = u.Request(base + p + ('&' if '?' in p else '?') + 'token=' + tok, data=data, method='POST' if data is not None else 'GET')
                return u.urlopen(rq, timeout=10).read()
            page = get('/')
            assert b'<html' in page.lower()
        finally:
            proc.send_signal(signal.SIGTERM); proc.wait(timeout=10)
    print('PASS linux_project: linux/ project written, library and C host built, host serves the page')
    return 0
if __name__ == '__main__':
    raise SystemExit(main())
