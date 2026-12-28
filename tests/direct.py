#!/usr/bin/env python3
"""Integration tests. Standard library only. All Dragon subprocesses run with an empty PATH."""
import base64
import zlib
import concurrent.futures as cf
import ctypes as c
import json
import os
from pathlib import Path
import random
import struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

if not __debug__:
    raise SystemExit("Please run tests without Python -O")
root = Path(__file__).resolve().parents[1]
compiler = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root/"dragon"
env = dict(os.environ, PATH=os.environ.get('DRAGON_TEST_PATH',''), DRAGON_HOME=str(root), DRAGON_CC="/missing", CC="/missing",
           DRAGON_RUNTIME="/missing", DRAGON_APP_PARTS="/missing")
I, D, B, S, P = c.c_int64, c.c_double, c.c_int, c.c_char_p, c.c_void_p
env["DRAGON_PACKAGES"]=""
rng = random.Random(20261219)
lo, hi = -(2**63), 2**63-1

def run(*args, want=0, data="", custom=None):
    res = sp.run(args, cwd=tmp, input=data, text=True, env=env if custom is None else custom,
                 capture_output=True, timeout=40)
    assert res.returncode == want, (args, res.returncode, res.stdout, res.stderr)
    return res.stdout

def source(name, text):
    path = tmp/name
    path.write_text(text, encoding="utf8")
    return path

def build(src, name, *opts):
    out = tmp/name
    run(compiler, "-c", root/src, "-o", out, *opts)
    if "--lib" in opts:
        assert (tmp/(name+".h")).is_file()
        out = tmp/(("" if name.startswith("lib") else "lib")+name+".so")
    assert out.read_bytes()[:6] == b"\x7fELF\x02\x01", out
    return out

def elf(path):
    """Read program headers and DT_NEEDED without invoking inspection tools."""
    data = path.read_bytes()
    u = lambda fmt, offset: struct.unpack_from("<"+fmt,data,offset)
    assert u("HH",16) == (3,62)
    ph = u("Q",32)[0]
    size,n = u("HH",54)
    dynamic = {}
    needed = []
    types = set()
    for i in range(n):
        typ,flags,off,addr,_,length = u("IIQQQQ",ph+i*size)
        types.add(typ)
        if typ==1:
            assert flags & 3 != 3 and addr==off
        if typ==0x6474e551:
            assert flags & 1 == 0
        if typ==2:
            for j in range(off,off+length,16):
                tag,v = u("QQ",j)
                dynamic[tag]=v
                if tag==1: needed.append(v)
    assert 0x6474e551 in types
    return types,{data[dynamic[5]+pos:].split(b"\0",1)[0].decode() for pos in needed}

def fn(lib,name,result,*args):
    f=getattr(lib,name)
    f.restype,f.argtypes=result,args
    return f

def returned(lib,name,types,*args):
    p=fn(lib,name,P,*types)(*args)
    assert p
    try: return c.string_at(p).decode()
    finally: fn(lib,"dgn_free_string",None,P)(p)

def bootstrap():
    run(compiler,"--rebuild","-o",tmp/"one")
    run(tmp/"one","--rebuild","-o",tmp/"two")
    assert (tmp/"one").read_bytes()==(tmp/"two").read_bytes()==compiler.read_bytes()
    assert elf(compiler)[1] <= {"libm.so.6","libc.so.6"}
    # No support source present in this simulated installation.
    clean=dict(env,DRAGON_HOME=str(tmp))
    run(tmp/"two","--freestanding",root/"examples/int.dgn","-o",tmp/"solo",custom=clean)
    assert not ({2,3} & elf(tmp/"solo")[0])
    run(tmp/"one","--freestanding","--lib",root/"examples/numeric.dgn","-o",tmp/"numeric",custom=clean)
    numeric=tmp/"libnumeric.so"
    assert not elf(numeric)[1]
    lib=c.CDLL(str(numeric))
    assert fn(lib,"hyp",D,D,D)(3,4)==5.0
    assert fn(lib,"magnitude",D,D)(-1.25)==1.25
    assert fn(lib,"lerp",D,D,D,D)(2.5,3.5,0.125)==2.625
    assert fn(lib,"twice",I,I)(hi)==-2
    assert run(tmp/"solo")=="Dragon ✓ 610 5040 505346 -5 0 -9223372036854775808\n"
    # With no machine folder the compiler uses the copy built into it.
    run(compiler,"-c",root/"tests/math.dgn","-o",tmp/"embedded",custom=clean)
    run(tmp/"embedded")
    # A source change must reach the generated image. No binary template or cache.
    (tmp/"machine").mkdir()
    rt=(root/"machine/rt.dgn").read_text()
    (tmp/"machine/rt.dgn").write_text(rt.replace('string("True")','string("verified")'))
    path=source("bool.dgn","showln(True)")
    run(compiler,"-c",path,"-o",tmp/"bool",custom=clean)
    assert run(tmp/"bool")=="verified\n"

def cli():
    path=source("arguments and ' quotes.dgn","showln(argv[0]) showln(argv[1]) exit(23)")
    arg="arg ' $(echo 1) ; # $% ज़"
    assert run(compiler,"run",path,"-o",arg,want=23)=="-o\n"+arg+"\n"
    out=tmp/"untouched"
    out.write_text("original")
    for text,msg,opts in [
        ("showln(noSuchValue)","Undefined",[]),
        ("showln(9223372036854775808)","signed 64-bit",[]),
        ('showln([1,2])',"needs dynamic",["--freestanding"]),
        ('import "http" showln(http.get("test"))',"unsupported module",[]),
        ("showln(1)","unavailable",["--target","unknown-cpu"]),
        ("showln(1)","unknown option",["--no-such-flag"]),
    ]:
        why=run(compiler,"-c",source("fail.dgn",text),"-o",out,*opts,want=1)
        assert msg.lower() in why.lower(),(msg,why)
        assert out.read_text()=="original"
    why=run(compiler,"-c",source("typo.dgn",'var name="x"\nshowln(nmae)'),"-o",out,want=1)
    assert "typo.dgn:2:8" in why and "^^^^" in why and "`name`" in why,why
    assert "coincide" in run(compiler,"-c",path,"-o",path,want=1)
    out=build("tests/modt/main.dgn","directory with spaces/mod")
    assert run(out)=="80\n5\nutil0.5\n101\n"
    package=tmp/"project"
    (package/"lib").mkdir(parents=True)
    (package/"dep").mkdir()
    source("project/package.json",'{"name":"demo","dependencies":{"demo_tools":{"path":"dep"}}}')
    source("project/dep/package.json",'{"name":"demo_tools","main":"helpers.dgn"}')
    source("project/dep/helpers.dgn","func answer() {return 42}")
    app=source("project/lib/main.dgn",'import "package:demo_tools" as tools\nshowln(tools.answer())')
    assert run(compiler,app)=="42\n"
    assert not list(tmp.rglob("*.c")) and not list(tmp.rglob("*.o"))

def language():
    cases={
      "nested_for_break":(root/"tests/nested_for_break.out").read_text(),
      "var_scope":(root/"tests/var_scope.out").read_text(),
      "math":"3\n-1\n-9223372036854775808\nTrue\n[1, 2, hi]\n2.5\n-9223372036854775808\nhihihi\nTrue\nTrue\n3.14\n1e+300\n",
      "closure":"11\n12\nfail\ndone\n21\n",
      "heap":"9 70000 é中🙂\n301 301\n8 7 6\n",
      "features":'3.141592653589793 5 -1 [5, 3, 1]\n12\nfoo/bar linux x86_64\n{"ok":[1,2,9223372036854775807,-1500,true,null,"🙂"]}\nhéllo\nSSꟜꟋ꟒꟔ i̇\nint number number\n',
    }
    for name,expected in cases.items():
        out=build("tests/"+name+".dgn",name)
        assert run(out)==expected,name
    path=source("io.dgn",'''import "file"
file.write_bytes("data.bin",[65,0,255,10])
showln(file.read_bytes("data.bin"), file.size("data.bin"))
''')
    assert run(compiler,path)=="[65, 0, 255, 10] 4\n"
    stress=source("json.dgn",'import "json"\nvar a=json.decode(json.encode(range(20000)))\nshowln(len(a),a[19999])')
    assert run(compiler,stress)=="20000 19999\n"
    guard=source("guard.dgn",'func add(x,y) {return x+y}\nshowln(add(1,2),add(1.25,2),add("a","b"),add(9223372036854775807,1))')
    assert run(compiler,guard)=="3 3.25 ab -9223372036854775808\n"
    values=[lo,lo+1,-2**53-1,-1,0,2**53,2**53+1,hi,float(lo),float(hi),1.5,-0.5]
    expressions=[]; expected=[]
    for x in values:
        for y in values:
            for op,ans in zip(["<","<=",">",">=","==","!="],[x<y,x<=y,x>y,x>=y,x==y,x!=y]):
                expressions.append(f"showln({x} {op} {y})")
                expected.append(str(ans))
    assert run(compiler,source("cmp.dgn","\n".join(expressions))).splitlines()==expected

def loops():
    path=build("tests/induction.dgn","induction","--lib","--freestanding")
    assert not elf(path)[1]
    lib=c.CDLL(str(path))
    sumf,addf,it,rec=[fn(lib,name,I,I,I,I) for name in ("sumFrom","addFrom","iter","recurrence")]
    mix=fn(lib,"bitmix",I,I,I)
    assert fn(lib,"loopChangesBound",I,I,I)(1,2)==68
    wrap=lambda v:I(v).value
    for a,b in [(lo,hi),(lo,lo+2),(-1,hi),(hi,lo),(0,0),(hi-100,hi)]:
        n=max(0,b-a)
        assert sumf(a,b,17)==wrap(17+n*a+n*(n-1)//2)
        assert addf(a,b,hi)==wrap(hi+13*n)
    for _ in range(600):
        a=rng.randrange(-300,300); b=a+rng.randrange(-10,250); n=max(0,b-a)
        x=rng.choice([lo,hi,rng.randint(-3000,3000),rng.randrange(1009)])
        assert sumf(a,b,x)==wrap(x+sum(range(a,b)))
        assert addf(a,b,x)==wrap(x+13*n)
        assert mix(x,a)==wrap((x<<(a&63))^(x>>(a&63)))
        for callback,k,t,m in [(it,31,7,1009),(rec,1664525,1013904223,2147483647)]:
            cur=x
            for _ in range(n):
                cur=wrap(cur*k+t)
                cur=(abs(cur)%m)*(-1 if cur<0 else 1)
            assert callback(a,b,x)==cur,(a,b,x,cur)
    assert run(build("tests/nonlinear.dgn","bits"))=="594660167\n"
    assert run(build("tests/float.dgn","fp"))=="96862\n"
    code='''func probe(x,y,n) {
    var i=0
    while i<n {x=x*0.5+y*0.125 y=y*0.75+0.375 i=i+1}
    return [x,y,i,typeof(x)]
}
'''
    for _ in range(120):
        code+=f"showln(probe({rng.choice([2,0.5,1.25,-0.75])},{rng.choice([1,-0.25,3.125])},{rng.randrange(-2,60)}))\n"
    path=source("fp-guards.dgn",code)
    assert run(build(path,"optimized"))==run(build(path,"reference","--generic"))

def shared():
    lib=c.CDLL(str(build("tests/nl2.dgn","oneLib","--lib")))
    assert fn(lib,"hyp",D,D,D)(3,4)==5
    assert fn(lib,"add",I,I,I)(hi,1)==lo
    assert fn(lib,"fact",I,I)(10)==3628800
    assert fn(lib,"fib",I,I)(22)==17711
    assert returned(lib,"greet",[S],b"Dragon")== "hi Dragon!"
    assert returned(lib,"esc",[S],b'a"\t\n\x01')=='"a\\"\\t\\n\\u0001"'
    values=fn(lib,"words",P,S)("héllö abc ß".encode())
    assert fn(lib,"dgn_strlist_len",I,P)(values)==3
    assert fn(lib,"dgn_strlist_get",S,P,I)(values,0).decode()=="héllö"
    assert returned(lib,"join2",[P],values)=="HÉLLÖ,ABC,SS,"
    fn(lib,"dgn_free_strlist",None,P)(values)
    lib=c.CDLL(str(build("tests/nl3.dgn","libmore","--lib")))
    assert fn(lib,"clamp",I,I,I,I)(28,-2,9)==9
    assert returned(lib,"b64",[S],b"hello")=="aGVsbG8="
    assert returned(lib,"rev",[S],"漢🙂a".encode())=="a🙂漢"
    assert returned(lib,"fmt",[I,D],3,2.75)=="n=3 f=2.75 ok=true"
    assert fn(lib,"fl",D,D)(3)==2.5
    assert fn(lib,"loop",I,I)(17)==18
    assert fn(lib,"notf",B,B)(1)==0
    bump=fn(lib,"bump",I)
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(lambda _:bump(),range(2000)))==list(range(1,2001))
    lib=c.CDLL(str(build("tests/abi.dgn","abi","--lib")))
    mix=fn(lib,"mixed",D,I,D,I,*([D]*8),*([I]*5))
    assert mix(*range(1,17))==136
    assert returned(lib,"chain",[S],"Aé中🙂B".encode())=="中🙂"
    scaled=fn(lib,"scaled",D,D,D)
    assert scaled(1.0,0.0)==0.0 and scaled(7.0,2.0)==3.5
    for mode in ("upper","lower"):
        mappings=[line.split(" ") for line in (root/("machine/"+mode+".txt")).read_text().split("\n") if line]
        text="".join(chr(int(u)) for u,_ in mappings)
        assert returned(lib,mode+"Text",[S],text.encode())=="".join(v for _,v in mappings)
    convert=fn(lib,"upperText",P,S)
    drop=fn(lib,"dgn_free_string",None,P)
    for i in range(55000):
        p=convert(f"éß{i}".encode())
        assert c.string_at(p).decode()==f"ÉSS{i}"
        drop(p)

def sqlite():
    path=build("tests/sqlite_use.dgn","db")
    assert "libsqlite3.so.0" in elf(path)[1]
    assert run(path)=="{ a: 1, b: x }\n{ a: 2, b: y }\n"
    rows,ok,err=run(compiler,root/"tests/sqltest.dgn").splitlines()
    assert json.loads(rows)==[dict(x=1,y="ok",z=.25),dict(x=hi,y="hé",z=-3.25)]
    assert ok=="True" and "closed" in err

def packages():
    assert run(compiler,root/"tests/packages.dgn")=="True 6\n1\nDragon 🙂\n"
    width,encoded=run(compiler,root/"tests/sketch.dgn").splitlines()
    assert width=="300"
    png=base64.b64decode(encoded,validate=True)
    assert png[:8]==b"\x89PNG\r\n\x1a\n"
    offset=8
    chunks={}
    while offset<len(png):
        length,name=struct.unpack_from(">I4s",png,offset)
        stop=offset+8+length
        assert zlib.crc32(png[offset+4:stop])==struct.unpack_from(">I",png,stop)[0]
        chunks[name]=png[offset+8:stop]
        offset=stop+4
    assert chunks[b"IEND"]==b"" and offset==len(png)
    assert struct.unpack_from(">II",chunks[b"IHDR"])==(64,32)
    bitmap=zlib.decompress(chunks[b"IDAT"])
    assert len(bitmap)==32*9 and len(set(bitmap))>2

def ui():
    main="examples/counter/lib/main.dgn"
    path=build(main,"counter.so","--app")
    assert elf(path)[1] <= {"libc.so.6","libm.so.6"}
    lib=c.CDLL(str(path))
    assert fn(lib,"dgn_app_init",S,S,S)(str(tmp).encode(),b'{"width":560}')==b""
    render=fn(lib,"dgn_app_render",S)
    event=fn(lib,"dgn_app_event",B,S)
    dirty=fn(lib,"dgn_app_is_dirty",B)
    media=fn(lib,"dgn_app_set_media",B,S)
    last=fn(lib,"dgn_app_last_error",S)
    def read(blob,num):
        frame=json.loads(blob)
        assert "error" not in frame,frame
        items=frame["root"]["content"]["body"]["children"]
        assert items[0]["text"]==f"Count {num}"
        return items[1]["onPressed"]
    for i in range(100):
        key=read(render(),i)
        assert not dirty() and event(key.encode()) and dirty()
    read(render(),100)
    assert fn(lib,"dgn_app_tick",I,I)(0)==-1
    assert json.loads(fn(lib,"dgn_app_platform_calls",S)())==[]
    assert not fn(lib,"dgn_app_platform_result",B,S,S)(b"missing",b"{}")
    assert not fn(lib,"dgn_app_back",B)()
    fn(lib,"dgn_app_lifecycle",B,S)(b"resumed")
    assert not media(b"{bad}") and b"JSON" in last()
    assert media(b'{"width":320}')
    read(render(),100)
    preview=build(main,"preview","--app","--test-main")
    lines=run(preview,data="render\nevent h1\nrender\n").splitlines()
    read(lines[0],0);read(lines[-1],1)
    desktop=tmp/"desktop"
    run(compiler,"build",root/"examples/counter","--platform","linux","-o",desktop)
    assert "libgtk-3.so.0" in elf(desktop)[1]
    initial,after=run(desktop,"--dump-frame","h1").splitlines()
    read(initial,0);read(after,1)

if __name__=="__main__":
    with TemporaryDirectory(prefix="dragon checks ") as folder:
        tmp=Path(folder)
        for test in (bootstrap,cli,language,loops,shared,sqlite,packages,ui):
            test()
            print("PASS",test.__name__,flush=True)
    print("All direct compiler checks passed.")
