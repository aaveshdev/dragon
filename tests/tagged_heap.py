"""Android arm64 returns malloc pointers with 0xb4 in the top byte. Run a program that collects
garbage under qemu-aarch64 with a malloc that tags pointers the same way.
Needs qemu-aarch64, zig and an aarch64 glibc tree (DRAGON_ARM64_SYSROOT, e.g. the
libc6-arm64-cross package unpacked); skipped otherwise."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parent.parent
sysroot = os.environ.get('DRAGON_ARM64_SYSROOT', '')
if not (shutil.which('qemu-aarch64') and shutil.which('zig') and sysroot and Path(sysroot, 'lib/ld-linux-aarch64.so.1').exists()):
    print('SKIP tagged heap pointers (needs qemu-aarch64, zig and DRAGON_ARM64_SYSROOT)')
    raise SystemExit(0)
env = dict(os.environ, DRAGON_HOME=str(root))
tmp = Path(tempfile.mkdtemp())
shim = tmp / 'tagging_malloc.so'
subprocess.run(['zig', 'cc', '-target', 'aarch64-linux-gnu.2.39', '-shared', '-fPIC', '-O1', '-o', shim,
                root / 'tests/tagged_heap/tagging_malloc.c'], check=True)
exe = tmp / 'gc_roots'
subprocess.run([root / 'dragon', '-c', root / 'tests/tagged_heap/gc_roots.dgn', '--target', 'linux-arm64', '-o', exe],
               check=True, env=env)
out = subprocess.run(['qemu-aarch64', '-L', sysroot, '-E', f'LD_PRELOAD={shim}', exe],
                     capture_output=True, text=True, timeout=60)
shutil.rmtree(tmp, ignore_errors=True)
assert out.stdout.strip() == 'bad=0 x [1, 2, 3]', out.stdout + out.stderr
print('PASS garbage collection keeps objects when malloc pointers carry a top-byte tag (Android arm64)')
