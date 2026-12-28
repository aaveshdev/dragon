"""Direct embedded regressions: no external compiler required.
ELF object fixtures authored as words, no claim of hardware execution."""
import pathlib, tempfile, struct, subprocess, os
from arm32_ffi import decode_hex,emulate
root=pathlib.Path(__file__).resolve().parents[1]
D=pathlib.Path(os.environ.get('DRAGON_TEST_COMPILER',root/'dragon'))
def call(src,output,target,extra=(),ok=True):
    p=subprocess.run([D,'-c',src,'--target',target,'-o',output,*extra],env=dict(os.environ,PATH='',DRAGON_HOME=str(root)),capture_output=True,timeout=60)
    assert (p.returncode==0)==ok,(p.returncode,p.stdout,p.stderr)
    if not ok: assert not output.exists()
def elfobj(path, name, words, external=None, reloc=19):
    # ET_REL with code, symbol table, strings, optional RELA against undefined function.
    pack=lambda fmt,*v:struct.pack('<'+fmt,*v)
    text=pack('I'*len(words),*words)
    strings=b'\0'+name.encode()+b'\0'
    sym=bytes(16)+pack('IIIBBH',1,0,len(text),0x12,0,1)
    if external:
        sym+=pack('IIIBBH',len(strings),0,0,0x12,0,0)
        strings+=external.encode()+b'\0'
    rela=pack('IIi',0,(2<<8)|reloc,0) if external else b''
    data=bytearray(52); sections=[bytes(40)]
    for payload,typ,flags,link,info,align,ents in [
        (text,1,6,0,0,4,0),(sym,2,0,3,1,4,16),(strings,3,0,0,0,1,0),(rela,4,0,2,1,4,12)]:
        while len(data)%align:data.append(0)
        off=len(data);data.extend(payload)
        sections.append(pack('10I',0,typ,flags,0,off,len(payload),link,info,align,ents))
    while len(data)%4:data.append(0)
    shoff=len(data); data.extend(b''.join(sections))
    data[:52]=b'\x7fELF\x01\x01\x01'+bytes(9)+pack('HHIIIIIHHHHHH',1,243,1,0,0,shoff,0,52,0,0,40,len(sections),0)
    path.write_bytes(data)
def rvmodel(path):
    b=path.read_bytes()
    assert b[:7]==b'\x7fELF\x01\x01\x01'
    base=struct.unpack_from('<I',b,24)[0]
    typ,off,addr,phys,sz,mem,flags,align=struct.unpack_from('<8I',b,52)
    assert (typ,addr,phys,sz,align)==(1,base,base,mem,4096) and flags in (5,7)
    code=struct.unpack_from('<'+'I'*(sz//4),b,off)
    reg=[0]*32; memory={base+4*i:w for i,w in enumerate(code)}; pc=0
    def sign(x,n):return x-(1<<n) if x&(1<<(n-1)) else x
    for step in range(10000):
        assert 0<=pc<len(code)*4 and pc%4==0
        w=code[pc//4]; old=pc; pc+=4
        op=w&127; rd=w>>7&31; f=w>>12&7; a=w>>15&31; c=w>>20&31
        im=sign(w>>20,12); v=None
        if op==55:v=w&0xfffff000
        elif op==23:v=base+old+(w&0xfffff000)
        elif op==19:
            if f==0:v=reg[a]+im
            elif f==3:v=int(reg[a]<(im&0xffffffff))
            elif f==4:v=reg[a]^im
            else:raise AssertionError(hex(w))
        elif op==51:
            if f==0:v=reg[a]-reg[c] if w>>25==32 else reg[a]+reg[c]
            elif f==2:v=int(sign(reg[a],32)<sign(reg[c],32))
            elif f==3:v=int(reg[a]<reg[c])
            elif f==4:v=reg[a]^reg[c]
            elif f==7:v=reg[a]&reg[c]
            else:raise AssertionError(hex(w))
        elif op==35:
            assert f==2
            memory[(reg[a]+sign((w>>25<<5)|(w>>7&31),12))&0xffffffff]=reg[c]
        elif op==3:
            assert f==2
            v=memory.get((reg[a]+im)&0xffffffff,0)
        elif op==111:
            delta=sign((w>>31<<20)|(w>>12&255)<<12|(w>>20&1)<<11|(w>>21&1023)<<1,21)
            if delta==0 and rd==0:return memory
            v=base+pc;pc=old+delta
        elif op==103:
            v=base+pc;pc=((reg[a]+im)&0xfffffffe)-base
        elif op==99:
            delta=sign((w>>31<<12)|(w>>7&1)<<11|(w>>25&63)<<5|(w>>8&15)<<1,13)
            assert f in (0,1)
            if (reg[a]==reg[c])==(f==0):pc=old+delta
        else:raise AssertionError(hex(w))
        if v is not None and rd:reg[rd]=v&0xffffffff
    raise AssertionError('no halt')
def main():
 with tempfile.TemporaryDirectory() as d:
    t=pathlib.Path(d); inc=t/'inc';inc.mkdir()
    (inc/'reg.h').write_text('''#ifndef REG_H
#define REG_H
#define CTRL _SFR_MEM8(0xC1)
#define ENABLE _BV(3)
#define MASK(x) ((x) << 2U)
#define LED (1 + 3 * 4)
#endif
''')
    (t/'board.h').write_text('''#pragma once
#include <reg.h>
/* multiline
   comment */
#if defined(__AVR_ATmega328P__) && F_CPU == 16000000UL
#define PIN 9
#elif defined(__riscv)
#define PIN 2
#else
#error board
#endif
#define PWM MASK(32)
''')
    src=t/'main.dgn';out=t/'a.hex'
    src.write_text('''import "board.h"
pin_mode(LED, OUTPUT)
reg_write8(CTRL, ENABLE)
analog_write(PIN, PWM)
uart_begin(9600)
uart_write(65)
var adc=analog_read8(A0)
''')
    call(src,out,'avr-uno',['--include-dir',inc])
    words=decode_hex(out)
    # LDS/STS instruction words and register addresses; no external compiler.
    for addr in (0xc1,0x80,0x81,0x88,0x89,0xc0,0xc4,0xc5,0xc6,0x7c,0x7a,0x79):
        assert any(words[i] in (0x9180,0x9380) and words[i+1]==addr for i in range(len(words)-1)),hex(addr)
    assert 0x9a25 in words # D13 direction (DDRB5)
    assert 0xe880 in words # PWM 128
    print('PASS nested C headers, macros and AVR PWM/UART/ADC register instruction sequences')
    src.write_text('''import "arduino"
pin_mode(13,OUTPUT)
digital_write(13,HIGH)
pin_mode(42,OUTPUT)
digital_write(42,HIGH)
pin_mode(A15,INPUT_PULLUP)
var state=digital_read(A15)
digital_write(42,state)
''')
    mega=t/'mega.hex';call(src,mega,'avr-mega')
    words=decode_hex(mega)
    for state in (0,128):
        io,_=emulate(words,300,{230:state})
        assert io[0x3e]==0x21 and io[0x3d]==255
        assert io[4]&128 and io[5]&128 # D13 PB7
        assert io[234]&128 and bool(io[235]&128)==bool(state) # D42 PL7
        assert io[231]&128==0 and io[232]&128 # A15 PK7 pull-up
    src.write_text('import "arduino"\nanalog_write(46,127)\nvar value=analog_read8(A15)')
    mega2=t/'mega2.hex';call(src,mega2,'avr-atmega2560')
    words=decode_hex(mega2)
    for addr in (0x120,0x121,0x128,0x129,0x7b,0x7c,0x7a,0x79):
        assert any(words[i] in (0x9180,0x9380) and words[i+1]==addr for i in range(len(words)-1)),hex(addr)
    print('PASS Mega 2560 extended GPIO model, stack setting, PWM timer 5 and ADC channel selection')
    (t/'rv.h').write_text('''#pragma once
#define MMIO (0x10000000UL + 4)
uint32_t wrapper(uint32_t x);
''')
    # wrapper tail-calls inc via AUIPC/JALR relocation; inc increments a0 and returns.
    elfobj(t/'wrapper.o','wrapper',[0x00000317,0x00030067],external='inc')
    elfobj(t/'inc.o','inc',[0x00150513,0x00008067])
    src.write_text('''import "rv.h"
import "wrapper.o"
import "inc.o"
reg_write32(MMIO, wrapper(40))
var n=reg_read32(MMIO)
while n<44 {n++}
reg_write32(MMIO+4,n)
''')
    elf=t/'rv.elf';call(src,elf,'rv32-ram')
    mem=rvmodel(elf)
    assert mem[0x10000004]==41 and mem[0x10000008]==44,mem
    print('PASS native RV32 ELF, two ELF objects, C ABI call, CALL_PLT relocation, MMIO and loop execution in instruction model')
    call(src,t/'relocated.elf','rv32-ram',['--load-address','0x40380000','--stack-address','0x3fc90000'])
    assert rvmodel(t/'relocated.elf')[0x10000004]==41
    # A genuine regular ar archive built without an archiver.
    ar=bytearray(b'!<arch>\n')
    for name in ('wrapper.o','inc.o'):
        member=(t/name).read_bytes()
        ar.extend(f'{name+"/":16}{0:<12}{0:<6}{0:<6}{644:<8}{len(member):<10}'.encode()+bytes([96,10]))
        ar.extend(member)
        if len(member)%2:ar.extend(b'\n')
    (t/'libarith.a').write_bytes(ar)
    src.write_text(src.read_text().replace('import "wrapper.o"\nimport "inc.o"','import "libarith.a"'))
    call(src,t/'archive.elf','rv32-ram')
    assert rvmodel(t/'archive.elf')[0x10000004]==41
    print('PASS regular static archive import and native linking')
    src.write_text('import "arduino"\npin_mode(4,OUTPUT)\ndigital_write(4,HIGH)\nvar v=digital_read(4)\ndigital_write(4,LOW)')
    esp=t/'c3.bin';call(src,esp,'esp32c3-ram',['--load-address','0x40380000','--stack-address','0x3fc90000'])
    b=esp.read_bytes();assert b[:2]==b'\xe9\x01' and b[12:14]==b'\x05\x00' and len(b)%16==0
    entry=struct.unpack_from('<I',b,4)[0]; addr,size=struct.unpack_from('<II',b,24)
    assert entry==addr==0x40380000
    code=b[32:32+size];checksum=0xef
    for x in code:checksum^=x
    assert b[-1]==checksum and not any(b[32+size:-1])
    # Rewrap the same RAM segment in a test ELF for the instruction model.
    elf=t/'gpio.elf'
    elf.write_bytes(b'\x7fELF\x01\x01\x01'+bytes(17)+struct.pack('<I',entry)+bytes(24)+struct.pack('<8I',1,4096,addr,addr,size,size,5,4096)+bytes(4096-84)+code)
    mem=rvmodel(elf)
    assert mem[0x60009014]==0x1600 and mem[0x60004564]==0x480 and mem[0x60004024]==16 and mem[0x60004008]==16 and mem[0x6000400c]==16,mem
    print('PASS ESP32-C3 RAM image framing, checksum, and GPIO instruction model')
    src.write_text('import "rv.h"\nimport "wrapper.o"\nimport "inc.o"\nreg_write32(MMIO,wrapper(40))')
    elfobj(t/'wrapper.o','wrapper',[0x00000317,0x00030067],external='inc',reloc=99)
    call(src,t/'badreloc.elf','rv32-ram',ok=False)
    (t/'wrapper.o').write_bytes(b'\x7fELF')
    call(src,t/'truncated.elf','rv32-ram',ok=False)
    src.write_text('import "rv.h"\nreg_write32(MMIO,wrapper(2))')
    call(src,t/'unresolved.elf','rv32-ram',ok=False)
    (t/'invalid.h').write_text('#define A (A)\n')
    src.write_text('import "invalid.h"\nreg_write8(0xc1,A)')
    call(src,t/'recursive.hex','avr-uno',ok=False)
    print('PASS explicit relocation/load addresses and rejected malformed, unresolved and recursive inputs')
if __name__=='__main__':main()
