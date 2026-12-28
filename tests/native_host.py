"""Run on actual Linux x64/ARM64 or Windows x64 with outputs from the cross build."""
from pathlib import Path
import os, ctypes as c, json, sys, subprocess
if not __debug__:raise SystemExit('Run without -O')
base=Path(sys.argv[1]).resolve()
win=os.name=='nt'
I,D,S,B,P=c.c_int64,c.c_double,c.c_char_p,c.c_int,c.c_void_p
def load(key):
    dll=base/(key+'.dll' if win else 'lib'+key+'.so')
    return c.CDLL(str(dll))
def fn(lib,name,ret,*types):
    f=getattr(lib,name)
    f.argtypes=types
    f.restype=ret
    return f
exe=base/('numbers.exe' if win else 'numbers')
result=subprocess.check_output([str(exe)],timeout=10)
assert result.decode().splitlines()==['Dragon ✓ 610 5040 505346 -5 0 -9223372036854775808']
abi=load('sample')
assert fn(abi,'hyp',D,D,D)(3,4)==5
assert fn(abi,'fib',I,I)(12)==144
assert fn(abi,'add',I,I,I)(2**63-1,1)==-2**63
greet=fn(abi,'greet',P,S)
release=fn(abi,'dgn_free_string',None,P)
for s in ('','Dragon','नमस्ते 🌍','é🙂'):
    ptr=greet(s.encode())
    assert ptr
    try:assert c.string_at(ptr).decode()=='hi '+s+'!'
    finally:release(ptr)
ui=load('counter')
assert fn(ui,'dgn_app_init',S,S,S)(str(base).encode(),b'{}')==b''
render=fn(ui,'dgn_app_render',S)
event=fn(ui,'dgn_app_event',B,S)
for i in range(200):
    items=json.loads(render())['root']['content']['body']['children']
    assert items[0]['text']==f'Count {i}'
    assert event(items[1]['onPressed'].encode())==1
assert not fn(ui,'dgn_app_set_media',B,S)(b'{bad}')
assert b'JSON' in fn(ui,'dgn_app_last_error',S)()
print('PASS native console, library, UTF-8 ownership, 200 UI events and error recovery')
