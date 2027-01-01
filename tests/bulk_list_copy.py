"""List concatenation, slice and bytes allocation retain ordinary value semantics."""
import os, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root),PATH=os.environ.get("DRAGON_TEST_PATH",""))
code=r'''
func check() {
    var a=fill_list(20000,[1])
    var b=a+a
    var c=b.slice(19999,20002)
    c[0][0]=42
    b[20000]=[99]
    gc()
    showln(len(a),len(b),len(c),a[0][0],b[0][0],b[20000][0],c[1][0])
    showln(b.slice(-10,2),b.slice(40000,50000),b.slice(3,1))
    var z: list[float]=fill_list(1000,1.5)
    var both=z+z
    var cut=z.slice(998,1002)
    showln(len(both),both[1999],cut)
    var zero=bytes(32769)
    zero[32768]=255
    gc()
    showln(len(zero),zero[0],zero[32768],len(bytes(-1)),len(bytes(0)))
}
check()
'''
with tempfile.TemporaryDirectory() as d:
    p=Path(d);src=p/'probe.dgn';src.write_text(code)
    outputs=[]
    for mode in ([],['--generic']):
        out=p/'probe'
        subprocess.run([root/'dragon','-c',src,'-o',out,*mode],env=env,check=True,timeout=120)
        outputs.append(subprocess.check_output([out],env=env,text=True,timeout=120).splitlines())
    assert outputs[0]==outputs[1],outputs
    assert outputs[0]==['20000 40000 3 42 42 99 42','[[42], [42]] [] []','2000 1.5 [1.5, 1.5]','32769 0 255 0 0'],outputs
print('PASS bulk list concat, slices, aliases, packed fallback, byte list and GC')
