"""Subcommands and flags: dragon windows|ios init|build, --simulator, --watch rebuild loop and
the flags Dragon accepts but has no use for."""
import os, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
root = Path(__file__).resolve().parents[1]
def main():
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); app = t / 'app'
        shutil.copytree(root / 'examples/counter', app)
        env = dict(os.environ, DRAGON_HOME=str(root), PATH='/usr/bin:/bin')
        run = lambda *a, **k: subprocess.run([dragon, *a], cwd=app, env=env, capture_output=True, text=True, timeout=120, **k)
        r = run('windows', 'init')
        assert r.returncode == 0 and (app / 'windows/Native/dragon_lib.dll').exists() and 'inputs written' in r.stdout, r.stdout + r.stderr
        r = run('ios', 'build', '--simulator')
        assert r.returncode == 0 and (app / 'ios/Native/dragon_lib.xcframework/ios-arm64_x86_64-simulator/libdragon_lib.a').exists()
        assert not (app / 'ios/Native/dragon_lib.xcframework/ios-arm64').exists()
        r = run('windows', 'bogus'); assert r.returncode == 2 and 'Usage' in r.stdout
        out = t / 'prog'
        r = run('-c', 'lib/main.dgn', '--app', '--keep-c', '--android-api', '30', '--ios-min', '15', '--aot', '--web', '-o', str(out))
        assert r.returncode == 0 and 'no C to keep' in r.stdout and 'ignored' in r.stdout, r.stdout + r.stderr
        r = run('--embed-dir', 'x'); assert r.returncode != 0 and 'not supported' in r.stdout + r.stderr
        # --watch: a stub Gradle and adb let the loop run end to end
        bin = t / 'bin'; bin.mkdir()
        (bin / 'gradle').write_text('#!/bin/sh\n[ "$1" = "-v" ] && exit 0\nif [ "$1" = wrapper ]; then printf \'mkdir -p app/build/outputs/apk/debug\\ntouch app/build/outputs/apk/debug/app-debug.apk\\n\' > gradlew; fi\n')
        (bin / 'adb').write_text('#!/bin/sh\n[ "$1" = devices ] && printf "List of devices attached\\nABC\\tdevice\\n"\nexit 0\n')
        for f in bin.iterdir(): f.chmod(0o755)
        env2 = dict(env, PATH=f'{bin}:/usr/bin:/bin')
        # the project's real Gradle wrapper would download and build for minutes
        assert run('android', 'init').returncode == 0
        (app / 'android/gradlew').write_text('mkdir -p app/build/outputs/apk/debug\ntouch app/build/outputs/apk/debug/app-debug.apk\n')
        w = subprocess.Popen([dragon, 'run', '--platform', 'android', '--watch'], cwd=app, env=env2, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            time.sleep(15)
            src = app / 'lib/main.dgn'; src.write_text(src.read_text() + '\n// edit\n')
            time.sleep(20)
        finally:
            os.killpg(w.pid, signal.SIGKILL); text = w.communicate()[0]
        assert 'Watch mode' in text and 'Change detected' in text and text.count('Running on') >= 2, text
    print('PASS subcommands: windows/ios init and build, --simulator, accepted flags, --watch')
    return 0
if __name__ == '__main__':
    raise SystemExit(main())
