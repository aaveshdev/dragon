"""Exercise the emitted JNI ABI with a local JVM. No Java compiler or headers."""
import ctypes as c
import json, os, tempfile, subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
P,I,D=c.c_void_p,c.c_int64,c.c_double
env=dict(os.environ,PATH="",DRAGON_HOME=str(root))
java=Path(os.getenv('JAVA_HOME','/usr/lib/jvm/default-java'))
jvm=c.CDLL(str(java/'lib/server/libjvm.so'))
class Init(c.Structure):
    _fields_=[("version",c.c_int),("nOptions",c.c_int),("options",P),("ignore",c.c_byte)]
vm=P()
e=P()
assert jvm.JNI_CreateJavaVM(c.byref(vm),c.byref(e),c.byref(Init(0x10008,0,None,0)))==0
def invoke(table,n,ret,*args):
    slot=c.cast(table,c.POINTER(c.POINTER(P)))[0][n]
    return c.CFUNCTYPE(ret,P,*[type(a) for a in args])(slot)(table,*args)
def string(s):
    b=s.encode('utf-16-le')
    return P(invoke(e,163,P,c.c_char_p(b),c.c_int(len(b)//2)))
def text(ptr):
    assert ptr
    n=invoke(e,164,c.c_int,P(ptr))
    data=invoke(e,165,P,P(ptr),P())
    try:return c.string_at(data,n*2).decode('utf-16-le')
    finally:invoke(e,166,None,P(ptr),P(data))
def build(path,out,mode):
    subprocess.run([root/'dragon',mode,root/path,'-o',tmp/out,'--jni-class','Native','--jni-package','org.demo'],check=True,env=env)
    return c.CDLL(str(tmp/('lib'+out+'.so' if mode=='--lib' else out)))
def call(lib,name,ret,*args):
    func=getattr(lib,'Java_org_demo_Native_'+name)
    func.argtypes=[P,P]+[type(a) for a in args]
    func.restype=ret
    return func(e,None,*args)
with tempfile.TemporaryDirectory() as d:
    tmp=Path(d)
    lib=build('tests/nl2.dgn','jni','--lib')
    for s in ['','Dragon','aé中🙂','🌈🌍 नमस्ते مرحبا','a'*50000,''.join(map(chr,range(32,127))), 'line\n\t\r\x01', 'ASCII'*5000+'🙂']:
        assert text(call(lib,'greet',P,string(s)))=='hi '+s+'!'
    assert call(lib,'add',I,I(2**63-1),I(1))==-2**63
    assert call(lib,'hyp',D,D(3),D(4))==5.0
    assert call(lib,'isbig',c.c_uint8,I(101))==1
    words=P(call(lib,'words',P,string('नमस्ते é 🙂')))
    assert invoke(e,171,c.c_int,words)==3
    assert text(call(lib,'join2',P,words))=='नमस्ते,É,🙂,'
    ui=build('examples/counter/lib/main.dgn','ui.so','--app')
    assert text(call(ui,'init',P,string(''),string(d),string('{}')))==''
    for i in range(25):
        frame=json.loads(text(call(ui,'render',P)))
        items=frame['root']['content']['body']['children']
        assert items[0]['text']==f'Count {i}'
        assert call(ui,'event',c.c_uint8,string(items[1]['onPressed']))==1
    assert text(call(ui,'platformCalls',P))=='[]'
    assert invoke(e,228,c.c_uint8)==0
    broken=tmp/'broken.dgn'
    broken.write_text((root/'examples/counter/lib/main.dgn').read_text()+'\nraise "start-up failed on purpose"\n')
    bad=build(str(broken),'broken.so','--app')
    message=text(call(bad,'init',P,string(''),string(d),string('{}')))
    assert 'start-up failed on purpose' in message,message
    print('PASS JNI integers, doubles, strings, String[] and live UI events on the JVM')
assert invoke(vm,3,c.c_int)==0
