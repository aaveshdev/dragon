"""Compile freestanding serial probes and boot them when system QEMU is installed."""
import struct, os, shutil, subprocess as sp, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH='',DRAGON_HOME=str(root))
with tempfile.TemporaryDirectory() as td:
    tmp=Path(td)
    for arch,addr,opts in [('x86_64',0x2000000,['-machine','pc']),('aarch64',0x42000000,['-machine','virt','-cpu','cortex-a57'])]:
        src=tmp/'probe.dgn'
        out=tmp/'kernel.elf'
        sp.run([root/'dragon','--baremetal',arch,root/'examples/heap_board.dgn','-o',out],check=True,env=env)
        data=out.read_bytes()
        headers=list(struct.iter_unpack('<IIQQQQQQ',data[64:64+56*int.from_bytes(data[56:58],'little')]))
        assert any(t==1 and flags==6 and v%4096==0 and length==0 and size==262144
                   for t,flags,off,v,pa,length,size,align in headers),headers
        print('PASS',arch,'writable heap BSS')
        src.write_text('import "hw"\nvar p='+str(addr)+'''
hw.memset(p,65,32)
hw.poke8(p,66)
hw.memcpy(p+1,p,8)
hw.memcpy(p+10,p+1,4)
hw.memcpy(p+4,p+10,4)
hw.putc(68)
showln(hw.peek8(p+4),hw.peek8(p+5),hw.peek8(p+10))
hw.halt(0)
''')
        sp.run([root/'dragon','--baremetal',arch,src,'-o',out],check=True,env=env)
        assert out.read_bytes()[:4]==b'\x7fELF'
        print('PASS',arch,'serial probe generation')
        emulator=shutil.which('qemu-system-'+arch)
        if not emulator:
            print('SKIP',arch,'system QEMU unavailable')
            continue
        with sp.Popen([emulator,*opts,'-display','none','-monitor','none','-serial','stdio',
                       '-no-reboot','-m','128M','-kernel',out],stdout=sp.PIPE,stderr=sp.STDOUT) as p:
            try: data=p.communicate(timeout=4)[0]
            except sp.TimeoutExpired:
                p.kill()
                data=p.communicate()[0]
        assert b'D66 65 66' in data,data[-512:]
        print('PASS',arch,'QEMU serial output')
    src.write_text('import "hw"\nvar a=hw.inb(0x3fd)\nhw.outb(0x3f8,a)\n')
    sp.run([root/'dragon','--baremetal','x86_64',src,'-o',out],check=True,env=env)
    assert b'\x89\xfa\x31\xc0\xec' in out.read_bytes()
    assert b'\x89\xfa\x89\xf0\xee' in out.read_bytes()
    print('PASS x86 port I/O encodings')
