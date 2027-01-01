"""Programs without types: what the compiler works out must not change what they do."""
import os, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
code=r'''
import "math"
// Fields that turn out as something else later.
class A { func init(x) {this.x=x this.n=0} func up() {this.n++ return this.n} func get() {return this.x} }
var a=A(1) a.x="text" showln(a.x,a.get(),a.up(),len(a))
class B { func init(x) {this.x=x this.n=0} func half() {this.x=this.x/2 return this.x} }
var b=B(5) showln(b.half(),b.half(),b.x*4)
var b2=B(8) showln(b2.half(),b2.half(),typeof(b2.x))
// Set only sometimes, set late, looked at too early.
class C { func init(x) {if x>1 {this.big=1} this.x=x} }
showln(len(C(1)),len(C(2)),C(1).big==null,C(5).big)
class D { func init(x) {this.look() this.x=x} func look() {seen.push(this.x)} }
var seen=[] D(3) D(4) showln(seen)
class E1 { func init(x) {this.x=x if x==0 {return null} this.y=x*2} }
showln(E1(0).y,E1(3).y,len(E1(0)),len(E1(3)))
class F1 { func init() {this.a=len(this) this.b=len(this)} }
var f1=F1() showln(f1.a,f1.b)
class G1 { func set(v) {this.v=v} func get() {return this.v} }
var g=G1() showln(g.get(),len(g)) g.set(2) showln(g.get(),len(g))
// Names made at run time.
class H { func init(x) {this.x=x} func get() {return this.x+1} }
func put(o,k,v) {o[k]=v}
var h=H(1) put(h,"x","seven") showln(h.x,h.get()) put(h,"x",2.5) showln(h.get())
set_attr(h,"x",[1]) showln(h.x)
class I1 { func init(x) {this.x=x} }
var i1=I1(1) i1["x"]="s" showln(i1.x,i1["x"])
// Methods that are replaced, taken out, and called with other things.
class J { func init(x) {this.x=x} func say(p) {return p} }
var j=J(1) showln(j.say(1)) var say=j.say showln(say("out"),say(2.5))
j.say=func(p) {return "new "+str(p)} showln(j.say(3))
class K1 { func init(x) {this.x=x} func say(p) {return p} }
K1.say=func(p) {return [9,p]} showln(K1(4).say(5))
var made=[J,K1] showln(made[0]("t").x,made[1](null).x)
// Families.
class P { func init(x) {this.x=x} func area() {return this.x*this.x} func name() {return "p"} func both(k) {return this.name()+str(this.area()+k)} }
class Q extends P { func init(x,y) {super.init(x) this.y=y} func area() {return this.x*this.y} func name() {return "q"} }
class R extends Q { func init(z) {this.z=z} }
class S1 extends P {}
showln(P(2).both(1),Q(2,3).both(1.5),S1(4).both(0),R(9).x,R(9).z)
class T1 { func init(x) {this.x=x} func with(o) {return this.x+o.x} func copy() {return T1(this.x)} }
class U1 extends T1 { func init(x,t) {super.init(x) this.t=t} }
showln(T1(1).with(U1(2,"u")),U1(3,null).with(T1(4)).x,T1(5).copy().x,U1(1,[2]).t)
class V1 { func init(next) {this.next=next this.value=1} }
var v=V1(V1(null)) showln(v.next.next,v.next.value,v.next.next.value)
v.next=5 showln(v.next,v.next.value)
// Functions.
func one(n) {return n+1}
showln(one(1),one(2))
func two(n) {return n+n} showln(two(1),two("a"),two(1.5),two([1]))
func three(n) {n=n/2 return n} showln(three(3),three(4))
func four(n,m) {return m} showln(four(1),four(1,2),four(1,2,3))
func five(n,m=3) {return n*m} showln(five(2),five(2,4),five(2,m:5))
func six(n) {return n} var alias=six showln(alias("x"),six(1))
func seven(n) {return n*2} showln([3,1,2].map(seven),seven(4))
func eight(n) {if n>3 {return "big"} return n} showln(eight(1)+1,eight(5)+1)
func nine(n) {if n>3 {return n}} showln(nine(1),nine(5))
func ten(n) {var t=null if n>1 {t=n} return t} showln(ten(1),ten(2))
func eleven(n) {for (var i=0;i<n;i++) {var late=null if i>0 {late=i} if i==2 {return late} } return n} showln(eleven(1),eleven(5))
func twelve(n) {var f=func() {n="changed"} f() return n} showln(twelve(1))
func thirteen(n) {var f=func(k) {return k+n} return f} showln(thirteen(1)(2),thirteen(1)("s"))
func fourteen(...all) {return len(all)} showln(fourteen(1,2,3),fourteen())
func fifteen(o) {return o==null?0:o.x} showln(fifteen(null),fifteen(T1(8)))
func sixteen(n) {try {if n>1 {raise "e"} return n} catch(e) {n=e} return n} showln(sixteen(1),sixteen(2))
func seventeen(n) {switch n { case 1: return 10 default: return "d" }} showln(seventeen(1),seventeen(2))
func early() {return later} showln(early()) var later=3 showln(early())
func addlater(k) {return k==null?"none":k+1} func call1() {return addlater(gl)} showln(call1()) var gl=4 showln(call1())
func evil(n) {return n%2==0} showln(evil(4),evil(7))
func wide(n) {return n*4611686018427387904} showln(wide(1),wide(2),wide(3))
func deep(n,acc) {if n==0 {return acc} return deep(n-1,acc+0.5)} showln(deep(10,0),deep(0,0),deep(3,1))
func sum(list) {var t=0 for x in list {t=t+x} return t} showln(sum([1,2]),sum([1.5]),sum([]))
func swap(p,q) {var t=p p=q q=t return [p,q]} showln(swap(1,"b"),swap(2,3))
func big(n) {return n+9007199254740993} showln(big(0),big(2))
func flo(n) {return floor_int(n/2)+int(n/3)+n%3} showln(flo(7),flo(-7))
func mathy(n) {return math.floor(n)+math.sqrt(n)} showln(mathy(4),mathy(2.25))
func cmp(p,q) {return q-p} var l=[3,1,2] l.sort(cmp) showln(l,cmp(1,2))
func text(n) {return "n="+n} showln(text(1),text(2.0),text(True))
func ret(n) {return n>1?n:null} showln(ret(1),ret(2))
// Fields with functions and lists; equality; many objects.
class W { func init(f) {this.f=f this.l=[] this.m={}} func run(x) {return this.f(x)} }
var w=W(func(x) {return x*2}) showln(w.run(4),w.f(5)) w.l.push(1) w.m["k"]=2 w.m.j=3 showln(w.l,w.m,W(null).l)
class X1 { func init(x) {this.x=x} func me() {return this} }
var x1=X1(2) showln(x1.me()==x1,x1.me().me().x,x1==X1(2)) x1.extra="more" showln(x1.extra,len(x1))
func hold(n) {var all=[] for (var i=0;i<n;i++) {all.push(X1(i))} all.push("odd") return all}
var held=hold(3) showln(held[1].x,held[3],len(held))
func total(n) {var all=[] for (var i=0;i<n;i++) {all.push(X1(i/2))} var t=0 for o in all {t=t+o.x} return t} showln(total(5))
class Y { func init(n) {this.n=n this.n=this.n+1 this.kind="y"+this.n} } showln(Y(1).kind,Y(1.5).kind)
class Z { func init(n) {var k=n*2 this.k=k this.j=this.k+0.5} func add(o) {return Z(this.k+o.k)} } showln(Z(1).add(Z(2)).k,Z(1).j)
func shadow(A) {return A+1} showln(shadow(1))
class Node { func init(v) {this.v=v this.kids=[]} func add(n) {this.kids.push(n) return this} func sum() {var t=this.v for k in this.kids {t=t+k.sum()} return t} }
showln(Node(1).add(Node(2).add(Node(3.5))).add(Node(4)).sum())
showln(class_name(Node(1)),is_a(Q(1,2),P),is_a(1,P),has_attr(Node(1),"v"),has_attr(Node(1),"zz"))
'''
expected='''\
text text 1 2
2.5 1.25 5
4 2 int
1 2 True 1
[null, null]
null 6 1 2
0 1
null 0
2 1
seven seven1
3.5
[1]
s s
1
out 2.5
new 3
[9, 5]
t null
p5 q7.5 p16 null 9
3 null 5 [2]
null 1 null
5 null
2 3
2 aa 3 [1, 1]
1.5 2
null 2 2
6 8 10
x 1
[6, 2, 4] 8
2 big1
null 5
null 2
1 2
changed
3 s1
3 0
0 8
1 e
10 d
null
3
none
5
True False
4611686018427387904 -9223372036854775808 -4611686018427387904
5 0 2.5
3 1.5 0
[b, 1] [3, 2]
9007199254740993 9007199254740995
6 -7
6 3.5
[1, 2, 3] 1
n=1 n=2 n=True
null 2
8 10
[1] { j: 3, k: 2 } []
True 2 False
more 2
1 odd 4
5
y2 y2.5
12 2.5
2
10.5
Node True False True False
'''.splitlines()
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"probe.dgn"; src.write_text(code)
    for mode in ([],["--generic"]):
        out=Path(tmp)/"probe"
        subprocess.run([root/"dragon","-c",src,"-o",out,*mode],check=True,env=env,timeout=120,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        run=subprocess.run([out],env=env,text=True,capture_output=True,timeout=60)
        assert run.returncode==0,(mode,run.returncode,run.stdout,run.stderr)
        got=run.stdout.splitlines()
        for n,(a,b) in enumerate(zip(got,expected)): assert a==b,(mode,n+1,a,b)
        assert len(got)==len(expected),(mode,len(got))
print("PASS",len(expected),"lines from a program without types in both modes")
