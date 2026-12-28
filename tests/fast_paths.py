"""Regression: constant-key maps, growth/removal, member dispatch, and opt-in frame JSON."""
import json, os, subprocess, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=r'''
class Parent {
    func init() { this.alpha = 41 }
    func value() { return this.alpha + 1 }
}
class Child extends Parent {
    func init() { super.init() }
}
var m = {alpha: 1, beta: 2, alpha: 3, "é": 4, "🙂": 5, length: 9}
showln(m.alpha, m.beta, m["é"], m["🙂"], m.length)
var method = Child().value
showln(method(), Child().value())
for i in range(0,80) { m[str(i)] = [i, i+1] }
m.remove("beta")
gc()
showln(m.alpha, m.beta, m["79"][1], m["é"], m["🙂"])
var ls = [1,2,3,4]
for i in range(0,100) { ls.push([i]) }
gc()
showln(ls[0], ls[103][0])
var x = {z: [0.000000123456789, 1.1111111111111112, -1.25, 9007199254740993, "a\n\"🙂", True, null], a: {qq: 2, pp: 3}}
showln(json_compact(x))
showln(json_frame(x))
'''
with tempfile.TemporaryDirectory() as d:
    p=Path(d); src=p/'probe.dgn'; src.write_text(source)
    results=[]
    for args in ([],['--generic']):
        out=p/'probe'
        subprocess.run([ROOT/'dragon','-c',src,'-o',out,*args],env=dict(os.environ,PATH=os.environ.get('DRAGON_TEST_PATH',''),DRAGON_HOME=str(ROOT)),check=True)
        lines=subprocess.check_output([out],text=True).splitlines()
        assert lines[:4]==['3 2 4 5 9','42 42','3 null 80 4 5','1 99'],lines
        full,frame=json.loads(lines[4]),json.loads(lines[5])
        # screen frames keep at most four decimals; everything else is identical
        full['z']=[round(v,4) if isinstance(v,float) else v for v in full['z']]
        assert full==frame,lines
        assert lines[4].startswith('{"a":') and lines[5].startswith('{"z":'),lines
        results.append(lines)
    assert results[0]==results[1]
print('PASS prehashed map keys, duplicate Unicode keys, map/list growth and GC, bound methods, canonical/fast JSON')
