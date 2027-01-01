"""Build, test and pack a release. Run it on Linux or in WSL.

    python3 tools/release.py               everything
    python3 tools/release.py --build-only  the compilers for all systems, in release/bin
    python3 tools/release.py --skip-build  only pack what is in release/bin
    python3 tools/release.py --all         fail when a system is missing instead of leaving it out

Writes release/Dragon_vVERSION_SYSTEM.zip for every system, the same as .tar.gz
for Linux and macOS, install.sh and SHA256SUMS.txt. A Windows archive has
everything next to dragon.exe. The others have bin/dragon, install.sh and a
templates folder that install.sh copies.

The macOS compilers are written as .a files that a Mac has to link. The
release workflow does that. Here they are left out until the linked programs
are in release/bin.
"""
import datetime, hashlib, io, os, re, shutil, subprocess, sys, tarfile, time, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('DRAGON_BUILD_DATE', datetime.date.today().isoformat())
VERSION = re.search(r'DRAGON_VERSION="([^"]+)"', (ROOT / 'machine/cli.dgn').read_text(encoding='utf8'))[1]
OUT = ROOT / 'release'
BIN = OUT / 'bin'
DOCS = ['README.md', 'LICENSE', 'THIRD-PARTY-NOTICES.txt', 'assets/logo.svg', 'assets/mascot.svg']
TARGETS = {
    'linux-x64': 'Linux_x86_64_gnu', 'linux-arm64': 'Linux_aarch64_gnu',
    'windows-x64': 'Windows_x86_64', 'windows-arm64': 'Windows_aarch64',
    'macos-x64': 'MacOS_x86_64', 'macos-arm64': 'MacOS_aarch64',
}


def built(target):
    return BIN / f'dragon-{target}{".exe" if target.startswith("windows") else ""}'


def build():
    if subprocess.run([sys.executable, str(ROOT / 'tools/rebuild.py')] + ['--test'] * ('--no-tests' not in sys.argv)).returncode:
        sys.exit('The build or a test failed, so nothing was packed.')
    BIN.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / 'dragon', built('linux-x64'))
    for target in list(TARGETS)[1:]:
        print('Building the compiler for', target, flush=True)
        subprocess.run([str(ROOT / 'dragon'), '--rebuild', '--target', target, '-o', str(built(target))], check=True, cwd=ROOT,
                       env=dict(os.environ, DRAGON_HOME=str(ROOT)))


def support():
    """What the compiler reads from disk, and the examples."""
    yield ROOT / 'tools/renames.txt'
    for folder in ('app', 'examples'):
        for path in sorted((ROOT / folder).rglob('*')):
            if path.is_file() and not {'__pycache__', 'build'} & set(path.relative_to(ROOT).parts):
                yield path


def files(target):
    """Name, content and whether it can be run, for everything in an archive."""
    windows = target.startswith('windows')
    yield 'dragon.exe' if windows else 'bin/dragon', built(target).read_bytes(), True
    for path in support():
        yield ('' if windows else 'templates/') + path.relative_to(ROOT).as_posix(), path.read_bytes(), path.name == 'gradlew'
    for name in DOCS:
        yield name, (ROOT / name).read_bytes(), False
    if not windows:
        yield 'install.sh', installer(), True


def pack(target):
    """Write the archives for one system and return their paths."""
    base, content = f'Dragon_v{VERSION}_{TARGETS[target]}', list(files(target))
    archives = [OUT / f'{base}.zip']
    with zipfile.ZipFile(archives[0], 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data, runs in content:
            entry = zipfile.ZipInfo(name, datetime.datetime.now().timetuple()[:6])
            entry.create_system, entry.compress_type = 3, zipfile.ZIP_DEFLATED
            entry.external_attr = (0o100755 if runs else 0o100644) << 16
            z.writestr(entry, data)
    if not target.startswith('windows'):
        archives.append(OUT / f'{base}.tar.gz')
        with tarfile.open(archives[1], 'w:gz') as tar:
            for name, data, runs in content:
                entry = tarfile.TarInfo(f'{base}/{name}')
                entry.size, entry.mode, entry.mtime = len(data), 0o755 if runs else 0o644, int(time.time())
                tar.addfile(entry, io.BytesIO(data))
    return archives


def installer():
    text = (ROOT / 'install.sh').read_text(encoding='utf8')
    return re.sub(r'(?m)^VERSION=.*$', f'VERSION="{VERSION}"', text, count=1).encode()


def main():
    if '--version' in sys.argv:
        return print(VERSION)
    if '--skip-build' not in sys.argv:
        build()
    if '--build-only' in sys.argv:
        return
    missing = [t for t in TARGETS if not built(t).exists()]
    if missing and '--all' in sys.argv:
        sys.exit('Not in release/bin: ' + ', '.join(missing))
    sums = []
    for target in TARGETS:
        if target in missing:
            print(f'{target}: left out, {built(target).name} is not in release/bin')
            continue
        for archive in pack(target):
            sums.append(f'{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}')
            print(f'{archive.name}  {archive.stat().st_size / 1048576:.1f} MB')
    (OUT / 'install.sh').write_bytes(installer())
    sums.append(f'{hashlib.sha256(installer()).hexdigest()}  install.sh')
    (OUT / 'SHA256SUMS.txt').write_bytes(('\n'.join(sums) + '\n').encode())


if __name__ == '__main__':
    main()
