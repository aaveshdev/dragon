"""Scalar replacement: native code, exact output, escape and class binding guards."""
import os, shutil, subprocess, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = dict(os.environ, DRAGON_HOME=str(root))
source = '''
class Point {
    x: int
    y: int
    func init(a: int,b: int) {this.x=a this.y=b}
    func step() {this.x++}
}
class Vec {
    x: float
    y: float
    func init(a: float,b: float) {this.x=a this.y=b}
}
class Zero {
    x: int
    y: float
}
func work(n: int) -> int {
    var sum: int=0
    for (var i: int=0;i<n;i++) {
        var p=Point(i,3)
        p.y=p.y+i
        sum=sum+p.x+p.y
    }
    return sum
}
func workfloat(n: int) -> float {
    var sum: float=0
    for (var i: int=0;i<n;i++) {
        var p: Vec=Vec(i,0.5)
        p.y=p.x+p.y
        sum=sum+p.x+p.y
    }
    return sum
}
func zero() -> float {
    var p=Zero()
    p.x=p.x+4
    return p.x+p.y
}
func escape() {
    var a=Point(1,2)
    var b=a
    b.x=7
    return a
}
func retained() -> int {
    var all: list[Point]=[]
    for (var i: int=0;i<100;i++) {
        var p=Point(i,3)
        all.push(p)
    }
    all[0].x=19
    return all[0].x+all[99].x
}
func method() -> int {
    var p=Point(1,2)
    p.step()
    return p.x
}
func capture() {
    var p=Point(8,2)
    return func() {return p.x}
}
func early(n: int) -> int {
    var p=Late(n)
    return p.x
}
try {showln(early(4))} catch(e) {showln("caught")}
class Late {
    x: int
    func init(x: int) {this.x=x}
}
class Dynamic {
    x: int
    func init(x: int) {this.x=x}
}
var alias=Dynamic
func rebound(n: int) -> int {
    var p=Dynamic(n)
    return p.x
}
showln(work(0))
showln(work(1))
showln(work(10000))
showln(workfloat(1000))
showln(zero())
showln(escape().x)
showln(retained())
showln(method())
var captured=capture()
showln(captured())
showln(early(9))
showln(rebound(11))
'''
expected = ["caught", "0", "3", "100020000", "999500", "4", "7", "118", "2", "8", "9", "11"]
with tempfile.TemporaryDirectory() as temp:
    src = Path(temp)/"probe.dgn"
    src.write_text(source)
    for label, mode in [("optimized", []), ("generic", ["--generic"])]:
        exe = Path(temp)/label
        subprocess.run([root/"dragon", "-c", src, "-o", exe, *mode],
                       env=env, check=True, timeout=180)
        output = subprocess.check_output([exe], env=env, text=True, timeout=30).splitlines()
        assert output == expected, (label, output, expected)
        if label == "optimized" and shutil.which("objdump"):
            asm = subprocess.check_output(["objdump", "-d", "--disassemble=it:work", exe], text=True)
            assert "<it:work>:" in asm, asm
            calls = [line for line in asm.splitlines() if "call " in line or "callq " in line]
            assert all("noMethod" in line for line in calls), calls
print("PASS scalar object fields, float conversion, zero defaults, escaping references, early class call and class alias")
