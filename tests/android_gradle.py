"""`dragon build --platform android` runs Gradle and `dragon run --platform android` installs with adb.
Gradle and adb are replaced by stub scripts, so this checks the command flow and the package id, not a real
Android build. Linux only."""
import os, shutil, stat, subprocess, sys, tempfile, json
from pathlib import Path
root = Path(__file__).resolve().parents[1]
def main():
    if not sys.platform.startswith('linux'):
        print('SKIP android_gradle requires Linux'); return 0
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); bin = t / 'bin'; bin.mkdir(); proj = t / 'app'
        (bin / 'gradle').write_text('#!/bin/sh\n[ "$1" = "-v" ] && exit 0\nif [ "$1" = wrapper ]; then printf \'echo "[gradlew] $@"\\nmkdir -p app/build/outputs/apk/debug app/build/outputs/apk/release\\ntouch app/build/outputs/apk/debug/app-debug.apk app/build/outputs/apk/release/app-release-unsigned.apk\\n\' > gradlew; fi\n')
        (bin / 'adb').write_text('#!/bin/sh\necho "[adb] $@"\n[ "$1" = devices ] && printf "List of devices attached\\nABC123\\tdevice\\n"\nexit 0\n')
        for f in bin.iterdir(): f.chmod(f.stat().st_mode | stat.S_IEXEC)
        shutil.copytree(root / 'examples' / 'counter', proj)
        (proj / 'package.json').write_text(json.dumps({'name': 'demo', 'package': 'dev.test.demo', 'main': 'lib/main.dgn', 'platforms': ['android']}))
        env = dict(os.environ, DRAGON_HOME=str(root), PATH=str(bin) + os.pathsep + os.environ['PATH'])
        def run(*a):
            return subprocess.run([dragon, *a], cwd=proj, env=env, capture_output=True, text=True, timeout=120)
        # The project carries a real Gradle wrapper; the stub takes its place.
        run('android', 'init')
        (proj / 'android/gradlew').write_text('echo "[gradlew] $@"\nmkdir -p app/build/outputs/apk/debug app/build/outputs/apk/release\ntouch app/build/outputs/apk/debug/app-debug.apk app/build/outputs/apk/release/app-release-unsigned.apk\n')
        r = run('build', '.', '--platform', 'android')
        ok = r.returncode == 0 and 'app-debug.apk' in r.stdout and 'assembleDebug' in r.stdout
        gr = (proj / 'android/app/build.gradle.kts').read_text() if (proj / 'android/app/build.gradle.kts').exists() else ''
        ok = ok and 'applicationId = "dev.test.demo"' in gr and 'targetSdk = 36' in gr and 'versionCode = 1' in gr
        r2 = run('build', '.', '--platform', 'android', '--release')
        ok = ok and r2.returncode == 0 and 'bundleRelease assembleRelease' in r2.stdout and 'unsigned' in r2.stdout
        # an existing android/ project is kept: only the native library and assets change
        (proj / 'android/.dragon-direct').unlink()      # a project Dragon did not write itself
        mark = proj / 'android/app/build.gradle.kts'
        mark.write_text(mark.read_text() + '// mine\n')
        r2b = run('build', '.', '--platform', 'android')
        ok = ok and r2b.returncode == 0 and 'kept' in r2b.stdout and mark.read_text().endswith('// mine\n')
        r3 = run('run', '--platform', 'android')
        ok = ok and r3.returncode == 0 and 'install -r' in r3.stdout and 'dev.test.demo/dev.test.demo.MainActivity' in r3.stdout
        if not ok:
            for x in (r, r2, r3): print(x.returncode, x.stdout, x.stderr)
            print('FAIL android_gradle'); return 1
    print('PASS android_gradle: build runs Gradle, --release, run installs and starts (stub Gradle and adb)')
    return 0

def _abis():
    import json, shutil, subprocess, tempfile
    from pathlib import Path
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    def build(abis):
        with tempfile.TemporaryDirectory() as t:
            app = Path(t) / 'app'; shutil.copytree(root / 'examples/counter', app)
            pj = app / 'package.json'; meta = json.loads(pj.read_text())
            if abis is not None: meta['abis'] = abis
            pj.write_text(json.dumps(meta))
            env = dict(os.environ, DRAGON_HOME=str(root), PATH='/usr/bin:/bin')
            r = subprocess.run([dragon, 'android', 'init'], cwd=app, env=env, capture_output=True, text=True, timeout=120)
            libs = {p.parent.name: p.read_bytes() for p in app.rglob('libdragon_lib.so')}
            build.gradle = ''.join(g.read_text() for g in app.rglob('build.gradle.kts'))
            return r, libs
    r, libs = build(['arm64-v8a', 'armeabi-v7a'])
    assert 'abiFilters += listOf("arm64-v8a", "armeabi-v7a")' in build.gradle, build.gradle
    assert r.returncode == 0 and sorted(libs) == ['arm64-v8a', 'armeabi-v7a'] and 'Skipping' not in r.stdout, (sorted(libs), r.stdout + r.stderr)
    import struct
    v7 = libs['armeabi-v7a']
    assert v7[:5] == b'\x7fELF\x01' and struct.unpack_from('<H', v7, 18)[0] == 40 and struct.unpack_from('<I', v7, 36)[0] & 0xff000000 == 0x05000000
    r, libs = build(['armeabi-v7a', 'x86'])
    assert r.returncode == 0 and sorted(libs) == ['armeabi-v7a'] and 'Skipping ABI x86' in r.stdout, (sorted(libs), r.stdout + r.stderr)
    r, libs = build(None)
    assert r.returncode == 0 and sorted(libs) == ['arm64-v8a', 'armeabi-v7a', 'x86_64'], sorted(libs)
    print('PASS android abis from package.json: arm64-v8a, armeabi-v7a (ELF32 ARM EABI5) and x86_64 are built, x86 is skipped with a note')
if __name__ == '__main__':
    rc = main()
    _abis()
    raise SystemExit(rc)
