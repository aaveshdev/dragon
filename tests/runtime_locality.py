"""GC page locality, constructor caching, and UTF-8 offset regressions."""
import json, os, random, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root),PATH=os.environ.get("DRAGON_TEST_PATH",""))
code=r'''
import "mem"
var calls=0
class PlainBase {}
class PlainChild extends PlainBase { x: int }
func effect() { calls=calls+1 }
func effect2() { calls=calls+10 }
func defaults() { calls=calls+100 }
func test() {
    var a=PlainChild()
    var b=PlainChild()
    showln(a.x,b.x,calls)
    PlainBase.init=effect
    a=PlainChild()
    b=PlainChild()
    showln(calls)
    PlainBase.init=effect2
    a=PlainChild()
    b=PlainChild()
    showln(calls)
    PlainBase.__fields=defaults
    a=PlainChild()
    b=PlainChild()
    showln(calls)
    gc()
    a=PlainChild()
    showln(calls,a.x)
}
test()
class Node {
    x: int
    next: Node
    func init(x: int) {this.x=x}
}
class Defaulted {
    x: int=7
    stuff: list[int]=[]
}
func graph() {
    var rows=[]
    for (var i: int=0;i<30000;i++) {
        var n=Node(i)
        n.next=n
        if i%3==0 {n.extra=[i]}
        rows.push(n)
    }
    gc()
    var valid: int=0
    for (var i: int=0;i<30000;i++) {
        if rows[i].next.x==i {valid++}
    }
    var x=Defaulted()
    x.stuff.push(42)
    var y=Defaulted()
    showln(valid,x.x,len(x.stuff),len(y.stuff))
    rows=[]
    gc()
    showln(Node(17).x)
}
graph()
var buffer=mem.alloc(320)
for (var i: int=0;i<300;i++) {mem.write_byte(buffer,i,65)}
showln(len(buffer),char_at(buffer,299))
mem.write_byte(buffer,120,0)
showln(len(buffer),char_at(buffer,299),char_at(buffer,119))
mem.write_byte(buffer,120,195)
mem.write_byte(buffer,121,169)
showln(len(buffer),char_at(buffer,120),char_at(buffer,298))
''' 
expected=["0 0 0","2","22","242","352 0","30000 7 1 0","17","300 A","120  A","299 é A"]
rng=random.Random(3123)
for i,s in enumerate(["abcXYZ012"*43,"é中🙂ab"*91,"x"*300+"🙂"+"q"*271,"𝄞"*257,"ab", ""]):
    code+=f'\nvar text{i}={json.dumps(s,ensure_ascii=False)}\n'
    # Establish both the forward offset cache and the scalar count cache.
    # Descending and randomized indexes exercise both fast and fallback paths.
    code+=f'showln(char_at(text{i},{len(s)//2}))\n'
    expected.append(s[len(s)//2:len(s)//2+1])
    code+=f'showln(char_at(text{i},{len(s)//4}))\n'
    expected.append(s[len(s)//4:len(s)//4+1])
    code+=f'showln(len(text{i}))\n'
    expected.append(str(len(s)))
    for j in [-1,0,1,len(s),len(s)+5]+[rng.randrange(max(1,len(s))) for _ in range(45)]:
        start=max(j,0)
        code+=f'showln(char_at(text{i},{j}),"|",substr(text{i},{j},4))\n'
        expected.append((s[j:j+1] if j>=0 else "")+" | "+s[start:start+4])
    for query in ["a","🙂","XYZ","𝄞","qq","missing"]:
        code+=f'showln(index_of(text{i},{json.dumps(query,ensure_ascii=False)}))\n'
        expected.append(str(s.find(query)))
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"test.dgn"; src.write_text(code)
    for mode in ([],["--generic"]):
        out=Path(tmp)/"test"
        subprocess.run([root/"dragon","-c",src,"-o",out,*mode],check=True,env=env,timeout=180)
        result=subprocess.check_output([out],env=env,text=True,timeout=120).splitlines()
        assert result==expected,(mode,next(((i,a,b) for i,(a,b) in enumerate(zip(result,expected)) if a!=b), (len(result),len(expected))))
print("PASS constructor cache invalidation, inherited defaults, independent mutable fields, GC survival, buffer mutation and",len(expected)-10,"UTF-8 checks in both modes")
