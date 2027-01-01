"""Unpack a release archive on the system it is made for, install it and use it.

    python3 tools/ci/check_release.py Dragon_v1.9.1_Linux_x86_64_gnu.zip

Takes the .zip and the .tar.gz archives.
"""
import os, re, subprocess, sys, tempfile, zipfile
from pathlib import Path

archive = Path(sys.argv[1]).resolve()
version = re.match(r'Dragon_v([\d.]+)_', archive.name)[1]
windows = os.name == 'nt'
PROGRAM = '''class Ball { x: float func move(d: float) { this.x = this.x + d } }
var b = Ball() b.x = 1.5 b.move(2)
var total = 0
for i in [1, 2, 3, 4] { total = total + i }
try { raise "caught" } catch (e) { showln(e) }
showln(b.x, total)
'''


def run(*args, cwd, env, expect=''):
    r = subprocess.run([str(a) for a in args], cwd=cwd, env=env, capture_output=True, text=True, encoding='utf8', errors='replace', timeout=300)
    print('$', ' '.join(Path(str(a)).name for a in args), '\n' + (r.stdout + r.stderr)[:600].strip(), flush=True)
    if r.returncode or expect not in r.stdout:
        sys.exit(f'FAILED: exit code {r.returncode}, expected {expect!r}')


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    work = Path(folder).resolve()
    home, unpacked = work / 'home', work / 'unpacked'
    home.mkdir(), unpacked.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith('DRAGON_')}
    env.update(HOME=str(home), USERPROFILE=str(home))
    if windows:
        with zipfile.ZipFile(archive) as z:
            z.extractall(unpacked)
        compilers = [unpacked / 'dragon.exe']
    else:
        # unzip and tar keep the permissions, as they do for a user
        if archive.suffix == '.zip':
            subprocess.run(['unzip', '-q', str(archive), '-d', str(unpacked)], check=True)
        else:
            subprocess.run(['tar', 'xzf', str(archive), '-C', str(unpacked), '--strip-components=1'], check=True)
        run('bash', unpacked / 'install.sh', cwd=work, env=env, expect='Success!')
        compilers = [unpacked / 'bin/dragon', home / '.dragon/dragon']
    for number, dragon in enumerate(compilers):
        place = work / f'use{number}'
        place.mkdir()
        (place / 'hello.dgn').write_text(PROGRAM)
        run(dragon, '--version', cwd=place, env=env, expect=version)
        run(dragon, 'hello.dgn', cwd=place, env=env, expect='caught\n3.5 10')
        hello = place / ('hello.exe' if windows else 'hello')
        run(dragon, '-c', 'hello.dgn', '-o', hello, cwd=place, env=env)
        run(hello, cwd=place, env=env, expect='caught\n3.5 10')
        run(dragon, 'create', 'myapp', cwd=place, env=env)
        run(dragon, 'ui-dump', 'myapp', cwd=place, env=env, expect='{')
        run(dragon, 'search', cwd=place, env=env, expect='dragon_game')
print('OK', archive.name)
