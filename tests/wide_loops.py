"""Loops that take several numbers at once give what the ordinary loop gives.

Each function is run on short and long lists, lists that are the same one, numbers
near the limits and lists that hold something else. A second copy of the function
has one more statement in its loop, which keeps it to single steps. Both have to
give the same answers, errors included.
"""
import os, random, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
rnd=random.Random(11)

def place():
    return rnd.choice(["i","i","i","i","i+1","i+3","i-1","b+i","i+b","b+i+2"])
def real(depth=0):
    r=rnd.random()
    if depth>2 or r<.45: return "%s[%s]"%(rnd.choice("pqr"),place())
    if r<.6: return rnd.choice(["k","2.5","0.1","k","i","(i+1)"])
    if r<.66: return "sqrt(%s)"%real(depth+1)
    if r<.72: return "abs(%s)"%real(depth+1)
    if r<.77: return "(0.0-%s)"%real(depth+1)
    return "(%s%s%s)"%(real(depth+1),rnd.choice("+-*/+-*"),real(depth+1))
def whole(depth=0):
    r=rnd.random()
    if depth>2 or r<.55: return "%s[%s]"%(rnd.choice("pqr"),place())
    if r<.7: return rnd.choice(["m","3","1000","i","(i+2)"])
    return "(%s%s%s)"%(whole(depth+1),rnd.choice("+-"),whole(depth+1))

out=[]; calls=[]
head='''
func shown(list) {
    var n=len(list) var all=[]
    for (var i=0;i<n;i++) {if i<9 or i>n-9 {all.push(list[i])}}
    return str(n)+str(all)
}
'''
loops=["for (var i:int=s;i<n;i++) {%s}","for (var i:int=s;i<=n;i++) {%s}","for (var i:int=s;i<len(p);i++) {%s}","var i:int=s while i<n {%s i=i+1}"]
for f in range(140):
    kind="int" if f%2 else "float"
    make=whole if f%2 else real
    n=rnd.choice([1,1,1,2]); lines=[]
    if f%2 and rnd.random()<.45:
        lines.append(rnd.choice(["t=t+%s","t+=%s","t=%s+t"])%("%s[%s]"%(rnd.choice("pq"),place())))
        result="t"
    else:
        for _ in range(n): lines.append("%s[%s]=%s"%(rnd.choice("pq"),place() if rnd.random()<.3 else "i",make()))
        result="null"
    form=rnd.choice(loops); start=rnd.choice(['0','m','-7'])
    for name,extra in (("f",""),("g","u=u^i ")):
        loop=form%(extra+" ".join(lines))
        out.append(f"func {name}{f}(p:list[{kind}],q:list[{kind}],r:list[{kind}],s:int,n:int,b:int,k:float) {{var m:int=12 var u:int=0 var t:int={start} {loop} return {result}}}")
    calls.append((f,kind))
out.append('''
func reals(n) {var a=fill_list(n,0.5) for (var i=0;i<n;i++) {a[i]=(i*37%101-50)/8.0} return a}
func wholes(n,big) {
    var a=fill_list(n,3) for (var i=0;i<n;i++) {a[i]=i*37%101-50}
    if big==1 and n>6 {a[n-4]=4611686018427387900 a[5]=-4611686018427387900}
    if big==2 {for (var i=0;i<n;i++) {a[i]=a[i]*30000000000000000}}
    if big==3 and n>9 {a[9]="text"}
    if big==4 and n>9 {a[n-1]=2.5}
    if big==5 and n>9 {a[8]=null}
    if big==6 {for (var i=0;i<n;i++) {a[i]=a[i]*4294967296}}
    return a
}''')
out.append("""
func one(f,p,q,r,s,n,b) {var t=null try {t=f(p,q,r,s,n,b,1.5)} catch(e) {t="error "+str(e)} return str(t)+shown(p)+shown(q)}
var bad=0 var errors=0 var all=0
func twin(a) {return a.slice(0,len(a))}
func both(name,f,g,p,q,r,s,n,b,qp,rq) {
    // The copies share what the originals share.
    var p2=twin(p) var q2=qp?p2:twin(q) var r2=rq==1?q2:(rq==2?p2:r)
    var x=one(f,p,q,r,s,n,b) var y=one(g,p2,q2,r2,s,n,b)
    all=all+1 if x.starts_with("error") {errors=errors+1}
    if x!=y {bad=bad+1 showln("DIFFERENT",name,s,n,b) showln(x) showln(y)}
}""")
main=[]
for f,kind in calls:
    for _ in range(20):
        n=rnd.choice([0,1,3,4,5,7,8,9,12,16,21,40,64])
        size=lambda: n+rnd.choice([0,0,0,0,2,5,-1 if n else 0])
        mk=lambda: f"reals({size()})" if kind=="float" else f"wholes({size()},{rnd.choice([0,0,0,0,1,1,2,3,3,4,4,5,5,6])})"
        qp=rnd.random()<.3; rq=rnd.choice([0,0,1,2])
        main.append(f"p={mk()} q={'p' if qp else mk()} r={[mk(),'q','p'][rq]}")
        main.append(f"both({f},f{f},g{f},p,q,r,{rnd.choice([0,0,0,1,1,3,-2])},{n+rnd.choice([0,0,0,-1,1])},{rnd.choice([0,0,1,2,-1,9000000000,-9223372036854775807])},{qp},{rq})")
# Without types, and with lists of lists.
more='''
func plain(a,b) {var t=0 for (var i=0;i<len(a);i++) {t=t+a[i] a[i]=b[i]} return t}
func added(a) {var t=0 for (var i=0;i<len(a);i++) {t=t+a[i]} return t}
func each(a) {var t=0 for x in a {t=t+x} return t}
func rows(m:list,n:int) {
    for (var i:int=0;i<n;i++) {
        var row:list[float]=m[i] var first:list[float]=m[0]
        for (var j:int=0;j<n;j++) {row[j]=row[j]*2.0+first[j]}
    }
    return m
}
func product(a:list[float],b:list[float],n:int) {
    var c:list[float]=fill_list(n*n,0.0)
    for (var i:int=0;i<n;i++) {
        for (var k:int=0;k<n;k++) {
            var f:float=a[i*n+k]
            for (var j:int=0;j<n;j++) {c[i*n+j]=c[i*n+j]+f*b[k*n+j]}
        }
    }
    return c
}
func up(a:list[int],b:list[int]) {var c:list[int]=fill_list(len(a),0) for (var i:int=0;i<len(a);i++) {c[i]=a[i]+b[i]} return c}
func down(a:list[int],b:list[int]) {var c:list[int]=fill_list(len(a),0) for (var i:int=0;i<len(a);i++) {c[i]=a[i]-b[i]} return c}
var most=4611686018427387903
for (var at=0;at<9;at++) {
    for near in [most,0-most-1,most-1000,1000-most] {
        for by in [1,-1,999,1000,1001,-999,-1000,-1002,most] {
            var a=fill_list(9,5) var b=fill_list(9,by) a[at]=near
            showln(up(a,b)[at],up(b,a)[at],down(a,b)[at],down(b,a)[at])
        }
    }
}
showln(plain(wholes(30,0),wholes(30,0)),added(wholes(30,0)),added(wholes(30,1)),added(wholes(30,2)),added(wholes(3,0)),added(reals(30)))
showln(each(wholes(30,0)),each(wholes(30,1)),each(wholes(30,2)),each(reals(30)))
var m=[] for (var i=0;i<11;i++) {m.push(reals(11))} m[4]=m[0] showln(rows(m,11))
showln(product(reals(169),reals(169),13))
showln(added(fill_list(100000,2147483647)),added(fill_list(100000,4611686018427387903)),added(fill_list(100000,-2147483649)))
'''
code=head+"\n".join(out)+"\nvar p=[] var q=[] var r=[]\n"+"\n".join(main)+"\nshowln(all,errors,bad)\n"+more
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"probe.dgn"; src.write_text(code); got=[]
    for mode in ([],["--generic"]):
        exe=Path(tmp)/"probe"
        subprocess.run([root/"dragon","-c",src,"-o",exe,*mode],check=True,env=env,timeout=240,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        run=subprocess.run([exe],env=env,text=True,capture_output=True,timeout=120)
        assert run.returncode==0,(mode,run.returncode,run.stdout[-300:],run.stderr[-300:])
        assert "DIFFERENT" not in run.stdout,(mode,run.stdout[:1500])
        got.append(run.stdout.splitlines())
    # What is well defined has to be the same without the optimizer, too.
    assert got[0][1:]==got[1][1:],[x for x in zip(*got) if x[0]!=x[1]][:3]
print("PASS",got[0][0].split()[0],"runs of wide loops against single steps,",got[0][0].split()[1],"with an error")
