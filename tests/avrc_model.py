"""AVR instruction interpreter for Dragon C backend tests.
Models CPU and SRAM (not real-time peripheral timing). I/O callbacks optional.
Unrecognized instruction is a failure, not a no-op."""
import struct
def sx(n,b):
    return n-(1<<b) if n&(1<<(b-1)) else n
def run(words,limit=5_000_000,read_hook=None,write_hook=None,stop=None):
    flash=struct.pack('<'+'H'*len(words),*words)
    mem=bytearray(0x900);r=mem;pc=0;steps=0
    def read(a):
        if read_hook:
            v=read_hook(a,mem)
            if v is not None:return v
        return mem[a]
    def write(a,v):
        mem[a]=v&255
        if write_hook:write_hook(a,v&255,mem)
    def word(a):return r[a]|r[a+1]<<8
    def setword(a,v):r[a]=v&255;r[a+1]=(v>>8)&255
    def push(v):
        sp=word(0x5d);assert 0x100<=sp<0x900,(hex(sp),pc)
        mem[sp]=v&255;setword(0x5d,sp-1)
    def pop():
        sp=word(0x5d)+1;assert 0x100<=sp<0x900,(hex(sp),pc)
        setword(0x5d,sp);return mem[sp]
    def call(dest):
        nonlocal pc
        push(pc&255);push(pc>>8);pc=dest
    def skip():
        nonlocal pc
        w=words[pc];pc+=2 if w in (0x940c,0x940e) or w&0xfe0f in (0x9000,0x9200) else 1
    def flags(v,a=0,b=0,carry=None,overflow=None,chain=False,bits=8):
        # SREG: C,Z,N,V,S,H,T,I. H is unused by the generated code.
        mask=(1<<bits)-1;sign=1<<(bits-1);v&=mask
        old=mem[0x5f];c=old&1 if carry is None else int(carry)
        z=int(v==0 and (not chain or bool(old&2)));n=int(bool(v&sign))
        ov=0 if overflow is None else int(bool(overflow))
        mem[0x5f]=(old&0xe0)|c|z<<1|n<<2|ov<<3|(n^ov)<<4
    while steps<limit:
        if stop and stop(mem):return mem,steps
        assert 0<=pc<len(words),(pc,steps)
        p=pc;w=words[pc];pc+=1;steps+=1
        d=(w>>4)&31;s=(w&15)|((w>>5)&16)
        if w==0:continue
        if w in (0x9478,0x94f8,0x9408,0x9488):
            bit=(w>>4)&7
            if w&0x80:mem[0x5f]&=~(1<<bit)
            else:mem[0x5f]|=1<<bit
        elif w==0x9598:return mem,steps
        elif w==0x9508 or w==0x9518:
            hi=pop();lo=pop();pc=(hi<<8)|lo
            if w==0x9518:mem[0x5f]|=128
        elif w==0x9509:call(word(30))
        elif w==0x940c:pc=words[pc]
        elif w==0x940e:dest=words[pc];pc+=1;call(dest)
        elif w&0xf000==0xc000:
            pc+=sx(w&4095,12)
            if pc==p:return mem,steps
        elif w&0xfc00 in (0xf000,0xf400):
            if bool(mem[0x5f]&(1<<(w&7)))==(w&0x400==0):pc+=sx((w>>3)&127,7)
        elif w&0xfe08 in (0xfc00,0xfe00):
            if bool(r[d]&(1<<(w&7)))==bool(w&0x200):skip()
        elif w&0xf000==0xe000:r[16+((w>>4)&15)]=(w&15)|((w>>4)&240)
        elif w&0xff00==0x0100:setword(2*((w>>4)&15),word(2*(w&15)))
        elif w&0xf800==0xb000:r[d]=read(32+((w&15)|((w>>5)&48)))
        elif w&0xf800==0xb800:write(32+((w&15)|((w>>5)&48)),r[d])
        elif w&0xff00 in (0x9800,0x9a00):
            a=32+((w>>3)&31);mask=1<<(w&7);v=read(a)
            write(a,v|mask if w&0x200 else v&~mask)
        elif w&0xfe0f in (0x9000,0x9200):
            a=words[pc];pc+=1
            if w&0x200:write(a,r[d])
            else:r[d]=read(a)
        elif w&0xfe0f in (0x9001,0x9201,0x900d,0x920d,0x9005):
            offs=w&15;ptr=26 if offs==13 else 30;a=word(ptr)
            if offs==5:r[d]=flash[a]
            elif w&0x200:write(a,r[d])
            else:r[d]=read(a)
            setword(ptr,a+1)
        elif w&0xfe0f==0x920f:push(r[d])
        elif w&0xfe0f==0x900f:r[d]=pop()
        elif w&0xd000==0x8000:
            q=((w>>8)&32)|((w>>7)&24)|(w&7);a=word(28 if w&8 else 30)+q
            if w&0x200:write(a,r[d])
            else:r[d]=read(a)
        elif w&0xff00 in (0x9600,0x9700):
            d=24+2*((w>>4)&3);k=(w&15)|((w>>2)&48);a=word(d);sub=bool(w&0x100)
            v=a-k if sub else a+k
            ov=(a^v)&(a^(k if sub else ~k))&0x8000
            flags(v,carry=v<0 if sub else v>65535,overflow=ov,bits=16);setword(d,v)
        elif w&0xfc00==0x9c00:
            v=r[d]*r[s];setword(0,v);mem[0x5f]=(mem[0x5f]&~3)|int(v==0)*2|int(v&0x8000!=0)
        elif w&0xfc00 in (0x2c00,0x2000,0x2800,0x2400,0x1400,0x1800,0x0c00,0x1c00,0x0800,0x0400):
            op=w&0xfc00;a,b=r[d],r[s];c=mem[0x5f]&1
            if op==0x2c00:r[d]=b;continue
            if op in (0x2000,0x2800,0x2400):
                v={0x2000:a&b,0x2800:a|b,0x2400:a^b}[op];flags(v)
            else:
                sub=op in (0x1400,0x1800,0x0800,0x0400);chain=op in (0x0800,0x0400);cin=c if chain or op==0x1c00 else 0
                v=a-b-cin if sub else a+b+cin
                ov=((a^b)&(a^v) if sub else ~(a^b)&(a^v))&128
                flags(v,carry=v<0 if sub else v>255,overflow=ov,chain=chain)
            if op not in (0x1400,0x0400):r[d]=v&255
        elif w&0xf000 in (0x3000,0x4000,0x5000,0x6000,0x7000):
            op=w&0xf000;d=16+((w>>4)&15);b=(w&15)|((w>>4)&240);a=r[d]
            if op in (0x6000,0x7000):
                v=a|b if op==0x6000 else a&b;flags(v)
            else:
                chain=op==0x4000;v=a-b-(mem[0x5f]&1 if chain else 0)
                flags(v,carry=v<0,overflow=(a^b)&(a^v)&128,chain=chain)
            if op!=0x3000:r[d]=v&255
        elif w&0xfe0f in (0x9400,0x9401,0x9403,0x9405,0x9406,0x9407,0x940a):
            op=w&15;a=r[d];c=None;ov=0
            if op==0:v=255-a;c=True
            elif op==1:v=-a;c=a!=0;ov=a==128
            elif op==3:v=a+1;ov=a==127
            elif op==10:v=a-1;ov=a==128
            else:
                c=a&1;v=(a>>1)|((a&128) if op==5 else ((mem[0x5f]&1)<<7 if op==7 else 0));ov=bool(v&128)^bool(c)
            flags(v,carry=c,overflow=ov);r[d]=v&255
        else:raise AssertionError((p,hex(w),steps))
    raise AssertionError(f'AVR instruction limit at PC={pc}, steps={steps}, SP={word(0x5d):x}')
