"""Texts and maps: joining with numbers, comparing and looking up, against Python."""
import os, random, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
rnd=random.Random(5)
numbers=[0,1,9,10,99,100,999,1000,9999,10000,99999,100000,999999,1000000,9999999,10000000,99999999,100000000,123456789012,
    -1,-9,-10,-12345678,-99999999,-100000000,4611686018427387903,9223372036854775807,-9223372036854775808]+[rnd.randrange(10**rnd.randrange(1,10)) for _ in range(60)]
prefixes=["a","ab","abc","abcd","abcde","abcdef","abcdefg","abcdefgh","abcdefghi","abcdefghijklmno","abcdefghijklmnop","é","日本","é1234","日本語日本語"]
code=["func show(n:int) {"]; want=[]
code.append("    showln(n,str(n),"+",".join('"%s"+str(n)'%p for p in prefixes)+")")
code.append("}")
code.append("func join(a,n) {return a+str(n)}")
for n in numbers:
    code.append(f"show({n if n!=-9223372036854775808 else '-9223372036854775807-1'})")
    want.append(" ".join([str(n),str(n)]+[p+str(n) for p in prefixes]))
    p=rnd.choice(prefixes); code.append(f'showln(join("{p}",{n if n!=-9223372036854775808 else "-9223372036854775807-1"}))'); want.append(p+str(n))
# Texts that differ in one place, or only in length.
texts=[]
for size in list(range(1,20))+[23,24,25,31,32,33]:
    base="".join(rnd.choice("abcxyz") for _ in range(size)); texts.append(base)
    at=rnd.randrange(size); texts+= [base[:at]+"Q"+base[at+1:],base+"a",base[:-1]]
texts=[t for t in dict.fromkeys(texts) if t]+["é"*n for n in (1,3,4,5,8)]
code.append("var all=["+",".join('"%s"'%t for t in texts)+"]")
code.append('''
func same(a,b) {return a==b}
var line="" for a in all {for b in all {var c=("x"+b).substring(1,len(b)+1) line=line+(same(a,c)?"1":"0")+(a!=c?"1":"0")+(a<c?"1":"0")}} showln(line)
''')
want.append("".join(("1" if a==b else "0")+("1" if a!=b else "0")+("1" if a.encode()<b.encode() else "0") for a in texts for b in texts))
# A map that grows, shrinks and is changed while it is looked at.
model={}; code.append("var m={}")
for step in range(900):
    k=rnd.choice(texts)+str(rnd.randrange(30)) if rnd.random()<.7 else rnd.choice(list(model) or ["a"])
    r=rnd.random(); made='("%s"+"%s")'%(k[:len(k)//2],k[len(k)//2:])
    if r<.6: code.append(f"var k{step}={made} m[k{step}]=(m[k{step}] ?? 0)+{step} showln(m[k{step}],len(m))"); model[k]=model.get(k,0)+step; want.append(f"{model[k]} {len(model)}")
    elif r<.85: code.append(f"var k{step}={made} m[k{step}]=(m[k{step}] ?? 0)+1 m.remove(k{step}) showln(m[k{step}],len(m))"); model.pop(k,None); want.append(f"null {len(model)}")
    elif r<.86: code.append("m.clear() showln(len(m),m[\"a\"])"); model={}; want.append("0 null")
    else: code.append(f"showln(m[{made}])"); want.append(str(model[k]) if k in model else "null")
code.append('showln(m.keys().join(","))'); want.append(",".join(model))
code.append('''
var big={} for (var i=0;i<20000;i++) {big["key"+str(i)]=i big["key"+str(i)]=big["key"+str(i)]+1}
var t=0 for (var i=0;i<20000;i++) {t=t+big["key"+str(i)]} showln(t,len(big))
for (var i=0;i<20000;i=i+3) {big.remove("key"+str(i))} t=0 for k in big.keys() {t=t+big[k]} showln(t,len(big))
''')
want+=["200010000 20000",f"{sum(i+1 for i in range(20000) if i%3)} {sum(1 for i in range(20000) if i%3)}"]
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"probe.dgn"; src.write_text("\n".join(code)+"\n")
    for mode in ([],["--generic"]):
        exe=Path(tmp)/"probe"
        done=subprocess.run([root/"dragon","-c",src,"-o",exe,*mode],env=env,timeout=240,text=True,capture_output=True)
        assert done.returncode==0,(done.stdout+done.stderr)[-1500:]
        run=subprocess.run([exe],env=env,text=True,capture_output=True,timeout=120)
        got=run.stdout.splitlines()
        for n,(a,b) in enumerate(zip(got,want)): assert a==b,(mode,n+1,a[:300],b[:300])
        assert len(got)==len(want) and run.returncode==0,(mode,len(got),len(want),run.returncode,run.stderr[-300:])
print("PASS",len(want),"lines of texts, numbers and maps in both modes")
