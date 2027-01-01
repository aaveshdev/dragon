"""Direct construction, one-word objects with extra fields across collections, lists of new objects, recursion as a loop."""
import os, subprocess, sys, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
code=r'''
class Ball {
    x: float
    v: float
    hits: int
    func init(x: float,v: float) {this.x=x this.v=v}
    func step(dt: float) {
        this.x=this.x+this.v*dt
        if this.x>10.0 {this.v=0.0-this.v this.hits=this.hits+1}
        if this.x<0.0 {this.v=0.0-this.v this.hits=this.hits+1}
    }
}
class Red extends Ball {
    name: str
    func label() {return this.name+":"+str(this.hits)}
}
class Plain { a: int b: float c: Ball }
class Given { a: int=5 b: list[int]=[] func init(k: int) {this.a=this.a+k} }
class Fussy {
    a: int
    func init(a: int) {if a<0 {raise "below zero"} this.a=a}
}
class Early { a: int func init(a: int) {return 7} }
var order=[]
func say(n: int) -> int {order.push(n) return n}
func untyped(n) {order.push(n) return n}

// Lists that stay here, that leave, and that hold something else.
func stays(n: int) -> int {
    var all: list[Ball]=[]
    for (var i: int=0;i<n;i++) {all.push(Ball(i/5,1.0+i))}
    for (var k: int=0;k<2000;k++) {for b in all {b.step(0.01)}}
    var hits: int=0
    for b in all {hits=hits+b.hits}
    return hits+len(all)
}
func leaves(n: int) {
    var all: list[Ball]=[]
    for (var i: int=0;i<n;i++) {all.push(Ball(i,1))}
    return all
}
func outside() {
    var all: list[Ball]=[]
    all.push(Ball(1,2))
    showln(all[0].x,all[1]==null,all[-1].v,len(all))
    var other=all
    other.push("text")
    var seen=0
    try {for b in all {seen=seen+b.x}} catch(e) {showln(seen,e)}
}
func mixed() -> float {
    var all: list[Ball]=[]
    all.push(Ball(1,2)) all.push(Red(3,4))
    var sum: float=0
    for b in all {sum=sum+b.x}
    all[0]=Ball(50,1)
    for b in all {sum=sum+b.x}
    return sum
}
func grows() -> int {
    var all: list[Ball]=[]
    all.push(Ball(1,1))
    for b in all {for (var i: int=0;i<40000;i++) {all.push(Ball(i,b.v))}}
    var n: int=0
    for b in all {if b.v==1.0 {n=n+1}}
    return n
}
showln(stays(50),len(leaves(9)),leaves(3)[2].x,mixed(),grows())
outside()

// Constructors.
var p=Plain()
showln(p.a,p.b,p.c==null,class_name(Red(1,2)),is_a(Red(1,2),Ball))
showln(Given(2).a,len(Given(1).b))
try {Fussy(-1)} catch(e) {showln(e)}
try {Ball("x",1)} catch(e) {showln(e)}
try {Ball(untyped(1),"y")} catch(e) {showln(e)}
showln(Early(4).a,Fussy(say(8)).a)
var r=Red(untyped(2),say(3))
r.name="red"
showln(r.label(),order)
func late() {return Soon(1).a}
try {showln(late())} catch(e) {showln(e)}
class Soon { a: int func init(a: int) {this.a=a} }
showln(late())

// Fields that were not declared, over collections and between each other.
func marked(n: int) {
    var all=[]
    for (var i: int=0;i<n;i++) {
        var b=Ball(i,1)
        if i%3==0 {b.tag="t"+str(i) b.next=Ball(i,2) b.next.deep=[i]}
        all.push(b)
    }
    for (var round: int=0;round<5;round++) {
        var junk=[]
        for (var j: int=0;j<20000;j++) {var g=Ball(j,1) if j%50==0 {g.tag="junk"} junk.push(g)}
        gc()
    }
    var good=0
    for (var i: int=0;i<n;i++) {
        var b=all[i]
        if b.x!=i {return "lost "+str(i)}
        if i%3==0 {if b.tag=="t"+str(i) and b.next.x==i and b.next.deep[0]==i and len(b)==5 {good=good+1}}
        elif b.tag==null and len(b)==3 {good=good+1}
    }
    return good
}
showln(marked(3000))

// Recursion.
func fib(n: int) -> int {if n<2 {return n} return fib(n-1)+fib(n-2)}
func total(n: int) -> int {if n==0 {return 0} return n+total(n-1)}
func turn(a: int,b: int) -> int {if b==0 {return a} return turn(b,a%b)}
func swap(a: int,b: int,n: int) -> int {if n<=0 {return a*1000+b} return swap(b,a+1,n-1)}
func trib(n: int) -> int {if n<3 {return 1} return trib(n-1)+trib(n-2)+trib(n-3)}
func less(n: int) -> int {if n<1 {return 1} return less(n-1)-less(n-2)}
func ack(m: int,n: int) -> int {
    if m==0 {return n+1}
    if n==0 {return ack(m-1,1)}
    return ack(m-1,ack(m,n-1))
}
func local(n: int) -> int {
    var t: int
    if n<=0 {return t}
    t=t+n
    return t+local(n-1)
}
func wide(n: int) -> int {if n<1 {return 1} return wide(n-1)*3+wide(n-1)}
func big(n: int) -> int {if n==0 {return 1} return 9223372036854775807+big(n-1)}
showln(fib(25),fib(0),fib(-3),fib(1),fib(2),total(20000),turn(1071,462),swap(1,2,5),trib(18),less(12))
showln(ack(2,9),local(10),wide(8),big(5))

// A list that is filled with something other than zero, and one that grows far.
var f=fill_list(100000,"ab")
showln(f[0],f[511],f[512],f[513],f[99999],len(f))
var long=[]
for (var i=0;i<300000;i++) {long.push(i)}
var map={}
for (var i=0;i<60000;i++) {map["k"+str(i)]=i}
gc()
var right=0
for (var i=0;i<300000;i++) {if long[i]==i {right=right+1}}
for (var i=0;i<60000;i++) {if map["k"+str(i)]==i {right=right+1}}
showln(right)
'''
def model():
    def stays(n):
        a=[[i/5,1.0+i,0] for i in range(n)]
        for k in range(2000):
            for b in a:
                b[0]+=b[1]*0.01
                if b[0]>10: b[1]=-b[1]; b[2]+=1
                if b[0]<0: b[1]=-b[1]; b[2]+=1
        return sum(b[2] for b in a)+n
    fib=lambda n:n if n<2 else fib(n-1)+fib(n-2)
    trib=lambda n:1 if n<3 else trib(n-1)+trib(n-2)+trib(n-3)
    less=lambda n:1 if n<1 else less(n-1)-less(n-2)
    a,b=1,2
    for _ in range(5): a,b=b,a+1
    big=(9223372036854775807*5+1+2**63)%2**64-2**63
    return [f"{stays(50)} 9 2 57 40001",
        "1 True 2 1","1 b must be a Ball, not string",
        "0 0 True Red True","7 0","below zero","x must be a float, not string","v must be a float, not string",
        "0 8","red:0 [1, 8, 2, 3]","Not a function","1","3000",
        f"{fib(25)} 0 -3 1 1 {20000*20001//2} 21 {a*1000+b} {trib(18)} {less(12)}",
        f"21 55 {4**8} {big}","ab ab ab ab ab 100000","360000"]
expected=model()
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"probe.dgn"; src.write_text(code)
    for mode in ([],["--generic"]):
        out=Path(tmp)/"probe"
        subprocess.run([root/"dragon","-c",src,"-o",out,*mode],check=True,env=env,timeout=180)
        run=subprocess.run([out],env=env,text=True,capture_output=True,timeout=170)
        got=run.stdout.splitlines()
        assert run.returncode==0 and got==expected,(mode,run.returncode,run.stderr[-300:],[(i,a,b) for i,(a,b) in enumerate(zip(got,expected)) if a!=b],len(got),len(expected))
print("PASS direct objects, extra fields over collections, lists of new objects and recursion in both modes")
