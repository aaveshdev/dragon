"""RV32IM integer instruction model, not a radio or silicon emulator."""
import struct
MASK=0xffffffff
def signed(x,n=32):
    return (x & ((1<<n)-1)) - (1<<n) if x & (1<<(n-1)) else x & ((1<<n)-1)
def run(path,limit=10_000_000,hook=None):
    data=path.read_bytes(); mem={}
    if data[:4]==b'\x7fELF':
        pc,ph=struct.unpack_from('<II',data,24)
        for i in range(struct.unpack_from('<H',data,44)[0]):
            _,off,addr,_,size,ms,_,_=struct.unpack_from('<8I',data,ph+32*i)
            mem.update(zip(range(addr,addr+ms),data[off:off+size]+bytes(ms-size)))
    else:
        assert data[0]==0xe9
        pc=struct.unpack_from('<I',data,4)[0]; off=24; chk=0xef
        for _ in range(data[1]):
            addr,size=struct.unpack_from('<II',data,off);off+=8
            segment=data[off:off+size];off+=size
            assert len(segment)==size
            for b in segment:chk^=b
            mem.update(zip(range(addr,addr+size),segment))
        assert data[off|15]==chk
    def rd(a,n):
        assert a%n==0,(hex(pc),hex(a),n)
        return sum(mem.get(a+i,0)<<(8*i) for i in range(n))
    def wr(a,n,v):
        assert a%n==0,(hex(pc),hex(a),n)
        for i in range(n):mem[a+i]=(v>>(8*i))&255
        if hook:hook(mem,a,n,v)
    r=[0]*32
    for step in range(limit):
        ins=rd(pc,4);op=ins&127;d=(ins>>7)&31;f=(ins>>12)&7;a=r[(ins>>15)&31];b=r[(ins>>20)&31];h=ins>>25;imm=signed(ins>>20,12);npc=pc+4;v=None
        if op==0x37:v=ins&0xfffff000
        elif op==0x13:
            if f==0:v=a+imm
            elif f==1:v=a<<(imm&31)
            elif f==3:v=int(a<(imm&MASK))
            elif f==4:v=a^imm
            elif f==5:v=(signed(a) if h==32 else a)>>(imm&31)
            elif f==6:v=a|imm
            elif f==7:v=a&imm
            elif f==2:v=int(signed(a)<imm)
            else:raise AssertionError(hex(ins))
        elif op==0x33:
            if h==1:
                if f==0:v=a*b
                elif f in (4,5,6,7):
                    x,y=(signed(a),signed(b)) if f in (4,6) else (a,b)
                    q=(abs(x)//abs(y))*(-1 if (x<0)!=(y<0) else 1) if y else -1
                    v=q if f in (4,5) else (x-q*y if y else x)
                else:raise AssertionError(hex(ins))
            elif f==0:v=a-b if h==32 else a+b
            elif f==1:v=a<<(b&31)
            elif f==2:v=int(signed(a)<signed(b))
            elif f==3:v=int(a<b)
            elif f==4:v=a^b
            elif f==5:v=(signed(a) if h==32 else a)>>(b&31)
            elif f==6:v=a|b
            elif f==7:v=a&b
        elif op==3:
            n={0:1,1:2,2:4,4:1,5:2}[f];v=rd((a+imm)&MASK,n)
            if f<3:v=signed(v,n*8)
        elif op==35:
            off=signed(((ins>>25)<<5)|d,12);wr((a+off)&MASK,1<<f,b)
        elif op==99:
            off=signed(((ins>>31)<<12)|(((ins>>7)&1)<<11)|(((ins>>25)&63)<<5)|(((ins>>8)&15)<<1),13)
            if {0:a==b,1:a!=b,4:signed(a)<signed(b),5:signed(a)>=signed(b),6:a<b,7:a>=b}[f]:npc=pc+off
        elif op==111:
            off=signed(((ins>>31)<<20)|(((ins>>12)&255)<<12)|(((ins>>20)&1)<<11)|(((ins>>21)&1023)<<1),21);v=pc+4;npc=pc+off
            if npc==pc and d==0:return mem,step
        elif op==103:v=pc+4;npc=(a+imm)&~1
        else:raise AssertionError((hex(pc),hex(ins)))
        if v is not None and d:r[d]=v&MASK
        pc=npc&MASK
    raise AssertionError(('instruction limit',hex(pc)))
if __name__=='__main__':
    import pathlib,sys
    m,n=run(pathlib.Path(sys.argv[1]));print(n,hex(sum(m.get(0x10000000+i,0)<<(8*i) for i in range(4))))
