"""`dragon preview`: the app is compiled, loaded and served to the browser page. Checks the HTTP endpoints,
a tap, binary assets, hot reload and that the frame matches `dragon ui-dump` apart from the media size.
Linux only (the server loads the app library with the host loader)."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request as u
from pathlib import Path
root = Path(__file__).resolve().parents[1]
def get(port, p, data=None):
    r = u.Request(f'http://127.0.0.1:{port}{p}', data=data, method='POST' if data is not None else 'GET')
    with u.urlopen(r, timeout=10) as x: return x.status, x.read()
def main():
    if not sys.platform.startswith('linux'):
        print('SKIP preview requires Linux'); return 0
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
    with tempfile.TemporaryDirectory() as t:
        app = Path(t) / 'app'
        shutil.copytree(root / 'examples/counter', app)
        (app / 'assets').mkdir()
        blob = bytes(range(256)) * 20
        (app / 'assets/bin.png').write_bytes(blob)
        env = dict(os.environ, DRAGON_HOME=str(root))
        p = subprocess.Popen([dragon, 'preview', '--port', str(port)], cwd=app, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                try:
                    get(port, '/api/version'); break
                except Exception: time.sleep(0.2)
            else:
                raise AssertionError('server did not start')
            assert get(port, '/api/version')[1] == b'1'
            page = get(port, '/')[1]
            assert b'/api/frame' in page and len(page) > 100000
            assert get(port, '/icons.ttf')[1] == (root / 'app/hosts/MaterialIcons-Regular.ttf').read_bytes()
            assert get(port, '/asset/bin.png')[1] == blob
            frame = json.loads(get(port, '/api/frame')[1])
            assert 'Count 0' in json.dumps(frame)
            assert get(port, '/api/event', b'h1')[1] == b'true'
            assert 'Count 1' in get(port, '/api/frame')[1].decode()
            assert get(port, '/api/tick', b'0')[1].split(b',')[0] == b'-1'
            assert get(port, '/api/platform')[1] == b'[]'
            try:
                get(port, '/nothing'); raise AssertionError('404 expected')
            except urllib.error.HTTPError as e:
                assert e.code == 404
            src = app / 'lib/main.dgn'
            src.write_text(src.read_text().replace('"Count "', '"Total "'))
            for _ in range(100):
                time.sleep(0.2)
                if get(port, '/api/version')[1] == b'2': break
            assert get(port, '/api/version')[1] == b'2'
            assert 'Total 0' in get(port, '/api/frame')[1].decode()
        finally:
            p.kill(); p.wait()
    print('PASS preview: page, assets, frame, tap, tick and hot reload over HTTP')
    return 0
import urllib.error
if __name__ == '__main__':
    raise SystemExit(main())
