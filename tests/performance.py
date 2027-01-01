"""Property assignments, and signed JSON integers."""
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
