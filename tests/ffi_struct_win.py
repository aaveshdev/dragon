"""By-value structs on the windows-x64 target, executed (not just emitted).
The test program is compiled by Dragon for windows-x64; the callee library is compiled by zig for
x86_64-windows, so it follows the real Microsoft x64 calling convention. tests/winx64.py runs the PE image
in the Unicorn emulator with a small msvcrt/kernel32 model, and the foreign calls land in that DLL.
Skipped without zig or unicorn. Not Windows itself: it checks the generated code against the ABI."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
src = root / 'tests' / 'ffi_struct'
def main():
    zig = shutil.which('zig')
    if not zig:
        print('SKIP ffi_struct_win requires zig to build the Windows test DLL'); return 0
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print('SKIP ffi_struct_win requires unicorn (pip install unicorn)'); return 0
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    env = dict(os.environ, DRAGON_HOME=str(root))
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        subprocess.run([zig, 'cc', '-target', 'x86_64-windows-gnu', '-shared', '-nostdlib', '-fno-builtin', '-O1',
                        '-Wl,--entry=dll_entry', '-o', str(d / 'structlib.dll'), str(src / 'structlib.c')],
                       check=True, capture_output=True)
        shutil.copy(src / 'structtest.dgn', d / 'structtest.dgn')
        subprocess.run([dragon, '-c', 'structtest.dgn', '--target', 'windows-x64', '-o', 'structtest'],
                       cwd=d, env=env, check=True, capture_output=True, timeout=120)
        r = subprocess.run([sys.executable, '-I', str(root / 'tests' / 'winx64.py'), str(d / 'structtest.exe'),
                            '--dll', str(d / 'structlib.dll')], capture_output=True, text=True, timeout=300)
    want = (src / 'structtest.out').read_text()
    if r.returncode or r.stdout != want:
        print('FAIL ffi_struct_win'); print(r.stdout); print(r.stderr[-800:]); print('expected:'); print(want); return 1
    print('PASS ffi_struct_win 15 by-value struct calls on windows-x64 (Unicorn, MS ABI callee), matching the stored output')
    return 0
if __name__ == '__main__':
    raise SystemExit(main())
