"""Objects whose fields may stay in registers: shared, changed, put away or not, compared with the generic mode."""
import os, random, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
rnd=random.Random(41)
head='''
class P {
    x: float
    n: int
    more: str
    func init(x: float, n: int) { this.x = x this.n = n if n > 5 { this.more = n } }
    func plus(o: P) -> P { return P(this.x + o.x, this.n + o.n) }
    func up(k: int) { this.n = this.n + k this.x = this.x * 0.5 }
    func same() -> P { return this }
    func pick(o: P) -> P { if this.n > o.n { return this } return o }
    func mark(v) { this.more = v return v }
    func sum() -> float { return this.x + this.n }
    func loop(k: int) -> int { var t: int = 0 while k > 0 { t = t + this.n k = k - 1 } return t }
}
class Q extends P {
    z: int
    func init(x: float, n: int, z: int) { super.init(x, n) this.z = z }
    func sum() -> float { return this.x - this.z }
}
var kept = []
var last = null
func keep(o) { kept.push(o) return len(kept) }
func look(o) { return o.n }
func shown(o) { if o == null { return "null" } return str(o.x) + "/" + str(o.n) + "/" + str(o.more) }
'''
names="abcd"
def num(): return rnd.choice(["i","2","s","%s.n"%rnd.choice(names),"7"])
def make(): return "P(%s, %s)"%(rnd.choice(["1.5","t","%s.x"%rnd.choice(names),"0.25"]),num())
def value():
    r=rnd.random(); o=rnd.choice(names); q=rnd.choice(names)
    if r<.35: return make()
    if r<.5: return "%s.plus(%s)"%(o,q)
    if r<.62: return o
    if r<.7: return "%s.same()"%o
    if r<.8: return "%s.pick(%s)"%(o,q)
    if r<.88: return "%s.plus(%s).plus(%s)"%(o,make(),q)
    return "(i > 2 ? %s : %s)"%(o,make())
def line(depth=0):
    r=rnd.random(); o=rnd.choice(names); q=rnd.choice(names)
    if r<.3: return "%s = %s"%(o,value())
    if r<.42: return "%s.up(%s)"%(o,num())
    if r<.5: return "%s.x = %s"%(o,rnd.choice(["t","%s.x"%q,"0.75"]))
    if r<.56: return "%s.n = %s"%(o,num())
    if r<.62: return "t = t * 0.5 + %s.sum()"%o
    if r<.68: return "s = (s + %s.n * 3) & 65535"%o
    if r<.72: return "s = s + %s.loop(3)"%o
    if r<.75: return "s = s + keep(%s)"%o if rnd.random()<.4 else "s = s + 1"
    if r<.78: return "last = %s"%o if rnd.random()<.4 else "t = t + 1.0"
    if r<.81: return "s = s + look(%s)"%o if rnd.random()<.4 else "s = s ^ 5"
    if r<.84: return "if %s == %s { s = s + 11 }"%(o,q) if rnd.random()<.5 else "s = s + 2"
    if r<.87: return "%s.mark(%s)"%(o,rnd.choice(["s",'"m"',"null",q])) if rnd.random()<.6 else "s = s + 3"
    if depth>1: return "s = s + 1"
    body=" ".join(line(depth+1) for _ in range(rnd.randrange(1,4)))
    if r<.94: return "if %s > %s { %s }"%(num(),num(),body)
    return "for (var j%d: int = 0; j%d < 3; j%d++) { %s }"%(depth,depth,depth,body)
out=[]
for f in range(220):
    kinds=rnd.random()<.5
    start=" ".join("var %s%s = %s"%(o,": P" if kinds else "",("Q(1.0, 2, 3)" if rnd.random()<.12 else "P(%d.5, %d)"%(k,k+1))) for k,o in enumerate(names))
    before=" ".join(line() for _ in range(rnd.randrange(0,3))).replace("(i >","(s >").replace("i","i")
    before="" if " i" in before or "(i" in before else before
    body=" ".join(line() for _ in range(rnd.randrange(1,7)))
    used=[o for o in names if rnd.random()<.5]
    end=" + \" \" + ".join(["str(s)","str(t)"]+[("shown(%s)"%o if rnd.random()<.25 else "str(%s.x) + str(%s.n)"%(o,o)) for o in used])
    out.append(f"func f{f}(n: int) {{ var s: int = 0 var t: float = 1.0 {start} {before} for (var i: int = 0; i < n; i++) {{ {body} }} return {end} }}")
main=[f'''for n in [0, 1, 6] {{ kept = [] last = null var r = null try {{ r = f{f}(n) }} catch(e) {{ r = "error " + str(e) }} showln({f}, n, r, shown(last), kept.map(shown)) }}''' for f in range(220)]
# The first round makes q the same object as p, and from then on p changes q.
out.append("func f220(n: int) { var p: P = P(1.5, 1) var q: P = P(2.5, 2) var s: int = 0 for (var i: int = 0; i < n; i++) { p.n = i * 3 s = s * 7 + q.n q = p } return s }")
main.append("for n in [0, 1, 6] { showln(220, n, f220(n)) }")
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"probe.dgn"; src.write_text(head+"\n".join(out+main)+"\n"); got=[]
    for mode in ([],["--generic"]):
        exe=Path(tmp)/"probe"
        done=subprocess.run([root/"dragon","-c",src,"-o",exe,*mode],env=env,timeout=240,text=True,capture_output=True)
        assert done.returncode==0,(done.stdout+done.stderr)[-1500:]
        run=subprocess.run([exe],env=env,text=True,capture_output=True,timeout=120)
        assert run.returncode==0,(mode,run.returncode,run.stdout[-300:],run.stderr[-300:])
        got.append(run.stdout.splitlines())
    assert len(got[0])==len(got[1])==3*len(main)
    different=[(a,b,out[int(a.split()[0])]) for a,b in zip(*got) if a!=b]
    assert not different,(len(different),different[:2])
print("PASS",len(got[0]),"runs,",sum(" error " in x for x in got[0]),"with an error, the same in both modes")
