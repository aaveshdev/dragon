"""Time and memory of compiled programs, for finding out what a change did.

    python3 tests/speed.py           measure, compare with the saved numbers
    python3 tests/speed.py --save    measure and save the numbers

With rustc installed the same programs in Rust are measured next to them.
Close other programs first. Linux and macOS only.
"""
import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
saved = root / 'tests/speed/saved.json'
NAMES = 'fib mix divide divide_by spring sieve sieve_float balls words objects texts add_lists total shell knap matmul gcds vecs'.split()
UNIT = 1 if sys.platform == 'darwin' else 1024


def once(program, name):
    """Seconds of processor time, peak memory in MB and the output of one run."""
    with tempfile.TemporaryFile() as out:
        process = subprocess.Popen([program], stdout=out, env=dict(os.environ, BENCH=name))
        # The peak from wait4 includes this script, from before the program
        # replaced it, so on Linux the program itself is asked while it runs.
        peak, status_file = 0, Path(f'/proc/{process.pid}/status')
        while True:
            done, status, usage = os.wait4(process.pid, os.WNOHANG if status_file.exists() else 0)
            if done:
                break
            found = re.search(r'VmHWM:\s+(\d+)', status_file.read_text())
            peak = max(peak, int(found[1]) * 1024) if found else peak
            time.sleep(.002)
        process.returncode = status
        if status:
            raise SystemExit(f'{program} {name} failed with status {status}')
        out.seek(0)
        return usage.ru_utime + usage.ru_stime, (peak or usage.ru_maxrss * UNIT) / 1048576, out.read().decode().strip()


def best(program, name):
    runs = [once(program, name) for _ in range(3)]
    return min(r[0] for r in runs), max(r[1] for r in runs), runs[0][2]


def main():
    before = json.loads(saved.read_text()) if saved.exists() else {}
    now, slower = {}, []
    with tempfile.TemporaryDirectory() as folder:
        ours, other = Path(folder) / 'speed', Path(folder) / 'other'
        subprocess.run([root / 'dragon', '-c', root / 'tests/speed/speed.dgn', '-o', ours],
                       env=dict(os.environ, DRAGON_HOME=str(root)), check=True)
        rust = shutil.which('rustc')
        if rust:
            subprocess.run([rust, '-O', '-o', other, root / 'tests/speed/speed.rs'], check=True)
        print(f"{'':12}{'seconds':>9}{'saved':>9}{'Rust':>9}{'times':>7}{'MB':>9}{'saved':>9}{'Rust':>9}")
        for name in NAMES:
            seconds, memory, text = best(ours, name)
            now[name] = [round(seconds, 3), round(memory, 1)]
            line = f'{name:12}{seconds:9.3f}'
            old = before.get(name)
            theirs = best(other, name) if rust else None
            if theirs:
                a, b = text, theirs[2]
                if a != b and abs(float(a) - float(b)) > 1e-9:
                    raise SystemExit(f'{name}: {a} here, {b} in Rust')
            line += f'{old[0]:9.3f}' if old else f"{'-':>9}"
            line += f'{theirs[0]:9.3f}{seconds / max(theirs[0], .001):6.1f}x' if theirs else f"{'-':>9}{'-':>7}"
            line += f'{memory:9.1f}' + (f'{old[1]:9.1f}' if old else f"{'-':>9}")
            line += f'{theirs[1]:9.1f}' if theirs else f"{'-':>9}"
            print(line, flush=True)
            if old and (seconds > old[0] * 1.15 + .02 or memory > old[1] * 1.15 + 1):
                slower.append(name)
    if '--save' in sys.argv or not before:
        saved.write_text(json.dumps(now, indent=1) + '\n')
        print('Saved in', saved.relative_to(root))
    elif slower:
        raise SystemExit('More time or memory than the saved run: ' + ', '.join(slower))


main()
