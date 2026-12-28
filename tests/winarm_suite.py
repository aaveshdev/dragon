#!/usr/bin/env python3
"""Compile the parity programs for windows-arm64 and run them under tests/winarm.py.

Skips cleanly when Unicorn is missing.
"""
import glob, os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    import unicorn  # noqa: F401
except ImportError:
    print('SKIP windows-arm64 emulation: pip install unicorn')
    sys.exit(0)
UNSUPPORTED = set()
SLOW = {'string_split_replace_parity'}      # 70,000 string operations: minutes under emulation
files = sorted(glob.glob(ROOT + '/tests/reference/*.dgn') + glob.glob(ROOT + '/tests/additional/*.dgn'))
bad = 0
ran = 0
tmp = os.environ.get('TMPDIR', '/tmp')
for f in files:
    name = os.path.basename(f)[:-4]
    exp = f[:-4] + '.out'
    if name in UNSUPPORTED or name in SLOW or not os.path.exists(exp):
        continue
    exe = os.path.join(tmp, 'winarm_' + name)
    r = subprocess.run([ROOT + '/dragon', '--target', 'windows-arm64', '-c', f, '-o', exe], capture_output=True, text=True)
    if r.returncode:
        print('FAIL', name, 'compile', r.stdout.strip()[:100])
        bad += 1
        continue
    r = subprocess.run([sys.executable, ROOT + '/tests/winarm.py', exe + '.exe'], capture_output=True, text=True, timeout=600)
    ran += 1
    if r.stdout == open(exp).read():
        print('PASS', name)
    else:
        print('FAIL', name)
        bad += 1
print('windows-arm64 emulation: %d programs, %s' % (ran, 'all matched' if not bad else '%d failed' % bad))
sys.exit(1 if bad else 0)
