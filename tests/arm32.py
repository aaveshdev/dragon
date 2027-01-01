"""linux-arm32 and android-arm32 (ARMv7-A, ARM state, EABI5, soft-float calling convention) run under qemu-arm with an
armel glibc sysroot. Covers the reference programs, a runtime tour compared with the x86-64 build, ELF32 layout,
C-callable library exports, JNI exports against a mock JNIEnv, the UI app entry points, and self-hosting: the compiler
built for ARM32 rebuilds itself under qemu-arm to the same bytes, and builds the x86-64 compiler to the same bytes too.
Android/bionic and real hardware are not exercised here."""
import os, shutil, struct, subprocess as sp, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
env = dict(os.environ, DRAGON_HOME=str(root), PATH='/usr/bin:/bin')
SYSROOT = os.environ.get('ARM32_SYSROOT', '/tmp/w_mem/arm32/sysroot-el/usr/arm-linux-gnueabi')
def run(cmd, **k):
    return sp.run(cmd, env=env, capture_output=True, text=True, timeout=k.pop('timeout', 120), **k)
def build(src, out, *flags, target='linux-arm32'):
    r = run([dragon, *flags, str(src), '-o', str(out), '--target', target]) if flags else run([dragon, '-c', str(src), '-o', str(out), '--target', target])
    assert r.returncode == 0 and not r.stdout.strip(), (src, r.stdout + r.stderr)
def qemu(args, **k):
    return sp.run(['qemu-arm', '-L', SYSROOT, *map(str, args)], env=dict(env, PATH=os.environ.get('PATH', '/usr/bin:/bin')), capture_output=True, timeout=k.pop('timeout', 60), **k)
def main(only=None):
    if not shutil.which('qemu-arm') or not os.path.isdir(SYSROOT):
        print('SKIP arm32: qemu-arm or the armel sysroot is unavailable'); return 0
    bad = []
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        # ELF32 layout
        build(root / 'tests/additional/lists.dgn', t / 'lists')
        d = (t / 'lists').read_bytes()
        assert d[:5] == b'\x7fELF\x01' and struct.unpack_from('<H', d, 18)[0] == 40, 'not an ELF32 ARM file'
        assert struct.unpack_from('<I', d, 36)[0] == 0x05000200 and b'/lib/ld-linux.so.3\0' in d[:1024]
        print('PASS arm32 ELF header: ELF32, EM_ARM, EABI5 soft-float, interpreter ld-linux.so.3')
        # reference programs
        cases = sorted(p for f in ('reference', 'additional') for p in (root / 'tests' / f).glob('*.out'))
        for p in cases:
            if only and p.stem not in only: continue
            exe = t / p.stem
            try:
                build(p.with_suffix('.dgn'), exe)
                q = qemu([exe], cwd=t)
            except (AssertionError, sp.TimeoutExpired) as e:
                bad.append(p.stem); print('FAIL', p.stem, str(e)[:150]); continue
            if q.returncode or q.stdout != p.read_bytes():
                bad.append(p.stem); print('FAIL', p.stem, q.returncode, q.stderr[:100], q.stdout[:60])
        print('arm32 reference programs', len(cases) - len(bad), 'of', len(cases), 'matched')
        if only: return 1 if bad else 0
        # runtime tour compared with the native build
        build(root / 'tests/arm32/runtime.dgn', t / 'rt')
        want = run([dragon, str(root / 'tests/arm32/runtime.dgn')]).stdout
        got = qemu([t / 'rt'], cwd=t).stdout.decode()
        if got != want: bad.append('runtime'); print('FAIL runtime tour\n', got, '\n', want)
        else: print('PASS arm32 runtime tour matches the x86-64 build')
        zig = shutil.which('zig')
        if zig:
            def cc(src, out):
                r = sp.run([zig, 'cc', '-target', 'arm-linux-gnueabi', '-O1', str(src), '-o', str(out), '-ldl'], capture_output=True, text=True, timeout=120)
                assert r.returncode == 0, r.stderr
            cc(root / 'tests/arm32/lib_harness.c', t / 'libh')
            r = run([dragon, '--lib', str(root / 'tests/arm32/lib.dgn'), '--target', 'linux-arm32', '-o', str(t / 'lib1')]); assert r.returncode == 0, r.stdout + r.stderr
            q = qemu([t / 'libh', t / 'lib1.so'])
            if q.stdout.decode() != 'add=42\nadd big=5000000007\nscale=10.000\ngreet=hi arm\n': bad.append('exports'); print('FAIL exports', q.stdout, q.stderr)
            else: print('PASS arm32 shared library: int64, double and string exports follow the C calling convention')
            cc(root / 'tests/arm32/jni_harness.c', t / 'jh')
            r = run([dragon, '--lib', str(root / 'tests/nl2.dgn'), '--target', 'linux-arm32', '-o', str(t / 'jni'), '--jni-class', 'Native', '--jni-package', 'org.demo']); assert r.returncode == 0, r.stdout + r.stderr
            q = qemu([t / 'jh', t / 'libjni.so'])
            if q.stdout.decode() != 'hi Dragon!\nhi !\n-9223372036854775808\n42\n5.0\n1 0\n3\nA,BC,DEF,\n': bad.append('jni'); print('FAIL jni', q.stdout, q.stderr)
            else: print('PASS arm32 JNI exports against a mock JNIEnv (strings, long, double, boolean, String[])')
            cc(root / 'tests/arm32/ui_harness.c', t / 'uh')
            r = run([dragon, '--app', str(root / 'examples/counter/lib/main.dgn'), '--target', 'linux-arm32', '-o', str(t / 'ui'), '--jni-class', 'Native', '--jni-package', 'org.demo']); assert r.returncode == 0, r.stdout + r.stderr
            q = qemu([t / 'uh', t / 'ui']).stdout.decode()
            if '"text":"Count 0"' not in q or 'tick=-1' not in q: bad.append('ui'); print('FAIL ui', q[:300])
            else: print('PASS arm32 UI app: init, render and tick through the JNI entry points')
        else:
            print('SKIP arm32 C harness tests: zig is unavailable')
        # self-hosting
        r = run([dragon, '--rebuild', '--target', 'linux-arm32', '-o', str(t / 'd32')]); assert r.returncode == 0, r.stdout + r.stderr
        r = qemu([t / 'd32', '--rebuild', '-o', t / 'd32b'], timeout=1500)
        if r.returncode or (t / 'd32b').read_bytes() != (t / 'd32').read_bytes(): bad.append('selfhost'); print('FAIL ARM32 self-hosting', r.stdout[:200], r.stderr[:200])
        else: print('PASS arm32 compiler rebuilds itself under qemu-arm to identical bytes')
        r = qemu([t / 'd32', '--rebuild', '--target', 'linux-x64', '-o', t / 'x64c'], timeout=1500)
        if r.returncode or (t / 'x64c').read_bytes() != Path(dragon).read_bytes(): bad.append('crossbuild'); print('FAIL ARM32 compiler output differs from the native compiler')
        else: print('PASS arm32 compiler builds the x86-64 compiler to identical bytes')
    return 1 if bad else 0
if __name__ == '__main__': raise SystemExit(main(sys.argv[1:] or None))
