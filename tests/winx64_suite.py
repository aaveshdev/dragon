#!/usr/bin/env python3
"""Compile the parity programs for windows-x64 and run them under tests/winx64.py (Unicorn x86-64).

The emulator models the handful of msvcrt/kernel32 imports the programs use; it is not Windows. Skips cleanly
when Unicorn is missing. Programs that need threads or POSIX regex are unsupported on this target.
"""
import glob, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    import unicorn  # noqa: F401
except ImportError:
    print('SKIP windows-x64 emulation: pip install unicorn')
    sys.exit(0)
UNSUPPORTED = {'regex', 'thread_spawn', 'threads'}
SLOW = {'string_split_replace_parity'}      # 70,000 string operations: minutes under emulation
dragon = os.environ.get('DRAGON_UNDER_TEST') or ROOT + '/dragon'
env = dict(os.environ, DRAGON_HOME=ROOT, WINX64_LIMIT='3000000000')
files = sorted(glob.glob(ROOT + '/tests/reference/*.dgn') + glob.glob(ROOT + '/tests/additional/*.dgn'))
bad = 0
ran = 0
with tempfile.TemporaryDirectory() as tmp:
    for f in files:
        name = os.path.basename(f)[:-4]
        exp = f[:-4] + '.out'
        if name in UNSUPPORTED or name in SLOW or not os.path.exists(exp):
            continue
        exe = os.path.join(tmp, 'winx64_' + name)
        r = subprocess.run([dragon, '--target', 'windows-x64', '-c', f, '-o', exe], capture_output=True, text=True, env=env)
        if r.returncode:
            print('FAIL', name, 'compile', r.stdout.strip()[:100])
            bad += 1
            continue
        r = subprocess.run([sys.executable, '-I', ROOT + '/tests/winx64.py', exe + '.exe'], capture_output=True, text=True, timeout=600)
        ran += 1
        if r.stdout == open(exp).read():
            print('PASS', name)
        else:
            print('FAIL', name, r.stderr.strip().splitlines()[-1][:100] if r.stderr.strip() else '')
            bad += 1
print('windows-x64 emulation: %d programs, %s' % (ran, 'all matched' if not bad else '%d failed' % bad))
sys.exit(1 if bad else 0)
