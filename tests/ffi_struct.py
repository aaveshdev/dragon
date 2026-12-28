"""Structs passed by value to foreign functions (struct.def + ffi.def with the struct name as a parameter type).
A C library taking structs in every shape the ABIs treat differently is built with the host C compiler; the
output must equal the libffi result stored in ffi_struct/structtest.out.
Covers the host ABI only (System V on Linux x64, AAPCS64 on Linux arm64). Windows is not exercised here."""
import os, platform, shutil, subprocess, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
src = root / 'tests' / 'ffi_struct'
def main():
    if not sys.platform.startswith('linux'):
        print('SKIP ffi_struct requires Linux'); return 0
    cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
    if not cc:
        print('SKIP ffi_struct requires a C compiler to build the test library'); return 0
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        subprocess.run([cc, '-shared', '-fPIC', '-O1', '-o', str(d / 'libstructlib.so'), str(src / 'structlib.c')], check=True)
        shutil.copy(src / 'structtest.dgn', d / 'structtest.dgn')
        env = dict(os.environ, DRAGON_HOME=str(root))
        r = subprocess.run([dragon, 'structtest.dgn'], cwd=d, env=env, capture_output=True, text=True, timeout=120)
    want = (src / 'structtest.out').read_text()
    if r.returncode or r.stdout != want:
        print('FAIL ffi_struct'); print(r.stdout); print(r.stderr); print('expected:'); print(want); return 1
    # a library that fails to load (an optional audio DLL) is null; defs and calls on it are ignored
    r = subprocess.run([dragon, str(src / 'nulllib.dgn')], env=env, capture_output=True, text=True, timeout=60)
    if r.returncode or r.stdout != (src / 'nulllib.out').read_text():
        print('FAIL ffi null library'); print(r.stdout); print(r.stderr); return 1
    print('PASS ffi_struct 15 by-value struct calls (host ABI), matching the stored output')
    return 0
if __name__ == '__main__':
    raise SystemExit(main())
