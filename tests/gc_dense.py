"""Dense metadata, explicit and automatic GC, argument scratch roots."""
import os, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH=os.environ.get('DRAGON_TEST_PATH',''),DRAGON_HOME=str(root),DRAGON_CC='/missing',CC='/missing',DRAGON_RUNTIME='/missing')
code=r'''
import "mem"
class Node {
    func init(v) {this.v=v}
    func f(a,b,c,d,e,f,g) {gc() return this.v+a+b+c+d+e+f+g}
    func big(a,b,c,d,e,f,g,h,i) {gc() return this.v+a+b+c+d+e+f+g+h+i}
    func rec(n) {
        if n==0 {gc() return this.v}
        return this.rec(n-1)+1
    }
    func save(a,b) {gc() return func(){gc() return this.v+a+b}}
}
func named(a,b,c) {gc() return a*100+b*10+c}
func bigNamed(a,b,c,d,e,f,g,h,i) {gc() return a+b+c+d+e+f+g+h+i}
func rest(...items) {gc() return items.length}
var obj=Node(10)
var method=obj.f
var closure=obj.save(3,4)
var keep=[]
var i=0
while i<80000 {
    var a={"list":[i,str(i),"hé🙂"],"n":Node(i)}
    if i%10000==0 {keep.push(a)}
    i=i+1
}
gc()
showln(keep.length,keep[7].list[1],keep[7].n.v)
showln(obj.f(1,2,3,4,5,6,7),method(1,2,3,4,5,6,7),obj.big(1,2,3,4,5,6,7,8,9))
showln(obj.rec(20),closure(),named(c:3,a:1,b:2),bigNamed(i:9,h:8,g:7,f:6,e:5,d:4,c:3,b:2,a:1),rest(1,2,3,4,5,6,7,8,9))
var one=mem.alloc(4096)
var two=mem.alloc(16)
mem.write_byte(one,4095,77)
mem.write_byte(two,15,88)
gc()
showln(mem.read_byte(one,4095),mem.read_byte(two,15))
'''
with tempfile.TemporaryDirectory() as temp:
    tmp=Path(temp);src=tmp/'probe.dgn';src.write_text(code)
    for mode in [[],['--generic']]:
        build=subprocess.run([root/'dragon','-c',src,'-o',tmp/'probe',*mode],env=env,capture_output=True,text=True,timeout=120)
        assert build.returncode==0,(build.stdout,build.stderr)
        run=subprocess.run([tmp/'probe'],env=env,capture_output=True,text=True,timeout=120)
        assert run.returncode==0,(run.returncode,run.stdout,run.stderr)
        assert run.stdout.splitlines()==['8 70000 70000','38 38 55','30 17 123 45 9','77 88'],run.stdout
print('PASS dense GC and stack arguments in optimized and generic execution')
