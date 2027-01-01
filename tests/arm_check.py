"""Small independent A64 instruction test for closed Dragon fixtures.

This model intentionally covers only the opcodes reached by the fixtures.
It is not a system emulator, loader, or substitute for on-device testing.
"""
import struct, math
MASK=(1<<64)-1
def signed(n,width=64):
    sign=1<<(width-1)
    return ((n & (2*sign-1)) ^ sign)-sign

def execute(blob,entry,ints=(),floats=(),checks=()):
    mem=bytearray(blob)+bytearray(65536)
    top=len(mem) & -16
    r=[0]*32
    r[31]=top
    r[:len(ints)]=[n&MASK for n in ints]
    d=[0.0]*32
    d[:len(floats)]=floats
    pc=entry
    output=bytearray()
    flags={}
    def reg(i):return r[i] if i!=31 else 0
    def compare(x,y):
        a,b=signed(x),signed(y)
        flags.update({0:x==y,1:x!=y,2:x>=y,3:x<y,10:a>=b,11:a<b,12:a>b,13:a<=b,
                      4:signed(x-y)<0,5:signed(x-y)>=0,6:not -2**63<=a-b<2**63,8:x>y,9:x<=y})
    for _ in range(1200000):
        at=pc
        op,=struct.unpack_from('<I',mem,pc)
        pc+=4
        z,n,m=(op & 31),(op>>5 & 31),(op>>16 & 31)
        a,b=reg(n),reg(m)
        if op==0xa9bf7bfd:
            r[31]-=16
            struct.pack_into('<QQ',mem,r[31],r[29],r[30])
        elif op==0xa8c17bfd:
            r[29],r[30]=struct.unpack_from('<QQ',mem,r[31])
            r[31]+=16
        elif op==0xd65f03c0:
            pc=r[30]
            if pc==0:
                assert r[31]==top and not any(r[19:30])
                for addr,expected in checks:
                    assert mem[addr:addr+len(expected)]==expected
                return signed(r[0]),d[0]
        elif op&0x7c000000==0x14000000:
            if op>>31:r[30]=pc
            pc=at+signed(op,26)*4
        elif op&0xff000010==0x54000000:
            if flags[op&15]:pc=at+signed(op>>5,19)*4
        elif op&0xff800000 in (0xd2800000,0xf2800000):
            base=(op>>21 & 3)*16
            if op>>29==6:r[z]=0
            r[z]=(r[z]&~(65535<<base)) | ((op>>5 & 65535)<<base)
        elif op&0x9f000000==0x90000000:
            r[z]=(at&-4096)+signed(((op>>5 & 524287)<<2)+(op>>29 & 3),21)*4096
        elif op&0xff000000 in (0x91000000,0xd1000000,0xf1000000):
            k=(op>>10 & 4095)<<(12 if op&0x400000 else 0)
            if op>>24==0xf1:
                compare(a,k)
                if z!=31:r[z]=(a-k)&MASK
            else:r[z]=(r[n]+(-k if op>>30==3 else k))&MASK
        elif op==0xd503201f:pass
        elif op&0xffe0fc00==0xeb000000:
            compare(a,b)
            if z!=31:r[z]=(a-b)&MASK
        elif op&0xffe0fc00==0xab000000 or op&0xffc00000==0xb1000000:
            k=b if op>>24==0xab else op>>10 & 4095
            total=signed(a)+signed(k)
            flags.clear();flags.update({0:total&MASK==0,1:total&MASK!=0,4:signed(total&MASK)<0,5:signed(total&MASK)>=0,6:not -2**63<=total<2**63})
            if z!=31:r[z]=total&MASK
        elif op&0xffff0000 in (0xf2400000,0x92400000):
            got=a&((1<<((op>>10 & 63)+1))-1)
            if op>>24==0xf2:flags.update({0:got==0,1:got!=0})
            if z!=31:r[z]=got
        elif op&0xffc0fc00==0x9340fc00:r[z]=(signed(a)>>(op>>16 & 63))&MASK
        elif op&0xffc00000==0xd3400000:
            low,high=op>>16 & 63,op>>10 & 63
            r[z]=(a>>low) if high==63 else (a<<(63-high))&MASK
        elif op&0xff800000==0x92800000:r[z]=~((op>>5 & 65535)<<((op>>21 & 3)*16))&MASK
        elif op&0xffe00c00==0x9a800000:r[z]=a if flags[op>>12 & 15] else b
        elif op&0xffe0ec00 in (0xf8606800,0xf8206800):
            pos=(r[n]+(b<<(3 if op&0x1000 else 0)))&MASK
            if op&0x400000:r[z],=struct.unpack_from('<Q',mem,pos)
            else:struct.pack_into('<Q',mem,pos,reg(z))
        elif op&0xffff0fe0==0x9a9f07e0:r[z]=int(not flags[op>>12 & 15])
        elif op&0xffe00000==0x8b000000 and op>>10 & 63:r[z]=(a+(b<<(op>>10 & 63)))&MASK
        elif op&0xffe0fc00 in (0x8b000000,0xcb000000,0xaa000000,0xca000000,0x8a000000):
            r[z]={0x8b:a+b,0xcb:a-b,0xaa:a|b,0xca:a^b,0x8a:a&b}[op>>24]&MASK
        elif op&0xff200000 in (0x8b000000,0xcb000000,0xaa000000,0xca000000,0x8a000000) and op>>22 & 3<3:
            by,how=op>>10 & 63,op>>22 & 3
            k=((b<<by) if how==0 else (b>>by) if how==1 else (signed(b)>>by))&MASK
            r[z]={0x8b:a+k,0xcb:a-k,0xaa:a|k,0xca:a^k,0x8a:a&k}[op>>24]&MASK
        elif op&0xffe0fc00==0x9b407c00:r[z]=(signed(a)*signed(b)>>64)&MASK
        elif op&0xffe00000==0x93c00000:r[z]=((a<<64|b)>>(op>>10 & 63))&MASK
        elif op&0xffe0fc00==0x9bc07c00:r[z]=a*b>>64
        elif op&0xffe0fc00 in (0x9ac02000,0x9ac02800):
            r[z]=((signed(a)>>(b&63)) if op&0x800 else (a<<(b&63)))&MASK
        elif op&0xffe0fc00 in (0x9ac00800,0x9ac00c00):
            if op&1024:
                x,y=signed(a),signed(b)
                r[z]=(abs(x)//abs(y)*(-1 if (x<0)!=(y<0) else 1))&MASK
            else:r[z]=a//b
        elif op&0xffe00000==0x9b000000:
            r[z]=(reg(op>>10 & 31)+(-1 if op&32768 else 1)*a*b)&MASK
        elif op&0xffe00c00 in (0xf8000000,0xf8400000) or op&0xffc00000 in (0xf9000000,0xf9400000):
            off=(op>>10 & 4095)*8 if op&0x1000000 else signed(op>>12,9)
            pos=r[n]+off
            assert 0<=pos<=len(mem)-8
            if op&0x400000:r[z],=struct.unpack_from('<Q',mem,pos)
            else:struct.pack_into('<Q',mem,pos,reg(z))
        elif op&0xffc00000==0x39400000:r[z]=mem[r[n]+(op>>10 & 4095)]
        elif op&0xffc00000==0x39000000:mem[r[n]+(op>>10 & 4095)]=reg(z)&255
        elif op&0xfffffc00==0x1e604000:d[z]=d[n]
        elif op&0xfffffc00==0x1e60c000:d[z]=abs(d[n])
        elif op&0xfffffc00==0x1e61c000:d[z]=math.sqrt(d[n])
        elif op&0xffe0fc00==0x1e602800:d[z]=d[n]+d[m]
        elif op&0xffe0fc00==0x1e603800:d[z]=d[n]-d[m]
        elif op&0xffe0fc00==0x1e600800:d[z]=d[n]*d[m]
        elif op==0xd4000001:
            if r[8]==93:
                assert r[0]==0 and r[31]==top
                return output.decode()
            assert r[8]==64 and r[0]==1
            output.extend(mem[r[1]:r[1]+r[2]])
            r[0]=r[2]
        else:raise AssertionError((hex(at),hex(op)))
    raise AssertionError("instruction limit reached")
