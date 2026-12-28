"""Run import-free numeric exports directly on x64 or via the A64 instruction model.
This is an ABI/codegen test, not an operating-system simulator."""
import ctypes as c, mmap, os, platform, struct, subprocess, tempfile
from pathlib import Path
from arm_check import execute
root=Path(__file__).resolve().parents[1]
def u(b,p):return struct.unpack_from('<I',b,p)[0]
def q(b,p):return struct.unpack_from('<Q',b,p)[0]
def z(b,p):return b[p:b.index(0,p)].decode()
def apple(a,arm):
    assert a.startswith(b'!<arch>\n')
    b=a[68+int(a[56:66])+72:]
    assert u(b,0)==0xfeedfacf and u(b,4)==(0x100000c if arm else 0x1000007)
    assert q(b,136)==0 and u(b,164)==0
    code=b[u(b,152):u(b,152)+q(b,144)]
    names={}
    for j in range(u(b,380)):
        off=u(b,376)+j*16
        assert b[off+4]==15 and b[off+5]==1
        names[z(b,u(b,384)+u(b,off))[1:]]=q(b,off+8)
    assert all(0<=i<len(code) for i in names.values())
    return code,names
def elf(b,arm):
    assert b[:4]==b'\x7fELF' and u(b,16)>>16==(183 if arm else 62)
    tags={}
    for i in range(64,64+56*(u(b,56)&65535),56):
        if u(b,i)==2:
            for j in range(q(b,i+8),q(b,i+8)+q(b,i+32),16):
                tags[q(b,j)]=q(b,j+8)
    assert 1 not in tags and tags.get(8,0)==0
    names={}
    for i in range(1,u(b,tags[4]+4)):
        off=tags[6]+24*i
        names[z(b,tags[5]+u(b,off))]=q(b,off+8)
    return b,names
def check(target,tmp):
    arm='arm64' in target
    mach=target.startswith(('macos','ios'))
    subprocess.run([root/'dragon','--lib','--freestanding','--target',target,root/'examples/numeric.dgn','-o',tmp/target],env=dict(os.environ,PATH='',DRAGON_HOME=str(root)),check=True)
    path=tmp/('lib'+target+('.a' if mach else '.so'))
    code,names=(apple if mach else elf)(path.read_bytes(),arm)
    if not arm and not mach:lib=c.CDLL(str(path))
    if not arm and mach:
        # Map only the closed .text of this freshly compiled fixture, read/execute.
        text=tmp/(target+'.text')
        text.write_bytes(code)
        with text.open('rb') as f:
            view=mmap.mmap(f.fileno(),0,flags=mmap.MAP_PRIVATE,prot=mmap.PROT_READ|mmap.PROT_EXEC)
        api=c.pythonapi.PyObject_AsReadBuffer
        api.argtypes=[c.py_object,c.POINTER(c.c_void_p),c.POINTER(c.c_ssize_t)]
        base=c.c_void_p()
        assert api(view,c.byref(base),c.byref(c.c_ssize_t()))==0
    def call(name,*args):
        fp=name!='twice'
        if arm:
            return execute(code,names[name],floats=args)[1] if fp else execute(code,names[name],args)[0]
        ty=c.c_double if fp else c.c_int64
        sig=c.CFUNCTYPE(ty,*([ty]*len(args)))
        return sig(base.value+names[name] if mach else (name,lib))(*args)
    for n in [-2**63,-1,0,1,2**62,2**63-1]:
        assert call('twice',n)==c.c_int64(2*n).value
    for n in range(-8,9):
        assert call('hyp',3*n,4*n)==abs(n)*5
        assert call('lerp',n,n+4,.25)==n+1
        assert call('magnitude',n/2)==abs(n/2)
    if not arm and mach:view.close()
    print('PASS',target,'57 cases', 'A64 instruction model' if arm else 'host CPU, Mach-O text' if mach else 'host ELF loader')
if __name__=='__main__':
    if not __debug__: raise SystemExit('Run without -O')
    with tempfile.TemporaryDirectory() as d:
        for target in ['linux-x64','android-x64','macos-x64','ios-x86_64-sim','linux-arm64','android-arm64','ios-arm64','ios-arm64-sim','macos-arm64']:
            if 'arm64' not in target and platform.machine()!='x86_64':
                print('SKIP',target,'requires x86-64')
                continue
            check(target,Path(d))
