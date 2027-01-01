"""Two fields read from the same value when that value is null, a text or an object."""
import os, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
code='''
func two(x) {
    var a=x.name
    var b=x.age
    return [a,b]
}
func again(x) {
    var out=[]
    for (var i=0;i<3;i++) {out.push(x.name) out.push(x.age)}
    return out
}
showln(two({name:"dragon",age:3}))
showln(two(null))
showln(two("text"))
showln(two(5))
showln(again(null))
'''
expected=["[dragon, 3]","[null, null]","[null, null]","[null, null]","[null, null, null, null, null, null]"]
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"probe.dgn"; src.write_text(code)
    for mode in ([],["--generic"]):
        out=Path(tmp)/"probe"
        subprocess.run([root/"dragon","-c",src,"-o",out,*mode],check=True,env=env,timeout=120)
        run=subprocess.run([out],env=env,text=True,capture_output=True,timeout=60)
        assert run.returncode==0,(mode,run.returncode,run.stdout)
        assert run.stdout.splitlines()==expected,(mode,run.stdout)
print("PASS fields of null, text, number and object in both modes")
