"""Reference programs, a library and a WASI build as WebAssembly, run by Node."""
import json, shutil, subprocess, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
node = shutil.which('node') or shutil.which('nodejs')
SKIP = {'thread_spawn', 'integer_out_of_range'}   # threads need an operating system
LIBRARY = '''func add(a: int, b: int) -> int { return a + b }
func half(x: float) -> float { return x / 2.0 }
func greet(name: str) -> str { return "Hello, " + name + "!" }
func even(n: int) -> bool { return n % 2 == 0 }
func check(n: int) -> int { if n < 0 { raise "negative" } return n }
var count = 0
func next() -> int { count = count + 1 return count }
'''
PAGE = '''import { load } from "./lib.js";
const l = await load(), out = [l.add(2, 3), l.half(5), l.greet("wörld"), l.even(4), l.even(3), l.next(), l.next()];
try { l.check(-1); } catch (e) { out.push(e.message); }
out.push(l.check(7));
console.log(JSON.stringify(out));
'''


def build(*args):
    r = subprocess.run([root / 'dragon', *map(str, args)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, (args, r.stdout + r.stderr)


def main():
    cases = sorted(p for d in ('reference', 'additional') for p in (root / 'tests' / d).glob('*.out') if p.stem not in SKIP)
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        (tmp / 'package.json').write_text('{"type":"module"}')
        good = 0
        for p in cases:
            build('-c', p.with_suffix('.dgn'), '--target', 'wasm32', '-o', tmp / p.stem)
            assert (tmp / f'{p.stem}.wasm').read_bytes()[:4] == b'\0asm'
            if not node:
                continue
            r = subprocess.run([node, tmp / f'{p.stem}.js'], capture_output=True, timeout=120)
            if r.returncode or r.stdout != p.read_bytes().replace(b'\r\n', b'\n'):
                raise SystemExit(f'{p.stem}: {r.returncode} {r.stdout[-300:]} {r.stderr[-600:]}')
            good += 1
        build('-c', cases[0].with_suffix('.dgn'), '--target', 'wasm32-wasi', '-o', tmp / 'plain')
        assert not (tmp / 'plain.js').exists()
        (tmp / 'lib.dgn').write_text(LIBRARY, encoding='utf8')
        build('-c', tmp / 'lib.dgn', '--lib', '--target', 'wasm32', '-o', tmp / 'lib')
        if not node:
            print('PASS', len(cases), 'WebAssembly builds; Node is missing, so nothing was run')
            return
        (tmp / 'page.js').write_text(PAGE, encoding='utf8')
        r = subprocess.run([node, tmp / 'page.js'], capture_output=True, text=True, encoding='utf8', timeout=60)
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout) == [5, 2.5, 'Hello, wörld!', True, False, 1, 2, 'negative', 7], r.stdout
        print('PASS', good, 'WebAssembly programs and a library in Node')


main()
