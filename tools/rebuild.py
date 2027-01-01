"""Build the compiler from the sources in this folder.

    python3 tools/rebuild.py            build, compare, write ./dragon
    python3 tools/rebuild.py --test     the same, then run the tests
    python3 tools/rebuild.py --keep     build and compare only, write ./dragon.next

Dragon is written in Dragon, so it takes a Dragon to build it: ./dragon, or
the one given with --compiler. Without either, the release named in BOOTSTRAP
is downloaded.

The runtime in machine/ belongs to the code generator next to it. An older
compiler must therefore build the new sources with its own runtime. The first
step runs in a temporary folder that holds the compiler sources only, so the
installed compiler uses the runtime it carries inside itself.
"""
import argparse, datetime, io, os, platform, re, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXE = '.exe' if os.name == 'nt' else ''
BOOTSTRAP = '1.0.9'
TESTS = ['parity', 'typed', 'inferred_types', 'same_names', 'null_fields', 'short_texts', 'list_numbers', 'loop_ranges', 'loops_sums', 'loops_scaled',
         'loops_counted', 'wide_loops', 'compact_objects', 'direct_objects', 'scalar_objects', 'gc_dense', 'dead_objects', 'json_texts', 'shared_threads', 'modules', 'game_runtime',
         'wasm', 'packages', 'subcommands']
# One date for all steps, or a build around midnight would not repeat itself.
os.environ.setdefault('DRAGON_BUILD_DATE', datetime.date.today().isoformat())


def download(target):
    """Fetch the compiler of the BOOTSTRAP release for this computer."""
    system = {'Linux': 'Linux', 'Darwin': 'MacOS', 'Windows': 'Windows'}.get(platform.system())
    arch = {'x86_64': 'x86_64', 'amd64': 'x86_64', 'aarch64': 'aarch64', 'arm64': 'aarch64'}.get(platform.machine().lower())
    if not system or not arch:
        sys.exit(f'There is no Dragon for {platform.system()} {platform.machine()}, pass --compiler PATH')
    name = f'Dragon_v{BOOTSTRAP}_{system}_{arch}{"_gnu" * (system == "Linux")}.zip'
    print('Downloading', name, flush=True)
    with urllib.request.urlopen(f'https://github.com/aaveshdev/dragon/releases/download/v{BOOTSTRAP}/{name}', timeout=120) as reply:
        archive = zipfile.ZipFile(io.BytesIO(reply.read()))
    target.write_bytes(archive.read('dragon.exe' if EXE else 'bin/dragon'))


def rebuild(compiler, home, output):
    """Return None when output was written, else the error text."""
    started = time.time()
    run = subprocess.run([str(compiler), '--rebuild', '-o', str(output)], cwd=home,
                         env=dict(os.environ, DRAGON_HOME=str(home)), capture_output=True, text=True, errors='replace')
    if run.returncode or not output.exists():
        return (run.stdout + run.stderr).strip() or f'exit code {run.returncode}'
    output.chmod(0o755)
    print(f'  {output.name}  {output.stat().st_size} bytes, {time.time() - started:.0f} s', flush=True)
    return None


def first_step(installed, work):
    home = work / 'first'
    listed = []
    for name in (ROOT / 'compiler.files').read_text().split():
        # The first compiler reads its runtime from this folder, it needs no copy inside.
        target = 'machine/no_runtime.dgn' if name == 'machine/embedded.dgn' else name
        (home / target).parent.mkdir(parents=True, exist_ok=True)
        if target == name:
            shutil.copyfile(ROOT / name, home / name)
        else:
            (home / target).write_text('func mc_embedded(name) {return null}\n')
        listed.append(target)
    # An older compiler may not fill in the date itself.
    cli = home / 'machine/cli.dgn'
    cli.write_text(re.sub(r'(?m)^var BUILD_DATE="[^"]*"', f'var BUILD_DATE="{os.environ["DRAGON_BUILD_DATE"]}"',
                          cli.read_text(encoding='utf8'), count=1), encoding='utf8')
    (home / 'compiler.files').write_text('\n'.join(listed) + '\n')
    output = work / ('first-build' + EXE)
    error = rebuild(installed, home, output)
    if error:
        sys.exit(f'The first step failed, nothing was changed.\n  {error}')
    return output


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--compiler', type=Path)
    options.add_argument('--test', action='store_true')
    options.add_argument('--keep', action='store_true')
    options = options.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        copy = work / ('installed' + EXE)
        installed = options.compiler or ROOT / ('dragon' + EXE)
        if installed.exists():
            shutil.copyfile(installed, copy)
        elif options.compiler:
            sys.exit(f'{installed} not found')
        else:
            download(copy)
        copy.chmod(0o755)
        print('Building with the compiler that is there')
        current = first_step(copy, work)
        print('Building the compiler with itself')
        before = None
        for step in range(1, 5):
            output = work / f'build-{step}{EXE}'
            error = rebuild(current, ROOT, output)
            if error:
                sys.exit(f'Step {step} failed, nothing was changed.\n  {error}')
            data = output.read_bytes()
            if data == before:
                break
            before, current = data, output
        else:
            sys.exit('The compiler does not reproduce itself, nothing was changed.')
        print('Two builds in a row are identical')
        target = ROOT / ('dragon' + EXE)
        if options.keep:
            target = ROOT / ('dragon.next' + EXE)
        elif target.exists():
            shutil.copyfile(target, ROOT / ('dragon.old' + EXE))
        fresh = target.with_name(target.name + '.tmp')
        shutil.copyfile(output, fresh)
        fresh.chmod(0o755)
        os.replace(fresh, target)
        print('Written to', target)
    if options.test and not options.keep:
        failed = []
        for name in TESTS:
            print(f'\n== {name}', flush=True)
            if subprocess.run([sys.executable, str(ROOT / 'tests' / (name + '.py'))]).returncode:
                failed.append(name)
        print('\nFailed: ' + ', '.join(failed) if failed else '\nAll tests passed')
        return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
