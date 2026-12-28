"""Emit all module maps, inspect foreign imports and call the native Linux exports."""
import ctypes as c, json, os, platform, struct, subprocess as sp, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH='',DRAGON_HOME=str(root),DRAGON_PACKAGES='')
names=json.loads((root/'tests/host_exports.json').read_text())
targets=['linux-x64','linux-arm64','linux-arm32','windows-x64','android-arm64','android-arm32','android-x64',
         'ios-arm64','ios-arm64-sim','ios-x86_64-sim','maccatalyst-arm64','maccatalyst-x64','macos-arm64','macos-x64']
host='linux-arm64' if platform.machine()=='aarch64' else 'linux-x64'
def check(target,mod):
    src=tmp/'probe.dgn'
    src.write_text(f'import "{mod}"\nfunc inspect(x: str) -> str {{return typeof({mod}[x])}}')
    dest=tmp/('mod_'+mod)
    p=sp.run([root/'dragon','--lib',src,'--target',target,'-o',dest],env=env,cwd=tmp,capture_output=True,timeout=30)
    assert p.returncode==0,(target,mod,p.stdout,p.stderr)
    win=target.startswith('windows')
    apple=target.startswith(('ios','macos','maccatalyst'))
    name=dest.name+'.dll' if win else 'lib'+dest.name+('.a' if apple else '.so')
    product=tmp/name
    data=product.read_bytes()
    assert b'inspect' in data
    for symbol in names[mod]:
        assert symbol.encode()+b'\0' in data,(target,mod,symbol)
    if win:
        assert data.startswith(b'MZ')
        u=lambda i:struct.unpack_from('<I',data,i)[0]
        def z(i):return data[i:data.index(0,i)].decode()
        t=u(272)
        imports={}
        while t and u(t):
            dll=z(u(t+12))
            q=u(t)
            imports[dll]=set()
            while u(q):
                imports[dll].add(z(u(q)+2))
                q+=8
            t+=20
        for dll,modules in [('libcrypto-3-x64.dll',[]),('libxml2.dll',[]),('zip.dll',[]),('zlib1.dll',[]),('winsqlite3.dll',['sqlite']),('WS2_32.dll',['net']),('libcurl.dll',[]),('winhttp.dll',['net']),('freetype.dll',[]),('libcairo-2.dll',[]),('libsndfile-1.dll',[])]:
            assert (dll in imports)==(mod in modules),(mod,dll,imports.keys())
        if mod=='thread':assert {'CreateThread','SleepConditionVariableSRW'}<=imports['KERNEL32.dll']
        assert not any(x.startswith(('pthread_','curl_','sf_','FT_','cairo_')) for x in imports['msvcrt.dll'])
    elif apple:
        assert data.startswith(b'!<arch>') and b'\xcf\xfa\xed\xfe' in data
        if mod=='hw':assert b'_memfd_create\0' not in data
        for gone in [b'_sf_open_virtual\0',b'_FT_Init_FreeType\0',b'_cairo_create\0',b'_gdk_pixbuf_loader_new\0']:assert gone not in data,(mod,gone)
        if mod=='thread':assert b'_pthread_create\0' in data
        for gone in [b'_EVP_Digest\0',b'_HMAC\0',b'_zip_open\0',b'_regcomp\0']:assert gone not in data,(mod,gone)
        if mod=='net':assert b'_accept4\0' not in data
    else:
        assert data[:4]==b'\x7fELF' and struct.unpack_from('<H',data,18)[0]==(183 if target.endswith('arm64') else 40 if target.endswith('arm32') else 62)
        if target.startswith('android'):
            assert b'.so.' not in data and b'__errno_location\0' not in data
            for dll,modules in [('libsqlite3.so',['sqlite']),('libcrypto.so',[]),('libxml2.so',[]),('libzip.so',[]),('libcurl.so',['net']),('libcairo.so',[])]:
                assert (dll.encode()+b'\0' in data)==(mod in modules),(mod,dll)
    if target==host:
        lib=c.CDLL(str(product))
        lib.inspect.argtypes=[c.c_char_p]
        lib.inspect.restype=c.c_void_p
        lib.dgn_free_string.argtypes=[c.c_void_p]
        lib.dgn_free_string.restype=None
        for symbol in names[mod]:
            result=lib.inspect(symbol.encode())
            assert result and c.string_at(result)==(b'number' if symbol.isupper() else b'function'),(mod,symbol)
            lib.dgn_free_string(result)
    product.unlink()
if not __debug__:raise SystemExit('Run without -O')
with tempfile.TemporaryDirectory() as td:
    tmp=Path(td)
    for target in targets:
        for m in names: check(target,m)
        print('PASS',target,len(names),'module maps,',sum(map(len,names.values())),'names', 'executed' if target==host else 'emitted only',flush=True)
