"""Bare-metal riscv64 (QEMU virt, no firmware): the closed integer subset, hw.* access, heap, serial input,
power-off status and ELF layout. Output of the integer programs must equal the native Linux build."""
import os, shutil, struct, subprocess as sp, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
env = dict(os.environ, DRAGON_HOME=str(root), PATH='/usr/bin:/bin')
qemu = shutil.which('qemu-system-riscv64')
def build(src, out):
    r = sp.run([dragon, '--baremetal', 'riscv64', str(src), '-o', str(out)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
def boot(elf, stdin=b'', timeout=20):
    p = sp.run([qemu, '-machine', 'virt', '-bios', 'none', '-nographic', '-m', '128M', '-no-reboot', '-monitor', 'none', '-kernel', str(elf)],
               input=stdin, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout.decode()
def main():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        # ELF layout: RISC-V machine, the loaded segment starts at 0x80000000 and has no ELF header in it.
        build(root / 'tests/riscv/text.dgn', t / 'x.elf')
        d = (t / 'x.elf').read_bytes()
        assert d[:4] == b'\x7fELF' and struct.unpack_from('<H', d, 18)[0] == 243 and struct.unpack_from('<H', d, 16)[0] == 2
        entry = struct.unpack_from('<Q', d, 24)[0]
        typ, flags, off, vaddr, paddr, filesz, memsz, align = struct.unpack_from('<IIQQQQQQ', d, 64)
        assert entry == 0x80000000 == vaddr == paddr and off == 1024 and filesz == len(d) - 1024, (hex(entry), hex(vaddr), off)
        print('PASS riscv64 ELF header and load address')
        if not qemu:
            print('SKIP riscv64 QEMU unavailable'); return
        for name in ('arith', 'loops', 'text'):
            want = sp.run([dragon, str(root / f'tests/riscv/{name}.dgn')], env=env, capture_output=True, text=True, timeout=60).stdout
            build(root / f'tests/riscv/{name}.dgn', t / f'{name}.elf')
            rc, got = boot(t / f'{name}.elf')
            assert rc == 0 and got == want, (name, rc, got, want)
            print('PASS riscv64 program', name, 'matches the native build')
        build(root / 'examples/heap_board.dgn', t / 'heap.elf')
        rc, got = boot(t / 'heap.elf')
        assert rc == 0 and got == '0 26677 0\r\n7 195 130 99 0\r\n0 0\r\n0\r\n0 0 0\r\n'.replace('\r\n', '\n'), got
        print('PASS riscv64 heap allocator')
        (t / 'p.dgn').write_text('''import "hw"
var p=0x80100000
hw.memset(p,65,32)
hw.poke8(p,66)
hw.memcpy(p+1,p,8)
hw.memcpy(p+10,p+1,4)
hw.memcpy(p+4,p+10,4)
hw.poke16(p+40,0xbeef)
hw.poke32(p+48,0xdeadbeef)
hw.poke64(p+56,-2)
hw.putc(68)
showln(hw.peek8(p+4),hw.peek8(p+5),hw.peek8(p+10))
showln(hw.peek16(p+40),hw.peek32(p+48),hw.peek64(p+56),hw.peek8(p+56))
var a=hw.ticks()
var i=0
while i<20000 {i=i+1}
if hw.ticks()>a {showln("clock runs")}
hw.halt(0)
''')
        build(t / 'p.dgn', t / 'p.elf')
        rc, got = boot(t / 'p.elf')
        assert rc == 0 and 'D66 65 66' in got and '48879 3735928559 -2 254' in got and 'clock runs' in got, got
        print('PASS riscv64 hw peek poke memcpy putc ticks')
        (t / 'h.dgn').write_text('import "hw"\nshowln("bye")\nhw.halt(7)\nshowln("not reached")\n')
        build(t / 'h.dgn', t / 'h.elf')
        rc, got = boot(t / 'h.elf')
        assert rc == 7 and got == 'bye\n', (rc, got)
        print('PASS riscv64 hw.halt status becomes the QEMU exit code')
        (t / 'k.dgn').write_text('import "hw"\nvar k=0-1\nwhile k<0 {k=hw.key()}\nshowln("key",k)\nhw.halt(0)\n')
        build(t / 'k.dgn', t / 'k.elf')
        rc, got = boot(t / 'k.elf', stdin=b'Q')
        assert rc == 0 and got == 'key 81\n', (rc, got)
        print('PASS riscv64 serial input')
main()
