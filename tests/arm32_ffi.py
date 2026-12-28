"""Native ABI regressions; optional real ARM32 Linux run, Android ELF cross-build.
The AVR instruction model exercises generated machine words, not a chip simulator.
"""
import ctypes, os, pathlib, shutil, struct, subprocess as sp, tempfile
root=pathlib.Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root))
dragon=root/'dragon'
def build(src,dest,target):
    sp.run([dragon,'-c',src,'--target',target,'-o',dest],env=dict(env,PATH=''),check=True,timeout=60)
def run(args,td):
    return sp.check_output(args,cwd=td,timeout=30)
def decode_hex(path):
    data=bytearray()
    for line in path.read_text().splitlines():
        assert line.startswith(':')
        row=bytes.fromhex(line[1:])
        assert sum(row)%256==0 and len(row)==row[0]+5
        if row[3]==1:
            assert row==bytes.fromhex('00000001ff')
            break
        assert row[3]==0 and int.from_bytes(row[1:3],'big')==len(data)
        data.extend(row[4:-1])
    return struct.unpack('<'+'H'*(len(data)//2),data)
def emulate(words, limit, inputs=None):
    r=[0]*32; io=[0]*512; stack=[]; pc=0; z=c=0; events=[]; cycles=0
    if inputs:
        for i,v in inputs.items(): io[i]=v
    def signed(a,n): return a-(1<<n) if a&(1<<(n-1)) else a
    for step in range(limit):
        w=words[pc]; pc+=1; cycles+=1
        if w==0x94f8: pass
        elif w&0xf000==0xe000: r[16+((w>>4)&15)]=(w&15)|((w>>4)&240)
        elif w&0xf800==0xb800:
            a=(w&15)|((w>>5)&48); io[a]=r[(w>>4)&31]
        elif w&0xf800==0xb000:
            a=(w&15)|((w>>5)&48); r[(w>>4)&31]=io[a]
        elif w in (0x9180,0x9380):
            a=words[pc]-32;pc+=1;cycles+=1
            if w==0x9180:r[24]=io[a]
            else:io[a]=r[24]
        elif w&0xff00 in (0x9800,0x9a00):
            a=(w>>3)&31; b=w&7; old=io[a]
            if w&0x0200: io[a]|=1<<b
            else: io[a]&=~(1<<b)
            if a==5 and io[a]!=old: events.append((cycles,bool(io[a]&32)))
            cycles+=1
        elif w&0xf000==0xc000: pc+=signed(w&4095,12); cycles+=1
        elif w&0xfc00 in (0xf000,0xf400):
            flag=(c,z)[w&7]
            take=flag if w&0x0400==0 else not flag
            if take: pc+=signed((w>>3)&127,7); cycles+=1
        elif w&0xff00==0x9700:
            d=24+2*((w>>4)&3); k=(w&15)|((w>>2)&48)
            v=(r[d]|r[d+1]<<8)-k; c=v<0; v&=65535; z=v==0
            r[d]=v&255; r[d+1]=v>>8; cycles+=1
        elif w&0xfe0f==0x920f: stack.append(r[(w>>4)&31]); cycles+=1
        elif w&0xfe0f==0x900f: r[(w>>4)&31]=stack.pop(); cycles+=1
        elif w&0xfc00 in (0x2c00,0x2000,0x2800,0x2400,0x1400,0x1800,0x0c00):
            op=w&0xfc00; d=(w>>4)&31; s=(w&15)|((w>>5)&16)
            a,b=r[d],r[s]
            v={0x2c00:b,0x2000:a&b,0x2800:a|b,0x2400:a^b,0x1400:a-b,0x1800:a-b,0x0c00:a+b}[op]
            if op!=0x2c00: z=v&255==0; c=v<0
            if op!=0x1400: r[d]=v&255
        elif w&0xfe0f in (0x9403,0x940a):
            d=(w>>4)&31; r[d]=(r[d]+(1 if w&15==3 else -1))&255; z=r[d]==0
        else: raise AssertionError((pc-1,hex(w)))
        if len(events)>=3: break
    return io,events
def main():
    with tempfile.TemporaryDirectory() as t:
        td=pathlib.Path(t)
        src=root/'tests/arm32_ffi/foreign.dgn'
        exe=td/'ffi'
        out=None
        build(src,exe,'linux-x64')
        if shutil.which('gcc'):
            sp.run(['gcc','-shared','-fPIC',root/'tests/arm32_ffi/foreign.c','-o',td/'libtestffi.so'],check=True)
            out=run([exe],td).decode()
            lines=out.splitlines()
            assert lines[0]=='255 -21 1000 1.25',out
            assert float(lines[1])==5000001294.0,out
            assert lines[2:]==['3.75','5000000004','-6 50001','arm ffi','True 127'],out
            print('PASS typed structs and mixed FFI signature against native C')
        else: print('SKIP native C fixture compiler unavailable')
        for target in ['linux-arm32','android-arm32']:
            dest=td/(target+'-ffi'); build(src,dest,target)
            b=dest.read_bytes()
            assert b[:5]==b'\x7fELF\x01' and struct.unpack_from('<H',b,18)[0]==40
            # ARMv7 BLX ip; float narrow/widen; base PCS trampoline frame.
            for opcode in (0xe12fff3c,0xe24dd070,0xeeb70bc0,0xeeb70ac0):
                assert struct.pack('<I',opcode) in b,(target,hex(opcode))
            p=td/(target+'-threads');build(root/'tests/threads.dgn',p,target)
            build(root/'tests/arm32_ffi/isolate.dgn',td/(target+'-isolate'),target)
            assert b'pthread_create\0' in p.read_bytes()
            print('PASS cross-build',target,'FFI and isolates')
        hostiso=td/'host-isolate';build(root/'tests/arm32_ffi/isolate.dgn',hostiso,'linux-x64')
        assert run([hostiso],td)==b'123 35 33023\nrejected\n'
        print('PASS independent zero to six argument integer isolates')
        for target in ('linux-x64','android-arm32'):
            stem=td/('isowork-'+target)
            sp.run([dragon,'--lib',root/'tests/arm32_ffi/library.dgn','--target',target,'-o',stem],check=True,env=dict(env,PATH=''))
            shared=td/('lib'+stem.name+'.so')
            if target=='linux-x64':
                lib=ctypes.CDLL(str(shared))
                lib.run_isolate.argtypes=[ctypes.c_int64,ctypes.c_int64]
                lib.run_isolate.restype=ctypes.c_int64
                for i in range(30): assert lib.run_isolate(i,17)==i*17
            else:
                assert shared.read_bytes()[:5]==b'\x7fELF\x01'
        print('PASS library isolate host ABI and Android ARM32 shared-library build')
        memsrc=td/'mem.dgn'
        memsrc.write_text("""import "mem"
var a=mem.alloc(8) var b=mem.alloc(8)
mem.write_byte(a,7,17)
mem.write_byte(b,0,42)
gc()
showln(mem.read_byte(a,7),mem.read_byte(b,0),mem.read_byte(a,8))
mem.write_byte(a,8,99)
showln(mem.read_byte(a,7),mem.read_byte("xy",1))
""")
        memexe=td/'memtest';build(memsrc,memexe,'linux-x64')
        assert run([memexe],td)==b'17 42 null\n17 121\n'
        print('PASS buffer capacity cache across buffer switches, GC and bounds')
        sysroot=os.environ.get('ARM32_SYSROOT','/usr/arm-linux-gnueabi')
        cc=shutil.which('arm-linux-gnueabi-gcc')
        if shutil.which('qemu-arm') and cc and os.path.isdir(sysroot):
            sp.run([cc,'-shared','-fPIC',root/'tests/arm32_ffi/foreign.c','-o',td/'libtestffi.so'],check=True)
            actual=run(['qemu-arm','-L',sysroot,td/'linux-arm32-ffi'],td).decode()
            if out is not None: assert actual==out,actual
            else: assert actual.splitlines()[-1]=="True 127",actual
            host=td/'threads';build(root/'tests/threads.dgn',host,'linux-x64')
            assert run(['qemu-arm','-L',sysroot,td/'linux-arm32-threads'],td)==run([host],td)
            assert run(['qemu-arm','-L',sysroot,td/'linux-arm32-isolate'],td)==run([hostiso],td)
            print('PASS ARM32 Linux FFI / thread execution')
        else: print('SKIP actual ARM32 execution: qemu-arm/cross C compiler/sysroot missing')
        blink=td/'blink.dgn'
        blink.write_text((root/'examples/avr/blink.dgn').read_text().replace('500','1'))
        dest=td/'blink.hex';build(blink,dest,'avr-atmega328p')
        io,ev=emulate(decode_hex(dest),60000)
        assert io[4]&32 and [b for _,b in ev]==[True,False,True],(io,ev)
        assert all(15990<=ev[i][0]-ev[i-1][0]<=16040 for i in (1,2)),ev
        build(root/'examples/avr/button.dgn',dest,'avr-uno')
        words=decode_hex(dest)
        for inp,on in [(0,True),(4,False)]:
            io,_=emulate(words,1000,{9:inp})
            assert bool(io[5]&32)==on and io[11]&4
        bad=td/'bad.dgn';bad.write_text('showln("unsupported")')
        assert sp.run([dragon,'-c',bad,'--target','avr-uno','-o',td/'bad.hex'],capture_output=True).returncode
        assert not (td/'bad.hex').exists()
        print('PASS AVR machine-code blink, timing model, input/pull-up, header constants and rejection')
if __name__=='__main__': main()
