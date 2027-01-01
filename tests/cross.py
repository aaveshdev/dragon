"""Container and behavior tests for the direct cross compiler. Python stdlib only."""
import json, os, plistlib, subprocess, struct, tempfile
from pathlib import Path
from arm_check import execute
root=Path(__file__).resolve().parents[1]
compiler=root/'dragon'
env=dict(os.environ,PATH=os.environ.get('DRAGON_TEST_PATH',''),DRAGON_HOME=str(root),DRAGON_CC='/missing',CC='/missing',
         DRAGON_RUNTIME='/missing',DRAGON_PACKAGES='')
if not __debug__:raise SystemExit("Run without -O")
def run(*args,want=0,cwd=None):
    p=subprocess.run(args,env=env,cwd=cwd or tmp,timeout=50,capture_output=True,text=True)
    assert p.returncode==want,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout
def compile(src,name,*opts):
    out=tmp/name
    run(compiler,'-c',root/src,'-o',out,*opts)
    return out.read_bytes()
def u(b,i):return struct.unpack_from('<I',b,i)[0]
def q(b,i):return struct.unpack_from('<Q',b,i)[0]
def z(b,i):return b[i:b.index(0,i)].decode()
def elf(b,machine,android=False):
    assert b[:6]==b'\x7fELF\x02\x01' and u(b,16)>>16==machine
    tags={};libs=[];ex={};undef=set()
    for i in range(64,64+56*(u(b,56)&65535),56):
        kind=u(b,i);off=q(b,i+8);size=q(b,i+32)
        assert off+size<=len(b)
        if kind==1:
            assert (u(b,i+4)&3)!=3
            if android:assert q(b,i+48)==16384 and off%16384==0
        if kind==2:
            for j in range(off,off+size,16):
                if q(b,j)==1:libs.append(q(b,j+8))
                tags[q(b,j)]=q(b,j+8)
    if tags:
        total=u(b,tags[4]+4)
        for j in range(1,total):
            addr=tags[6]+j*24
            name=z(b,tags[5]+u(b,addr))
            if q(b,addr+8):ex[name]=q(b,addr+8)
            else:undef.add(name)
        if android:
            assert {z(b,tags[5]+v) for v in libs} <= {'libc.so','libm.so','libdl.so'}
            assert z(b,tags[5]+tags[14])=='libdragon_lib.so'
            assert '__errno_location' not in undef
        for i in range(tags[7],tags[7]+tags[8],24):
            assert u(b,i+8)==(1025 if machine==183 else 6)
            assert 0<u(b,i+12)<total and q(b,i)+8<=len(b)
    return ex
def pe(b,cpu=0x8664,sub=3):
    assert b[:2]==b'MZ' and u(b,60)==128 and b[128:132]==b'PE\0\0'
    assert u(b,132)&65535==cpu and u(b,152)&65535==0x20b
    assert u(b,220)&65535==sub and u(b,208)==len(b)
    assert 4096<=u(b,168)<4096+u(b,156)
    for i in [392,432,472]:
        flags=u(b,i+36)
        assert flags&0xa0000000!=0xa0000000
        assert u(b,i+12)==u(b,i+20) and u(b,i+16)+u(b,i+20)<=len(b)
    names=set()
    t=u(b,272)
    while t and u(b,t):
        assert z(b,u(b,t+12)) in {'KERNEL32.dll','msvcrt.dll','ucrtbase.dll','ADVAPI32.dll','winsqlite3.dll','GDI32.dll','USER32.dll'}
        slot=u(b,t)
        while q(b,slot):
            name=z(b,q(b,slot)+2)
            assert '.so' not in name and not name.startswith('pthread')
            names.add(name);slot+=8
        t+=20
    # msvcrt.dll of Windows on ARM does not have these
    assert cpu!=0xaa64 or not names & {'_getpid','_setjmp','longjmp'},names
    d=u(b,264)
    return names,({z(b,u(b,u(b,d+32)+i*4)) for i in range(u(b,d+24))} if d else set())
def apple(b,cpu,platform):
    assert b.startswith(b"!<arch>\n") and b[68:77]==b'__.SYMDEF'
    next_header=68+int(b[56:66])
    assert b[next_header+60:next_header+68]==b'dragon.o'
    count=u(b,80)//8
    for j in range(count):assert u(b,88+8*j)==next_header
    obj=b[next_header+72:]
    assert u(obj,0)==0xfeedfacf and u(obj,4)==cpu and u(obj,12)==1
    assert u(obj,352)==platform and u(obj,16)==4
    assert u(obj,392)==11 and u(obj,368)==2
    n=u(obj,380);pub=set()
    for i in range(n):
        off=u(obj,376)+i*16
        name=z(obj,u(obj,384)+u(obj,off))
        if obj[off+4]==15:
            assert q(obj,off+8)<q(obj,144)
            pub.add(name[1:])
    assert len(pub)==count
    pos=u(obj,160);end=pos+u(obj,164)*8
    last=2**32
    while pos<end:
        addr=u(obj,pos);ref=u(obj,pos+4)
        assert addr<last and addr<q(obj,144) and (ref & 0xffffff)<n
        assert ref>>24 in ({0x2d,0x3d,0x4c} if cpu==0x100000c else {0x1d,0x2d})
        last=addr;pos+=8
    return pub
def universal(b):
    assert struct.unpack_from('>II',b)==(0xcafebabe,2)
    end=48
    symbols=[]
    for i,cpu in enumerate([0x100000c,0x1000007]):
        c,sub,off,size,align=struct.unpack_from('>5I',b,8+20*i)
        assert c==cpu and sub==i*3 and align==12
        assert off==(end+4095)&-4096 and not any(b[end:off])
        end=off+size
        symbols.append(apple(b[off:end],cpu,7))
    assert end==len(b) and symbols[0]==symbols[1]
    return symbols[0]

def arm():
    b=compile('examples/int.dgn','arm','--target','linux-arm64','--freestanding')
    assert not elf(b,183)
    assert execute(b,q(b,24))=='Dragon ✓ 610 5040 505346 -5 0 -9223372036854775808\n'
    out=compile('examples/numeric.dgn','libnumbers.so','--target','linux-arm64','--freestanding','--lib')
    sy=elf(out,183)
    assert execute(out,sy['twice'],[2**63-1])[0]==-2
    assert execute(out,sy['hyp'],floats=[3,4])[1]==5.0
    assert execute(out,sy['magnitude'],floats=[-1.5])[1]==1.5
    assert execute(out,sy['lerp'],floats=[3.5,5.5,.25])[1]==4.0
    out=compile('tests/induction.dgn','libloops.so','--target','linux-arm64','--freestanding','--lib')
    sy=elf(out,183)
    assert execute(out,sy['sumFrom'],[-20,51,99])[0]==sum(range(-20,51))+99
    assert execute(out,sy['bitmix'],[-8,65])[0]==((-8<<1)^(-8>>1))
    for target in ['tests/threads.dgn','tests/ffi.dgn','tests/float.dgn','tests/closure.dgn','tests/features.dgn']:
        elf(compile(target,'program','--target','linux-arm64'),183)
    run(compiler,'--target','linux-arm64','--rebuild','-o',tmp/'seed')
    elf((tmp/'seed').read_bytes(),183)
    print('PASS ARM64 scalar instruction checks, dynamic program and compiler ELF structures')
def boot():
    path=tmp/'board.dgn'
    path.write_text('import "hw"\nvar p=0x40000000\nhw.poke32(p,23)\nshowln(hw.peek32(p))')
    for target,cpu in [('x86_64',62),('aarch64',183)]:
        b=compile(path,target,'--baremetal',target)
        assert not elf(b,cpu) and u(b,16)&65535==2
        if cpu==62:
            assert u(b,524)==0x6e6558 and u(b,528)==q(b,24)
            assert sum(struct.unpack_from('<4I',b,544))%2**32==0
        else:assert q(b,24)==0x40080400
        b=compile('examples/int.dgn','app.efi','--baremetal',target+'-uefi')
        assert pe(b,0xaa64 if cpu==183 else 0x8664,10)==(set(),set())
    assert pe(compile('examples/int.dgn','scalar.exe','--target','windows-x64','--freestanding'))[0]=={'GetStdHandle','WriteFile','ExitProcess'}
    assert '__getmainargs' in pe(compile('tests/closure.dgn','app.exe','--target','windows-x64'))[0]
    print('PASS ELF physical entry/header, UEFI and Windows console structures')
def platforms():
    for target in ['windows','ios','android']:
        # `init` writes the project and its libraries without running Gradle or dotnet
        run(compiler,target,'init','-o',tmp/target,cwd=root/'examples/counter')
    expected={'dgn_app_'+k for k in 'init render event is_dirty tick platform_calls platform_result back set_media lifecycle last_error'.split()}
    assert pe((tmp/'windows/Native/dragon_lib.dll').read_bytes())[1]==expected
    imports,_=pe((tmp/'windows/DragonBasic.exe').read_bytes(),sub=2)
    assert {'GetMessageW','RegisterClassW','CreateWindowExW','DispatchMessageW'}<=imports
    for arch,cpu in [('x86_64',62),('arm64-v8a',183)]:
        b=(tmp/'android/app/src/main/jniLibs'/arch/'libdragon_lib.so').read_bytes()
        sy=elf(b,cpu,True)
        assert expected<=set(sy)
        assert len([k for k in sy if k.startswith('Java_org_dragonlang_runtime_DragonNative_')])==11
    fw=tmp/'ios/Native/dragon_lib.xcframework'
    desc=plistlib.loads((fw/'Info.plist').read_bytes())['AvailableLibraries']
    assert len(desc)==2
    for lib in desc:
        arch=fw/lib['LibraryIdentifier']
        b=(arch/lib['LibraryPath']).read_bytes()
        sim='SupportedPlatformVariant' in lib
        assert lib['SupportedArchitectures']==(['arm64','x86_64'] if sim else ['arm64'])
        assert (universal(b) if sim else apple(b,0x100000c,2))==expected
        assert (arch/'Headers/dragon_lib.h').read_bytes()==(root/'app/app_header.h').read_bytes()
    for platform in ['ios','windows','android']:
        for file in (tmp/platform).rglob('*'):
            if file.is_file():assert b'__DRAGON_' not in file.read_bytes(),file
    for target,cpu,osid in [('ios-x86_64-sim',0x1000007,7),('macos-arm64',0x100000c,1),('macos-x64',0x1000007,1)]:
        assert 'hyp' in apple(compile('tests/nl2.dgn','libmylib.a','--lib','--target',target),cpu,osid)
    src=root/'tests/nl2.dgn'
    run(compiler,'--lib','--target','ios-all','--xcframework',src,'-o',tmp/'demo.xcframework')
    fw=tmp/'demo.xcframework'
    for lib in plistlib.loads((fw/'Info.plist').read_bytes())['AvailableLibraries']:
        folder=fw/lib['LibraryIdentifier']
        b=(folder/lib['LibraryPath']).read_bytes()
        assert 'hyp' in (universal(b) if 'SupportedPlatformVariant' in lib else apple(b,0x100000c,2))
        assert 'hyp' in (folder/'Headers/demo.h').read_text()
    run(compiler,'--lib','--target','android-all','--jni-package','org.test','--jni-class','Native',src,'-o',tmp/'dragon_lib')
    for arch,cpu in [('x86_64',62),('arm64-v8a',183)]:
        sy=elf((tmp/'jniLibs'/arch/'libdragon_lib.so').read_bytes(),cpu,True)
        assert {'hyp','Java_org_test_Native_hyp'}<=set(sy)
    run(compiler,'--target','android-all',src,want=1)
    run(compiler,'--lib','--target','android-all','--xcframework',src,want=1)
    print('PASS universal simulator archive and dual Android JNI libraries')
    assert 'greet' in pe(compile('tests/nl2.dgn','lib.dll','--lib','--target','windows-x64'))[1]
    print('PASS WPF, Compose, SwiftUI project contents, exports and Mach-O relocations')
def workers():
    expected='Hello Dragon 42 Hello Dragon\n10201 [1, 4, 9, 16, 25, 36]\n[Hello a, Hello b, Hello c]\n99 124750 500 []\ncaught\n7 7 [val]\n'
    compile('tests/threads.dgn','threads')
    for _ in range(10):assert run(tmp/'threads')==expected
    compile('tests/worker_gc.dgn','stress')
    assert run(tmp/'stress')=='[持久, 0]\n[持久, 1]\n[持久, 2]\n[持久, 3]\n128 81856 17087\n'
    # ffi.dgn loads libm.so.6 and libc.so.6, which only Linux has
    if os.uname().sysname=='Linux':assert run(compiler,root/'tests/ffi.dgn')=='256 3.5\n6 agon 42\nforeign signature missing or argument count mismatch\n'
    print('PASS POSIX workers, waiting GC roots, exceptions and typed FFI')
with tempfile.TemporaryDirectory(prefix='dragon cross ') as folder:
    tmp=Path(folder)
    arm();boot();platforms();workers()
