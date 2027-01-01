"""Exercise compact retained objects and dynamic spill maps across GC."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = dict(os.environ, DRAGON_HOME=str(root))
source = r'''
class Node {
    id: int
    value: float
    link: Node
    label: str
    func init(i: int) {this.id=i this.value=i+0.5 this.label="item"+str(i)}
    func getid() -> int {return this.id}
}
class Child extends Node {
    own: int = 19
    func getid() -> int {return super.getid()+this.own}
}
func reflect(o) {
    showln(class_name(o), is_a(o,Node), is_a(o,"Node"), len(o))
    showln(o["id"], o["value"], o["link"].label, o["extra0"])
}
func called(o) -> int {
    var sum:int=0
    for(var k:int=0;k<100;k++) {sum=sum+o.getid()}
    return sum
}
func retained(n:int) -> int {
    var all:list[Node]=[]
    for(var i:int=0;i<n;i++) {
        var one=Node(i)
        all.push(one)
    }
    for(var i:int=0;i<n;i++) {
        all[i].link=all[(i+1)%n]
    }
    gc()
    var sum:int=0
    for(var i:int=0;i<n;i++) {
        sum=sum+all[i].link.id
        if all[i].label!="item"+str(i) {raise "lost field"}
    }
    return sum
}
var a=Child(7)
var b=Node(11)
a.link=b
var alias=a
for(var i=0;i<25;i++) {set_attr(a,"extra"+str(i),[i,i+1])}
a["extra0"]=[88]
alias.id=13
gc()
reflect(a)
showln(a.extra24, len(b), a.link==b, b.link==null)
showln(called(a), called(b))
var bound=a.getid
showln(bound())
try {a.getid=func(){return 0}} catch(e) {showln("sealed")}
try {set_attr(a,"id","wrong")} catch(e) {showln("checked")}
showln(a.id, a.own, b.id)
showln(retained(30000))
'''
expected = [
    "Child True True 30",
    "13 7.5 item11 [88]",
    "[24, 25] 4 True True",
    "3200 1100",
    "32", "sealed", "checked", "13 19 11", "449985000",
]
with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    src = tmp/"compact.dgn"
    src.write_text(source)
    for label,mode in (("optimized",[]),("generic",["--generic"])):
        exe=tmp/label
        subprocess.run([root/"dragon","-c",src,"-o",exe,*mode],check=True,env=env,timeout=120)
        output=subprocess.check_output([exe],env=env,text=True,timeout=120).splitlines()
        assert output==expected,(label,output,expected)
    # Run the same retained graph through the WASM backend when Node is present.
    node=shutil.which("node") or shutil.which("nodejs")
    subprocess.run([root/"dragon","-c",src,"--target","wasm32","-o",tmp/"compact"],env=env,check=True,timeout=120)
    if node:
        (tmp/"package.json").write_text('{"type":"module"}')
        output=subprocess.check_output([node,tmp/"compact.js"],env=env,text=True,timeout=180).splitlines()
        assert output==expected,("wasm",output,expected)
    else:
        print("SKIP WASM execution (Node unavailable)")
print("PASS compact fields, dynamic maps, inheritance, method caches, identity, and retained graph after GC")
