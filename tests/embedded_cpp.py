"""Direct embedded compiler checks; instruction models, not physical board validation."""
from pathlib import Path
import tempfile,struct,os,subprocess
from embedded_headers import call,rvmodel
from arm32_ffi import decode_hex
MASK=0xffffffff
def sign(x,n): return x-(1<<n) if x&(1<<(n-1)) else x
def elf(path,arch,flags=5):
    b=path.read_bytes(); assert struct.unpack_from('<H',b,18)[0]==arch
    typ,off,base,phys,sz,mem,pf,align=struct.unpack_from('<8I',b,52)
    assert typ==1 and base==phys and sz==mem and pf==flags and align==4096
    return base,b[off:off+sz]
def xtmodel(path,inputs=None):
    base,code=elf(path,94); r=[0]*16; pc=0; mem=dict(inputs or {})
    for _ in range(10000):
        p=pc; w=int.from_bytes(code[p:p+3],'little'); pc+=3
        op=w&15;t=w>>4&15;s=w>>8&15;d=w>>12&15;hi=w>>16
        if w&63==6:
            pc=p+4+sign(w>>6,18)
            if pc==p:return mem
        elif op==1:
            addr=((p+3)&~3)+((w>>8)-65536)*4
            assert addr>=0 and addr+4<=len(code)
            r[t]=int.from_bytes(code[addr:addr+4],'little')
        elif op==2:
            if d==10:r[t]=sign((s<<8)|hi,12)&MASK
            elif d==12:r[t]=(r[s]+sign(hi,8))&MASK
            elif d==2:r[t]=mem.get(r[s]+hi*4,0)
            elif d==6:mem[r[s]+hi*4]=r[t]
            else:raise AssertionError(hex(w))
        elif op==6 and t in (1,5):
            if (r[s]==0)==(t==1):pc=p+4+sign(w>>12,12)
        elif w==0x0020c0:pass
        elif op==0:
            v={0x80:lambda:r[s]+r[t],0xc0:lambda:r[s]-r[t],0x20:lambda:r[s]|r[t],0x10:lambda:r[s]&r[t],0x60:lambda:-r[t]}[hi]()
            r[d]=v&MASK
        else:raise AssertionError(hex(w))
        assert 0<=pc<len(code)
    raise AssertionError('no halt')
def thumbmodel(path,inputs=None):
    base,code=elf(path,40); r=[0]*16; mem={0x4000c008:0x120};mem.update(inputs or {}); pc=0; z=n=v=False
    def cmp(a,b):
        nonlocal z,n,v
        c=(a-b)&MASK; z=c==0;n=bool(c>>31);v=bool(((a^b)&(a^c))>>31)
    for _ in range(10000):
        p=pc; w=int.from_bytes(code[p:p+2],'little');pc+=2
        if w==0xb672:pass
        elif w&0xf800==0xe000:
            pc=p+4+sign(w&2047,11)*2
            if pc==p:return mem
        elif w&0xf000==0xd000:
            cond=(w>>8)&15
            if {0:z,1:not z,10:n==v,11:n!=v,12:not z and n==v,13:z or n!=v}[cond]:pc=p+4+sign(w&255,8)*2
        elif w&0xf800==0x2000:r[w>>8&7]=w&255;cmp(r[w>>8&7],0)
        elif w&0xf800==0x2800:cmp(r[w>>8&7],w&255)
        elif w&0xf800 in (0x3000,0x3800):
            d=w>>8&7;r[d]=(r[d]+(w&255)*(1 if w&0xf800==0x3000 else -1))&MASK;cmp(r[d],0)
        elif w&0xf800==0:
            d=w&7;r[d]=(r[w>>3&7]<<((w>>6)&31))&MASK;cmp(r[d],0)
        elif w&0xff00==0x4600:r[(w&7)|((w>>4)&8)]=r[(w>>3)&15]
        elif w&0xf800 in (0x6000,0x6800):
            addr=r[w>>3&7]+((w>>6)&31)*4;d=w&7
            if w&0xf800==0x6000:
                mem[addr]=r[d]
                if addr==0x4004c000 and inputs and 0x4004c004 in inputs:mem[addr]|=0x100
            else:r[d]=mem.get(addr,0)
        elif w==0xb401:r[13]-=4;mem[r[13]]=r[0]
        elif w==0xbc02:r[1]=mem[r[13]];r[13]+=4
        elif w&0xfe00 in (0x1800,0x1a00):
            d=w&7;a=r[w>>3&7];b=r[w>>6&7];r[d]=(a+b if w&0xfe00==0x1800 else a-b)&MASK;cmp(r[d],0)
        elif w&0xffc0 in (0x4000,0x4300):
            d=w&7;v=r[(w>>3)&7];r[d]=(r[d]&v) if w&0xffc0==0x4000 else (r[d]|v);cmp(r[d],0)
        elif w&0xffc0==0x4240:
            d=w&7;v=r[(w>>3)&7];r[d]=(-v)&MASK;cmp(0,v)
        elif w&0xffc0==0x4280:cmp(r[w&7],r[w>>3&7])
        else:raise AssertionError(hex(w))
        assert 0<=pc<len(code)
    raise AssertionError('no halt')
def dataobj(path,reloc):
    # Equivalent of "return value" via absolute or PC-relative address pair.
    p=lambda fmt,*v:struct.pack('<'+fmt,*v)
    words=[0x00000597 if reloc==23 else 0x000005b7,0x0005a503,0x00008067]
    sym=bytes(16)+p('IIIBBH',1,0,12,0x12,0,1)+p('IIIBBH',6,0,4,0x11,0,2)+p('IIIBBH',0,0,0,0,0,1)
    rela=p('IIi',0,(2<<8)|reloc,0)+p('IIi',4,((3 if reloc==23 else 2)<<8)|(24 if reloc==23 else 27),0)
    data=bytearray(52);sections=[bytes(40)]
    for payload,typ,fl,link,info,align,ent in [(p('III',*words),1,6,0,0,4,0),(p('I',42),1,3,0,0,4,0),(sym,2,0,4,1,4,16),(b'\0read\0value\0',3,0,0,0,1,0),(rela,4,0,3,1,4,12)]:
        while len(data)%align:data.append(0)
        off=len(data);data.extend(payload);sections.append(p('10I',0,typ,fl,0,off,len(payload),link,info,align,ent))
    while len(data)%4:data.append(0)
    shoff=len(data);data.extend(b''.join(sections));data[:52]=b'\x7fELF\x01\x01\x01'+bytes(9)+p('HHIIIIIHHHHHH',1,243,1,0,0,shoff,0,52,0,0,40,len(sections),0)
    path.write_bytes(data)
def main():
    with tempfile.TemporaryDirectory() as d:
        t=Path(d)
        for src in sorted((Path(__file__).parent/'avrc').glob('*.c')):
            out=t/(src.stem+'.hex');call(src,out,'avr-uno');assert len(decode_hex(out))>0
        print('PASS all five C fixtures compile without PATH')
        s=t/'peripherals.ino';s.write_text('''#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include <Servo.h>
class Counter { public: int value; void set(int v) { value=v; } int add(int v) { value+=v; return this->value; } };
Counter counter;
Servo servo;
void setup() { Serial.begin(9600); counter.set(40); Counter *p=&counter; Serial.printlnInt(p->add(2)); SPI.begin(); SPI.transfer(1); Wire.begin(); Wire.beginTransmission(32); Wire.write(1); Wire.endTransmission(); servo.attach(9); servo.write(90); }
void loop() {}
''')
        out=t/'peripherals.hex';call(s,out,'avr-uno');assert len(decode_hex(out))>0
        print('PASS AVR class/Serial/SPI/Wire/Servo compile to HEX (not hardware execution)')
        s=t/'m.dgn';s.write_text('var n=0\nwhile n<3 { n++ }\nreg_write32(0x20008000,n+39)\n')
        out=t/'thumb.elf';call(s,out,'cortex-m-ram');assert thumbmodel(out)[0x20008000]==42
        s.write_text('import "arduino"\npin_mode(25,OUTPUT)\nvar n=0\nwhile n<3 { digital_write(25,HIGH)\n delay_cycles(10)\n digital_write(25,LOW)\n n++ }\nreg_write32(0x20008000,n)\n')
        out=t/'pico.elf';call(s,out,'rp2040-ram');mem=thumbmodel(out);assert mem[0x20008000]==3 and mem[0xd0000014]==1<<25 and mem[0xd0000018]==1<<25
        print('PASS Cortex-M and RP2040 machine instructions in model')
        s.write_text('var n=0\nwhile n != 3 { n=n+1 }\nreg_write32(0x3ffe9000,n+39)\nreg_write32(0x3ffe9004,reg_read32(0x3ffe9000)-2)\n')
        for target in ('xtensa-ram','esp8266-ram','esp32-ram','esp32s2-ram','esp32s3-ram'):
            out=t/(target+'.elf');call(s,out,target,['--load-address','0x40108000','--stack-address','0x3ffef000']);mem=xtmodel(out);assert mem[0x3ffe9000]==42 and mem[0x3ffe9004]==40
        print('PASS Xtensa ELF and machine instructions in model for 5 target aliases')
        (t/'data.h').write_text('uint32_t read(void);\n')
        s.write_text('import "data.h"\nimport "data.o"\nreg_write32(0x10000000,read())\n')
        for reloc in (23,26):
            dataobj(t/'data.o',reloc)
            out=t/('data%d.elf'%reloc);call(s,out,'rv32-ram')
            assert rvmodel(out)[0x10000000]==42
        print('PASS RV32 data linking with PC-relative and absolute relocations')
if __name__=='__main__':main()
