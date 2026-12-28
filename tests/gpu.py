"""gpu.map and gpu.sum give the same results with --gpu, without it, and when no card is used."""
import os, subprocess, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
PROGRAM = '''import "gpu"
import "math"
func part(x: float) -> float { return x * x + 0.5 }
func wave(i: int, scale: float, data: list[float], keys: list[int]) -> float {
    var sum: float = 0
    for (var k: int = 0; k < 20; k++) {
        if k % 7 == 3 { continue }
        sum = sum + part(data[(i + k) % len(data)]) * scale - floor_int(k / 3)
    }
    var j = keys[i % len(keys)]
    while j > 0 { sum = sum + math.sqrt(j) j = j - 2 }
    return i % 2 == 0 ? sum : -sum
}
func wrap(i: int, s: int) -> int { return (i * 6364136223846793005 + s) ^ (i << 7) >> 3 }
func half(i: int) -> float { return i / 2 }
func item(i: int, d: list[float]) -> float { return d[i] }
var data: list[float] = []
for (var i = 0; i < 1000; i++) { data.push(i * 0.37 - 20.0) }
var keys = [3, 8, 1, 0, 12]
var r = gpu.map(wave, 5000, 1.25, data, keys)
showln(len(r), r[0], r[1], r[4999], gpu.sum(wave, 777, 0.5, data, keys))
showln(gpu.map(wrap, 5, 99), gpu.sum(wrap, 1000, 3), gpu.map(half, 5), gpu.sum(half, 10), len(gpu.map(half, 0)))
try { gpu.map(item, 1001, data) } catch (e) { showln("caught", e) }
'''
WANT = '''5000 5859.928050807568 -5609.057255429902 -158417.91363470518 312831.29630970594
'''
BAD = {
    'func f(i: int) -> float { return f(i - 1) }': 'calls itself',
    'func f(i: int) -> float { showln(i) return 1.0 }': 'showln is not available',
    'func f(i: int) { return 1.0 }': 'has to be declared',
    'var g = 2\nfunc f(i: int) -> float { return g * 1.5 }': 'g is not known',
}
env = dict(os.environ, DRAGON_HOME=str(root))
with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    (tmp / 'p.dgn').write_text(PROGRAM)
    texts = []
    for name, flags in {'plain': [], 'card': ['--gpu']}.items():
        subprocess.run([root / 'dragon', '-c', tmp / 'p.dgn', '-o', tmp / name, *flags], check=True, env=env)
    log = ''
    for name, setting in [('plain', {}), ('card', {'DRAGON_GPU': 'off'}), ('card', {'DRAGON_GPU_LOG': '1'})]:
        r = subprocess.run([tmp / name], capture_output=True, text=True, timeout=300, env=dict(env, **setting))
        assert r.returncode == 0, (name, setting, r.stdout, r.stderr)
        texts.append(r.stdout)
        log = r.stderr
    assert texts[0].startswith(WANT) and texts[0].endswith('caught list item must be a float, not null\n'), texts[0]
    assert texts[1] == texts[0], texts[1]
    # The square root, sine and so on of a card may differ in the last digit.
    for a, b in zip(texts[0].replace(',', '').replace('[', '').replace(']', '').split(), texts[2].replace(',', '').replace('[', '').replace(']', '').split()):
        assert a == b or abs(float(a) - float(b)) <= 1e-9 * abs(float(a)), (a, b)
    for code, message in BAD.items():
        (tmp / 'bad.dgn').write_text('import "gpu"\n' + code + '\nshowln(gpu.map(f, 3))\n')
        r = subprocess.run([root / 'dragon', '-c', tmp / 'bad.dgn', '-o', tmp / 'bad', '--gpu'], capture_output=True, text=True, env=env)
        assert r.returncode and message in r.stdout + r.stderr, (code, r.stdout, r.stderr)
    on_card = 'items done by the card' in log
    print('PASS gpu.map and gpu.sum,', 'on the graphics card' if on_card else 'no usable graphics card here, so on the processor')
