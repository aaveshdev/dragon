"""R28 property assignments, signed JSON integers and exact navigation."""
from pathlib import Path
import json, os, random, re, ast, shutil, subprocess, tempfile
ROOT=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(ROOT),PATH=os.environ.get('DRAGON_TEST_PATH',''))
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    src=p/'probe.dgn'
    src.write_text('''
class Parent {
    func init() { this.n = 10 }
}
class Child extends Parent {
    func init() { super.init() }
}
var c = Child()
c.n++
c.n += 1
c.n = c.n + 8
var m = {}
m.a = 5
m.a++
m["é"] = 3
for i in range(0,100) { m[str(i)] = i }
m.a++
m.remove("a")
m.a = 99
gc()
showln(c.n, m.a, m["é"], m["99"])
var vals = [0, 1, -1, 9, -9, 10, -10, 1000000000, -1000000000, 4611686018427387903, -4611686018427387904, 9223372036854775807, -9223372036854775807 - 1]
showln(json_compact(vals))
showln(json_frame(vals))
''')
    expected=[0,1,-1,9,-9,10,-10,10**9,-10**9,2**62-1,-2**62,2**63-1,-2**63]
    for mode in ([],['--generic']):
        out=p/'probe'
        subprocess.run([ROOT/'dragon','-c',src,'-o',out,*mode],env=env,check=True)
        lines=subprocess.check_output([out],text=True).splitlines()
        assert lines[0]=='20 99 3 99',lines
        assert json.loads(lines[1])==expected==json.loads(lines[2]),lines
    print('PASS optimized/generic known assignments, mutation, growth, GC, signed 64-bit JSON parity')
    game=p/'game'
    shutil.copytree(ROOT/'ironstrike/lib',game/'lib')
    shutil.copy(ROOT/'ironstrike/package.json',game/'package.json')
    src=game/'lib/nav_probe.dgn'
    src.write_text('''import "arena" as *
func brute(g, x, z) {
    best = 0
    bd = 1000000.0
    k = 0
    while (k < g.nn) {
        dx = g.nx[k] - x
        dz = g.nz[k] - z
        d = dx * dx + dz * dz
        if (d < bd) { bd = d; best = k }
        k += 1
    }
    return best
}
func main() {
    g = Arena()
    n = 0
    for m in range(0,9) {
        g.loadMap(m)
        for i in range(0,100) {
            x = ((i * 7919) % 701) * 0.25 - 5
            z = ((i * 6271) % 701) * 0.25 - 5
            if (g.nearNode(x,z) != brute(g,x,z)) { showln("bad",m,x,z); exit(2) }
            n += 1
        }
        for i in range(0,g.nn) {
            if (i % 7 == 0) {
                x = g.nx[i]
                z = g.nz[i]
                if (g.nearNode(x,z) != brute(g,x,z)) { showln("bad node",m,i); exit(2) }
                n += 1
            }
        }
    }
    g.nodesSorted = False
    g.nx = [5,1,2]
    g.nz = [1,1,2]
    g.nn = 3
    if (g.nearNode(1.5,1.5) != brute(g,1.5,1.5)) { exit(3) }
    showln("PASS exact nearest-node",n)
}
main()
''')
    out=p/'nav'
    subprocess.run([ROOT/'dragon','-c',src,'-o',out],env=env,check=True)
    result=subprocess.check_output([out],text=True).strip()
    assert result.startswith("PASS exact nearest-node "),result
    print(result)
