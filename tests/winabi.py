"""Linux x64 ABI regression for the compiler's own five numeric DLL exports.
Uses libffi Win64 calls into the emitted read/execute text. No import emulation.
On Windows use ctypes.WinDLL with the DLLs built in the cross tests instead.
"""
import os, ctypes as c, struct, mmap, tempfile, subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH='',DRAGON_HOME=str(root))
P,I,F=c.c_void_p,c.c_int64,c.c_double
ffi=c.CDLL("libffi.so.8")
def ftype(name):return c.addressof(c.c_byte.in_dll(ffi,"ffi_type_"+name))
def invoke(addr,ret,types,*args):
    cif=c.create_string_buffer(256)
    kinds={I:ftype("sint64"),F:ftype("double")}
    signature=(P*len(types))(*(kinds[t] for t in types))
    values=[t(a) for t,a in zip(types,args)]
    argv=(P*len(values))(*(c.addressof(v) for v in values))
    assert ffi.ffi_prep_cif(cif,3,len(types),P(kinds[ret]),signature)==0
    result=ret()
    ffi.ffi_call(cif,P(addr),c.byref(result),argv)
    return result.value
def test(tmp):
    testdata=(root/'examples/numeric.dgn').read_text()+"""
func positional(a:int,b:int,c:int,d:int,e:int,f:int) -> int {
    return a + b*10 + c*100 + d*1000 + e*10000 + f*100000
}
"""
    src=tmp/'numbers.dgn'
    src.write_text(testdata)
    subprocess.run([root/'dragon','--lib','--freestanding','--target','windows-x64',src,'-o',tmp/'numbers'],env=env,check=True)
    buf=(tmp/'numbers.dll').read_bytes()
    u=lambda p:struct.unpack_from('<I',buf,p)[0]
    assert buf[:2]==b'MZ' and buf[128:132]==b'PE\0\0' and u(272)==0
    names={}
    d=u(264)
    for i in range(u(d+24)):
        p=u(u(d+32)+i*4)
        name=buf[p:buf.index(b'\0',p)].decode()
        ordinal=struct.unpack_from('<H',buf,u(d+36)+i*2)[0]
        names[name]=u(u(d+28)+ordinal*4)
    assert len(names)==6
    # Map just the tested read-only code from the newly generated file.
    start,size=u(404),u(400)
    assert start==4096 and size%4096==0 and u(428)==0x60000020
    libc=c.CDLL(None)
    libc.mmap.restype=P
    with open(tmp/'numbers.dll','rb') as f:
        text=libc.mmap(None,size,mmap.PROT_READ|mmap.PROT_EXEC,mmap.MAP_PRIVATE,f.fileno(),start)
    assert text and text!=P(-1).value
    def call(key,t,*args):
        assert start<=names[key]<start+size
        return invoke(text+names[key]-start,t,[t]*len(args),*args)
    try:
        for i in range(-2048,2049):assert call('twice',I,i)==2*i
        assert call('twice',I,2**63-1)==-2
        assert call('hyp',F,3,4)==5.0
        assert call('magnitude',F,-15.75)==15.75
        assert call('lerp',F,7.5,8.5,0.125)==7.625
        assert call('positional',I,1,2,3,4,5,6)==654321
    finally:assert libc.munmap(P(text),size)==0
    print("PASS generated PE DLL code through Win64 calling convention")
with tempfile.TemporaryDirectory() as d:test(Path(d))

# Exercise the compiler's *own* fixed UEFI example with an in-memory mock
# EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL. No physical devices are accessed.
def callback(f,arity):
    cif=c.create_string_buffer(256)
    args=(P*arity)(*[ftype("sint64")]*arity)
    assert ffi.ffi_prep_cif(cif,3,arity,P(ftype("sint64")),args)==0
    @c.CFUNCTYPE(None,P,P,c.POINTER(P),P)
    def call(_,result,argv,ctx):
        try:
            val=f(*(I.from_address(argv[i]).value for i in range(arity)))
            I.from_address(result).value=val or 0
        except BaseException as err:
            print("error in mock",err,flush=True)
            os.abort()
    code=P()
    ffi.ffi_closure_alloc.restype=P
    slot=ffi.ffi_closure_alloc(256,c.byref(code))
    assert slot and ffi.ffi_prep_closure_loc(P(slot),cif,call,None,code)==0
    keep.append((slot,cif,args,call))
    return code.value
def sections(path):
    with path.open('rb') as f:
        im=mmap.mmap(f.fileno(),0,flags=mmap.MAP_PRIVATE,prot=mmap.PROT_READ|mmap.PROT_WRITE)
    base=c.addressof(c.c_char.from_buffer(im))
    start,size=struct.unpack_from('<II',im,400)
    assert size==4096
    assert c.CDLL(None).mprotect(P(base+size),start,mmap.PROT_READ|mmap.PROT_EXEC)==0
    return im,base
keep=[]
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'boot.efi'
    subprocess.run([root/'dragon','--baremetal','x86_64-uefi',root/'examples/int.dgn','-o',path],env=env,check=True)
    im,base=sections(path)
    entry=base+struct.unpack_from('<I',im,168)[0]
    chars=[]
    def append(_,p):
        while c.c_uint16.from_address(p).value:
            chars.append(chr(c.c_uint16.from_address(p).value))
            p+=2
        return 0
    con=(I*2)(0,callback(append,2))
    table=(I*16)()
    table[8]=c.addressof(con)
    assert invoke(entry,I,[I,I],0,c.addressof(table))==0
    assert ''.join(chars)=="Dragon ✓ 610 5040 505346 -5 0 -9223372036854775808\r\n",chars
    im.close()
    print("PASS generated x64 UEFI entry, console callback and return")
    data=c.create_string_buffer(32)
    probe=Path(d)/'memory.dgn'
    probe.write_text('import "hw"\nvar p='+str(c.addressof(data))+'''
hw.memset(p,65,16)
hw.poke8(p,66)
hw.memcpy(p+1,p,8)
hw.memcpy(p+10,p+1,4)
hw.memcpy(p+4,p+10,4)
hw.memset(p,90,0)
hw.memcpy(p,p+4,-1)
hw.putc(hw.peek8(p+4))
showln(hw.ports())
''')
    subprocess.run([root/'dragon','--baremetal','x86_64-uefi',probe,'-o',path],env=env,check=True)
    im,base=sections(path)
    chars.clear()
    assert invoke(base+struct.unpack_from('<I',im,168)[0],I,[I,I],0,c.addressof(table))==0
    assert data.raw==b'BBAABAAAAABAAAAA'+bytes(16),data.raw
    assert ''.join(chars)=='B0\r\n',chars
    im.close()
    print('PASS UEFI memory fill, overlapping copies, empty ranges and character output')

    subprocess.run([root/'dragon','--baremetal','x86_64-uefi',root/'examples/heap_board.dgn','-o',path],env=env,check=True)
    im,base=sections(path)
    chars.clear()
    assert invoke(base+struct.unpack_from('<I',im,168)[0],I,[I,I],0,c.addressof(table))==0
    assert ''.join(chars)=='0 26677 0\r\n7 195 130 99 0\r\n0 0\r\n0\r\n0 0 0\r\n',chars
    im.close()
    print('PASS UEFI heap alignment, zeroing, checksum, release and reuse')

# Test the actual Dragon app under its Win64 ABI using POSIX equivalents
# of the small set of CRT calls required by this fixture. These mocks do
# not test the Windows loader, desktop or locking.
import json
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'counter.dll'
    subprocess.run([root/'dragon','--target','windows-x64','--app',root/'examples/counter/lib/main.dgn','-o',path],env=env,check=True)
    im,base=sections(path)
    u=lambda offset:struct.unpack_from('<I',im,offset)[0]
    z=lambda offset:im[offset:im.find(b'\0',offset)].decode()
    libc=c.CDLL(None)
    def crt(name):
        if name in ('AcquireSRWLockExclusive','ReleaseSRWLockExclusive'):return callback(lambda _:0,1)
        if name=='GetSystemTimeAsFileTime':
            def settime(addr):I.from_address(addr).value=116444737000000000
            return callback(settime,1)
        if name=='_snprintf':
            def fmt(p,sz,s,v):
                val=F.from_buffer_copy(I(v)) if c.string_at(s).endswith(b'g') else I(v)
                return libc.snprintf(P(p),I(sz),P(s),val)
            return callback(fmt,4)
        if name=='abort' or name=='exit':
            return callback(lambda:os.abort(),0)
        name={'_errno':'__errno_location','_strtoi64':'strtoll'}.get(name,name)
        if name in ('floor','fmod','round','sin','pow','strtod'):
            size=2 if name in ('fmod','pow','strtod') else 1
            cif=c.create_string_buffer(256)
            args=(P*size)(*[ftype('pointer' if name=='strtod' else 'double')]*size)
            assert ffi.ffi_prep_cif(cif,3,size,P(ftype("double")),args)==0
            func=getattr(libc,name)
            func.restype=F
            @c.CFUNCTYPE(None,P,P,c.POINTER(P),P)
            def read(_,result,argv,ctx):
                kind=P if name=='strtod' else F
                F.from_address(result).value=func(*(kind.from_address(argv[i]) for i in range(size)))
            code=P()
            slot=ffi.ffi_closure_alloc(256,c.byref(code))
            assert slot and ffi.ffi_prep_closure_loc(P(slot),cif,read,None,code)==0
            keep.append((slot,cif,args,read))
            return code.value
        n={'strchr':2,'memset':3,'calloc':2,'realloc':2,'fclose':1,'fopen':2,'fread':4,'free':1,'fseek':3,'ftell':1,'fwrite':4,'memcpy':3,'memmove':3,'printf':2,'putchar':1,'rewind':1,'strcmp':2,'strcspn':2,'strspn':2,'strlen':1,'strncmp':3,'strstr':2,'__errno_location':0,'strtoll':3}[name]
        func=getattr(libc,name)
        func.restype=I
        return callback(lambda *v:func(*map(I,v)),n)
    table=u(272)
    while table and u(table):
        names,iat=u(table),u(table+16)
        while u(names):
            struct.pack_into('<Q',im,iat,crt(z(u(names)+2)))
            names+=8;iat+=8
        table+=20
    directory=u(264)
    entry={z(u(u(directory+32)+4*i)):base+u(u(directory+28)+4*i) for i in range(u(directory+24))}
    def call(name,*args):
        vals=[c.create_string_buffer(arg) for arg in args]
        return invoke(entry['dgn_app_'+name],I,[I]*len(args),*[c.addressof(v) for v in vals])
    assert not c.string_at(call('init',b'.',b'{}'))
    for count in range(4):
        frame=json.loads(c.string_at(call('render')))
        items=frame['root']['content']['body']['children']
        assert items[0]['text']==f'Count {count}'
        assert call('event',items[1]['onPressed'].encode())==1
    assert not call('set_media',b'{bad}')
    assert b'JSON' in c.string_at(call('last_error'))
    assert invoke(base+u(168),I,[I,I,I],base,0,0)==1
    im.close()
    print('PASS generated Windows UI DLL with mocked system calls')

# Independently exercise creation and the event loop of the self-contained
# Win32 UI executable. Only the fixed counter example is run. The child
# returns its result through the mocked CRT exit routine.
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'desktop.exe'
    subprocess.run([root/'dragon','--target','windows-x64','--desktop',root/'examples/counter/lib/main.dgn','-o',path],env=env,check=True)
    pid=os.fork()
    if pid==0:
        im,base=sections(path)
        state={'callback':None,'captions':[],'step':0}
        def utf16(addr):
            size=0
            while c.c_uint16.from_address(addr+size).value:size+=2
            return c.string_at(addr,size).decode('utf16')
        def record(wc):
            state['callback']=I.from_address(wc+8).value
            return 1
        def window(style,cls,title,flags,x,y,w,h,parent,key,inst,ctx):
            if parent:
                state['captions'].append((utf16(cls),utf16(title),key))
                return 40+key
            return 9
        def message(*args):
            state['step']+=1
            return int(state['step']==1)
        def send(*args):
            return invoke(state['callback'],I,[I]*4,9,273,2,42)
        def quitapp(code):
            checked=[('STATIC','Count 0',1),('BUTTON','Add',2),('STATIC','Count 1',1),('BUTTON','Add',2)]
            ok=state['captions']==checked and code==0
            if not ok:print(state,flush=True)
            os._exit(0 if ok else 2)
        def rect(hwnd,p):
            I.from_address(p+8).value=800+(600<<32)
            return 1
        def cwd(p,n):
            c.memmove(p,b'.\0',2)
            return p
        def mock(name):
            funcs={'exit':(quitapp,1),'RegisterClassW':(record,1),'CreateWindowExW':(window,12),
                   'GetMessageW':(message,4),'DispatchMessageW':(send,1),'GetClientRect':(rect,2),'_getcwd':(cwd,2)}
            noop={'GetStockObject':1,'GetModuleHandleW':1,'LoadCursorW':2,'SetTimer':4,
                  'DestroyWindow':1,'SendMessageW':4,'DefWindowProcW':4,'PostQuitMessage':1,'EnableWindow':2,
                  'TranslateMessage':1,'ShowWindow':2,'SetWindowTextW':2,'__getmainargs':5}
            if name in funcs:return callback(*funcs[name])
            if name in noop:return callback(lambda *args:1,noop[name])
            return crt(name)
        table=u(272)
        while table and u(table):
            names,iat=u(table),u(table+16)
            while u(names):
                struct.pack_into('<Q',im,iat,mock(z(u(names)+2)))
                names+=8;iat+=8
            table+=20
        invoke(base+u(168),I,[])
        os._exit(3)
    assert os.waitpid(pid,0)[1]==0
    print('PASS standalone Win32 UI callback, native control creation and click with mocked USER32')
for slot,*_ in keep:ffi.ffi_closure_free(P(slot))
