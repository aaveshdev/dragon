"""Whole numbers taken from lists into declared variables, also from lists that hold other things."""
import os, random, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
rnd=random.Random(23)
def leaf():
    r=rnd.random()
    if r<.55: return rnd.choice(["a[i]","a[j]","b[i]","a[i-1]","b[i+j]","m[i][j]"])
    return rnd.choice(["i","j","n","3","1000","t"])
def expr(depth=0):
    if depth>2 or rnd.random()<.3: return leaf()
    return "(%s%s%s)"%(expr(depth+1),rnd.choice("+-*+-&|^%"),expr(depth+1))
def test(): return "%s%s%s"%(leaf(),rnd.choice(["<","<=",">",">=","==","!="]),leaf())
out=[]; calls=[]
kinds=["int"]*3+["none"]
for f in range(160):
    typed=": list[int]" if rnd.random()<.6 else ""
    body=[]
    for _ in range(rnd.randrange(1,4)):
        r=rnd.random()
        if r<.35: body.append("var x%d: int = %s t = t ^ x%d"%(len(body),expr(),len(body)))
        elif r<.55: body.append("t = %s"%expr())
        elif r<.75: body.append("if %s { t = t + %s }"%(test(),leaf()))
        elif r<.9: body.append("a[%s] = %s"%(rnd.choice("ij"),expr()))
        else: body.append("if %s and not (%s) { t = 1 - t }"%(test(),test()))
    out.append(f"func f{f}(a{typed}, b{typed}, m, n: int, j: int) {{ var t: int = 0 for (var i: int = 1; i < n; i++) {{ {' '.join(body)} }} return t }}")
out.append('''
func items(kind, seed) {
    var l=[] for (var i=0;i<12;i++) {l.push((i*seed*37%23)-7)}
    if kind==1 {l[5]=null}
    if kind==2 {l[7]=True l[3]=False}
    if kind==3 {l[6]=2.5}
    if kind==4 {l[4]="text"}
    if kind==5 {l[2]=4611686018427387903 l[8]=-4611686018427387904}
    if kind==6 {l[9]=9223372036854775807}
    if kind==7 {l[1]=3.0}
    return l
}
func one(name,f,ka,kb,n,j) {
    var a=items(ka,3) var b=items(kb,5) var m=[] for (var i=0;i<12;i++) {m.push(items(0,i+1))}
    var got=null
    try {got=f(a,b,m,n,j)} catch(e) {got="error "+str(e)}
    showln(name,ka,kb,n,j,got,a)
}''')
main=[f"one({f},f{f},{ka},{kb},{rnd.choice([9,10,11,12,14])},{rnd.choice([0,1,2,5])})" for f in range(160) for ka,kb in [(0,0),(rnd.randrange(1,8),0),(0,rnd.randrange(1,8)),(rnd.choice([2,3,5,6,7]),rnd.randrange(2,8)),(5,6)]]
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"probe.dgn"; src.write_text("\n".join(out+main)+"\n"); got=[]
    for mode in ([],["--generic"]):
        exe=Path(tmp)/"probe"
        done=subprocess.run([root/"dragon","-c",src,"-o",exe,*mode],env=env,timeout=240,text=True,capture_output=True)
        assert done.returncode==0,(done.stdout+done.stderr)[-1500:]
        run=subprocess.run([exe],env=env,text=True,capture_output=True,timeout=120)
        assert run.returncode==0,(mode,run.returncode,run.stdout[-300:],run.stderr[-300:])
        got.append(run.stdout.splitlines())
    assert len(got[0])==len(got[1])==len(main)
    # Which of two wrong values an error names may differ, and so may null times a text.
    plain=lambda x: x.split(" must be")[0].split(" list")[0]
    got=[[plain(x) for x in g] for g in got]
    different=[(a,b,out[int(a.split()[0])]) for a,b in zip(*got) if a!=b]
    assert not different,(len(different),different[:3])
print("PASS",len(main),"runs,",sum(" error " in x for x in got[0]),"with an error, the same in both modes")
