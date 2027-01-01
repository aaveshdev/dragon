"""Compact JSON and emitted A64 leaf helper instructions."""
import json, os, struct, subprocess, tempfile
from pathlib import Path
from arm_check import execute, signed
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH=os.environ.get('DRAGON_TEST_PATH',''),DRAGON_HOME=str(root),DRAGON_CC='/missing',CC='/missing',DRAGON_RUNTIME='/missing',DRAGON_PACKAGES='')
def run(*args):
    p=subprocess.run(args,env=env,cwd=tmp,capture_output=True,text=True,timeout=90)
    assert p.returncode==0,(args,p.stdout,p.stderr)
    return p.stdout
def symbols(b):
    off=struct.unpack_from('<Q',b,40)[0]
    step,n=struct.unpack_from('<HH',b,58)
    sections=[struct.unpack_from('<IIQQQQIIQQ',b,off+i*step) for i in range(n)]
    names={}
    for s in sections:
        if s[1]!=2:continue
        strings=sections[s[6]][4]
        for i in range(s[4],s[4]+s[5],s[9]):
            name,_,_,_,addr,_=struct.unpack_from('<IBBHQQ',b,i)
            start=strings+name
            names[b[start:b.index(0,start)].decode()]=addr
    return names
with tempfile.TemporaryDirectory() as td:
    tmp=Path(td)
    src=tmp/'frame.dgn'
    frame={'z':[None,True,False,1,-9223372036854775808,9223372036854775807,1.25,-0.125,'é🙂\n\t"\\\r\b\f\x01'], 'a':{'z':4,'n':None,'a':[]},'large':{str(i):i for i in range(55)}}
    literal=json.dumps(frame,ensure_ascii=False,separators=(',',':'))
    expected=json.dumps(frame,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    src.write_text('import "json"\nvar frame=json.decode('+json.dumps(literal,ensure_ascii=False)+')\nshowln(json.encode(frame))\nvar m={"z":2,"a":1,"b":3}\nm.remove("a")\nm["q"]=4\nshowln(json.encode(m))\nvar items=[3,4,5]\nitems[1]=7\nshowln(json.encode(items))\nshowln(items[-1],items[99],len(items),1<2,1==2)\n')
    run(root/'dragon','-c',src,'-o',tmp/'frame')
    actual=run(tmp/'frame').splitlines()
    assert actual[0]==expected,(actual[0],expected)
    assert actual[1:]==['{"b":3,"q":4,"z":2}','[3,7,5]','5 null 3 True False'],actual
    src.write_text('import "json"\nfunc main(){var l=[1,2,3] l[0]=2 showln(json.encode(l),l[1],len(l),l[0]<l[1],l[0]==l[1])}\nmain()\n')
    run(root/'dragon','-c',src,'--target','linux-arm64','-o',tmp/'arm')
    blob=(tmp/'arm').read_bytes()
    syms=symbols(blob)
    b=bytearray(blob)
    b.extend(bytes((-len(b))%8))
    base=len(b)
    tag=lambda x: signed(x*2+1)
    b.extend(struct.pack('<7Q',5,3,4,base+32,tag(7),tag(8),tag(9)))
    key=len(b)
    chars='hello é🙂'.encode()
    b.extend(struct.pack('<Q',4)+chars+b'\0')
    b.extend(bytes((-len(b))%8))
    def call(name,args,want,checks=()):
        got=execute(b,syms['r:'+name],args,checks=checks)[0]
        assert got==want,(name,args,got,want)
    for value,kind in [(0,0),(2,1),(6,1),(tag(-4),2),(base,5),(key,4)]:
        call('kind',(value,),kind)
    for i in [-2**62,-123,0,123,2**62-1]:
        call('integer',(i,),tag(i));call('un',(tag(i),),i)
    call('param',(base+32,3,1),tag(8))
    call('param',(base+32,3,3),0)
    # Eight letters at a time, the rest with zeros after them.
    h=5381
    for at in range(0,len(chars)//8*8+8,8):
        h=(h ^ int.from_bytes(chars[at:at+8],'little'))*0x9e3779b97f4a7c15 & (1<<64)-1
        h^=signed(h)>>32 & (1<<64)-1
    call('maphash',(key,),signed(h))
    call('length',(base,),3)
    for i,v in [(0,7),(2,9),(-1,9)]:
        call('index',(base,tag(i)),tag(v))
    call('index',(base,tag(3)),0)
    call('assign',(base,tag(1),tag(99)),tag(99),[(base+40,struct.pack('<Q',tag(99)))])
    for x,y in [(-2**62,0),(0,-1),(2**62-1,2**62-1),(-2,-2)]:
        call('equal',(tag(x),tag(y)),int(x==y))
        call('less',(tag(x),tag(y)),int(x<y))
print('Game runtime: sorted JSON, map mutation, list indexing and emitted ARM64 helper checks passed')
