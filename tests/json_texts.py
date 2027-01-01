"""JSON read and written again, against the module of Python."""
import json, math, os, random, subprocess, sys, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = dict(os.environ, DRAGON_HOME=str(root))
rnd = random.Random(11)
NAMES = ['id', 'name', 'a', 'b', 'service_name', 'latency', 'é', '中文', 'a b', 'x' * 7, 'x' * 8, 'x' * 9, 'y' * 87, 'y' * 88, 'y' * 89, 'y' * 120, '', 'q"q', 'back\\', 'tab\t']
LETTERS = ['a', 'b', ' ', '"', '\\', '\n', '\t', '\x01', '\x1f', '/', 'é', '中', '🙂', '\x7f', '0']


def text():
    if rnd.random() < .5:
        return rnd.choice(NAMES)
    return ''.join(rnd.choice(LETTERS if rnd.random() < .5 else 'abcdefgh') for _ in range(rnd.choice([0, 1, 7, 8, 9, 15, 16, 17, 40, 90, 100, 300])))


def number():
    return rnd.choice([0, 1, -1, 99999999, 100000000, -12345678, 2**53, 2**62 - 1, 2**62, -2**62, 2**63 - 1, -2**63, rnd.randint(-10**6, 10**6), rnd.randint(-2**63, 2**63 - 1),
                       .5, 1.25, -.75, .01, .07, 99.99, 1e-7, 1.5e300, 5e-324, 123456.789, .1 + .2, rnd.random(), rnd.randint(0, 99999) / 100, rnd.uniform(-1e9, 1e9)])


def value(depth):
    pick = rnd.random()
    if depth > 5 or pick < .3:
        return text()
    if pick < .6:
        return number()
    if pick < .7:
        return rnd.choice([None, True, False])
    if pick < .82:
        return [value(depth + 1) for _ in range(rnd.choice([0, 1, 2, 3, 4, 5, 9]))]
    return {(text() if rnd.random() < .3 else rnd.choice(NAMES)): value(depth + 1) for _ in range(rnd.choice([0, 1, 3, 8, 9, 12, 16, 17, 40]))}


def records():
    names = rnd.sample(NAMES, rnd.randint(1, 14))
    return [{n: value(5) for n in (names if rnd.random() < .9 else rnd.sample(NAMES, 5))} for _ in range(60)]


def same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return not isinstance(a, bool) and not isinstance(b, bool) and float(a) == float(b) and (a == 0 or math.copysign(1, a) == math.copysign(1, b))
    if type(a) != type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, dict):
        return list(a) == list(b) and all(same(a[k], b[k]) for k in a)
    return a == b


PROGRAM = r'''
import "json"
import "file"
var out=[]
for line in file.read_all(argv[0]).split("\n") {
    if line=="" {continue}
    var r="" try {r=json.encode(json.decode(line))} catch(e) {r="error "+str(e)}
    out.push(r)
}
file.write(argv[1],out.join("\n")+"\n")
var big={} for (var i=0;i<1000;i++) {big["k"+str(i)]=i}
var back=json.decode(json.encode(big))
var fine=len(back)==1000 for (var i=0;i<1000;i++) {if back["k"+str(i)]!=i {fine=False}}
back["k5"]="new" back.remove("k7") back["more"]=1
var small=json.decode("{\"a\":1,\"b\":2,\"c\":3,\"d\":4,\"e\":5,\"f\":6,\"g\":7,\"h\":8,\"i\":9,\"j\":10}")
small["k"]=11 small.remove("c") small["c"]=12
var twice=json.decode("[{\"a\":1,\"b\":2},{\"a\":3,\"b\":4}]") twice[0]["a"]=9 twice[0]["z"]=1
showln(fine,len(back),back["k5"],back["k7"],small["a"]+small["j"]+small["k"]+small["c"],small.keys(),json.encode(twice))
'''
BAD = ['', '{', '[', '"', '"abc', '{"a"', '{"a":', '{"a":1', '{"a":1,', '{"a" 1}', '{a:1}', '[1', '[1,', '[1 2]', '1 2', 'tru', 'nul', '-', '1.', '1e', '.5', '+1', '"\\x"', '"\\u12"', '"\\ud800"', '{"a":1}}', '[1,]', '{"a":1,}', '1e999', '"a\x01"', '{"abcdefgh":1,"abcdefgh']
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / 'p.dgn').write_text(PROGRAM)
    lines = [json.dumps(value(0), ensure_ascii=rnd.random() < .5, indent=None, separators=rnd.choice([(',', ':'), (', ', ' : ')])) for _ in range(1500)]
    lines += [json.dumps(records(), ensure_ascii=False, separators=(',', ':')) for _ in range(40)]
    lines += ['{"a":1,"a":2}', '{"a":1,"b":2,"a":3}', '{"b":1,"a":2}', '[[[[[[[[{"a":[{"a":1}]}]]]]]]]]', ' \t[ 1 , 2 ]\r ', '-0', '1E2', '0.10', '12345678901234567890', '"\\/\\b\\f"', '{"a\\\\":1}', '[{"a\\\\":1},{"a\\"b":2}]']
    good = len(lines)
    lines += [b for b in BAD if b]
    (d / 'in').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    for mode in [[], ['--generic']]:
        subprocess.run([str(root / 'dragon'), '-c', str(d / 'p.dgn'), '-o', str(d / 'p')] + mode, check=True, env=env)
        run = subprocess.run([str(d / 'p'), str(d / 'in'), str(d / 'out')], capture_output=True, text=True, env=env)
        assert run.returncode == 0, run.stderr
        assert run.stdout == 'True 1000 new null 34 [a, b, d, e, f, g, h, i, j, k, c] [{"a":9,"b":2,"z":1},{"a":3,"b":4}]\n', run.stdout
        got = (d / 'out').read_text(encoding='utf-8').split('\n')
        for source, back in zip(lines[:good], got):
            want = json.loads(source)
            assert not back.startswith('error'), (source[:300], back)
            assert same(want, json.loads(back)), (source[:300], back[:300])
        for source, back in zip(lines[good:], got[good:]):
            assert back.startswith('error'), (source, back)
print('PASS', good, 'texts of JSON read and written in both modes,', len(lines) - good, 'refused')
