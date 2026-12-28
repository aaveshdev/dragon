"""Package commands without Git on the PATH: what curl brings is checked, installed and refused."""
import json, os, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
git, sh = shutil.which('git'), shutil.which('sh')
# Stands in for curl and serves two local archives.
CURL = '''#!/bin/sh
[ "$1" = --version ] && exit 0
[ -e "$SERVED/offline" ] && exit 6
while [ $# -gt 1 ]; do [ "$1" = -o ] && out=$2; shift; done
case "$1" in */index) from=index.zip;; *) from=package.zip;; esac
exec CP "$SERVED/$from" "$out"
'''
bad = []


def tree_of(work):
    """A package with names, sizes and modes that are easy to hash wrongly, committed with Git."""
    repo, package = work / 'repo', work / 'repo/packages/odd'
    files = {'package.json': b'{"name":"odd","version":"1.0.0"}\n', 'foo/a': b'1', 'foo.bar': b'2', 'foo-x': b'3', 'foo0': b'4',
             'Zed': b'z', 'empty': b'', 'run.sh': b'#!/bin/sh\n', 'crlf.txt': b'a\r\nb\r\n', 'all.dat': bytes(range(256)) * 700,
             'a/b/c/d.txt': b'deep', 'lib/\u00e9 \u0939.txt': b'name'}
    files |= {f'sizes/{n}': b'x' * n for n in (54, 55, 56, 63, 64, 65, 119, 120)}
    for name, data in files.items():
        (package / name).parent.mkdir(parents=True, exist_ok=True)
        (package / name).write_bytes(data)
    (package / 'run.sh').chmod(0o755)

    def run(*args):
        return subprocess.run([git, '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'core.autocrlf=false',
                               '-c', 'commit.gpgsign=false', *args], check=True, capture_output=True, text=True).stdout.strip()
    run('init', '-q'), run('add', '-A'), run('commit', '-qm', 'odd')
    commit = run('rev-parse', 'HEAD')
    run('archive', '--format=zip', f'--prefix=y-{commit}/', '-o', str(work / 'good.zip'), 'HEAD')
    return commit, run('rev-parse', 'HEAD:packages/odd')


def main(work):
    commit, tree = tree_of(work)
    tools, served = work / 'tools', work / 'served'
    tools.mkdir(), served.mkdir()
    (tools / 'curl').write_text(CURL.replace('CP', shutil.which('cp')))
    (tools / 'curl').chmod(0o755)
    (tools / 'sh').symlink_to(sh)
    cached = work / 'cache/packages/odd' / commit / 'packages/odd'

    def index(tree):
        version = {'commit': commit, 'tree': tree, 'dependencies': {}}
        with zipfile.ZipFile(served / 'index.zip', 'w') as z:
            z.writestr('y-index/index/odd.json', json.dumps({'name': 'odd', 'description': 'd', 'versions': {'1.0.0': version}}))

    def dragon(name, expected, *args):
        env = dict(os.environ, PATH=str(tools), SERVED=str(served), DRAGON_CACHE=str(work / 'cache'),
                   DRAGON_REGISTRY='https://github.com/x/y')
        r = subprocess.run([root / 'dragon', *args], cwd=work / 'app', env=env, capture_output=True, text=True, timeout=120)
        text = r.stdout + r.stderr
        if expected not in text or (r.returncode == 0) != (expected == 'ready'):
            bad.append(f'{name}: exit {r.returncode}, {text.strip()[-300:]}')

    def fresh(name, expected, archive=work / 'good.zip'):
        for old in ('cache', 'app'):
            shutil.rmtree(work / old, ignore_errors=True)
        (work / 'app').mkdir()
        (work / 'app/package.json').write_text('{"name":"app","dependencies":{}}')
        shutil.copyfile(archive, served / 'package.zip')
        dragon(name, expected, 'add', 'odd')

    def archive(change=None, extra=None, mode=0o100644):
        out = work / 'bad.zip'
        with zipfile.ZipFile(work / 'good.zip') as good, zipfile.ZipFile(out, 'w') as z:
            for item in good.infolist():
                z.writestr(item, b'evil' if change and item.filename.endswith(change) else good.read(item))
            if extra:
                item = zipfile.ZipInfo(f'y-{commit}/packages/odd/{extra}')
                item.create_system, item.external_attr = 3, mode << 16
                z.writestr(item, b'x')
        return out

    index(tree)
    fresh('install', 'ready')
    dragon('install from the cache', 'ready', 'install', '--frozen')
    (cached / 'foo.bar').write_text('evil')
    dragon('changed file in the cache', 'was modified', 'install')
    fresh('install again', 'ready')
    (cached / 'extra').write_text('x')
    dragon('new file in the cache', 'was modified', 'install')
    fresh('changed download', 'do not match', archive(change='foo.bar'))
    fresh('extra file', 'do not match', archive(extra='new.txt'))
    fresh('path out of the folder', 'unsafe path', archive(extra='../../../../../../escape.txt'))
    fresh('Windows path', 'unsafe path', archive(extra='a\\..\\b'))
    fresh('drive', 'unsafe path', archive(extra='C:x'))
    fresh('.git', 'unsafe path', archive(extra='.git/config'))
    fresh('symbolic link', 'symbolic link', archive(extra='link', mode=0o120777))
    fresh('same name twice', 'two files', archive(extra='ZED'))
    (work / 'page.zip').write_text('<html>')
    fresh('not an archive', 'ZIP', work / 'page.zip')
    index('0' * 40)
    fresh('wrong hash in the index', 'do not match')
    index(tree)
    (served / 'offline').touch()
    fresh('no connection', 'could not download')
    if list(work.glob('escape.txt')):
        bad.append('a file was written outside the package')


if not git or not sh or os.name == 'nt':
    print('packages: skipped, needs git and a POSIX shell')
else:
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder).resolve())
    if bad:
        sys.exit('\n'.join(bad))
    print('packages: ok')
