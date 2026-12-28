import struct,sys
def load(path):
    data=bytearray()
    for line in open(path):
        row=bytes.fromhex(line.strip()[1:])
        if row[3]==1:break
        data.extend(row[4:-1])
    return struct.unpack('<'+'H'*(len(data)//2),data)
def run(words,limit,max_events):
    fb=b''.join(struct.pack('<H',x) for x in words)
    r=[0]*32; io=[0]*512; stack=[]; pc=0; z=c=0; ev=[]; cyc=0
    def sg(a,n): return a-(1<<n) if a&(1<<(n-1)) else a
    for step in range(limit):
        w=words[pc]; pc+=1; cyc+=1
        if w==0x94f8: pass
        elif w&0xf000==0xe000: r[16+((w>>4)&15)]=(w&15)|((w>>4)&240)
        elif w&0xf800==0xb800: io[(w&15)|((w>>5)&48)]=r[(w>>4)&31]
        elif w&0xf800==0xb000: r[(w>>4)&31]=io[(w&15)|((w>>5)&48)]
        elif w&0xfe0f==0x9000: a=words[pc]-32 if False else words[pc]; pc+=1; r[(w>>4)&31]=io[a-0]; cyc+=1
        elif w&0xfe0f==0x9200: a=words[pc]; pc+=1; io[a]=r[(w>>4)&31]; cyc+=1
        elif w&0xff00 in (0x9800,0x9a00):
            a=(w>>3)&31; b=w&7; old=io[a+32]
            if w&0x0200: io[a+32]|=1<<b
            else: io[a+32]&=~(1<<b)
            if a==5 and io[a+32]!=old: ev.append((cyc,io[a+32]))
            cyc+=1
        elif w&0xf000==0xc000: pc+=sg(w&4095,12); cyc+=1
        elif w&0xfc00 in (0xf000,0xf400):
            flag=(c,z)[w&7]; take=flag if w&0x0400==0 else not flag
            if take: pc+=sg((w>>3)&127,7); cyc+=1
        elif w&0xff00==0x9700:
            d=24+2*((w>>4)&3); k=(w&15)|((w>>2)&48)
            v=(r[d]|r[d+1]<<8)-k; c=int(v<0); v&=65535; z=int(v==0); r[d]=v&255; r[d+1]=v>>8; cyc+=1
        elif w&0xfe0f==0x920f: stack.append(r[(w>>4)&31]); cyc+=1
        elif w&0xfe0f==0x900f: r[(w>>4)&31]=stack.pop(); cyc+=1
        elif w&0xfc00 in (0x2c00,0x2000,0x2800,0x2400,0x1400,0x1800,0x0c00):
            op=w&0xfc00; d=(w>>4)&31; s=(w&15)|((w>>5)&16); a,b=r[d],r[s]
            v={0x2c00:b,0x2000:a&b,0x2800:a|b,0x2400:a^b,0x1400:a-b,0x1800:a-b,0x0c00:a+b}[op]
            if op!=0x2c00:
                z=int(v&255==0)
                c=int(v<0) if op in (0x1400,0x1800) else int(v>255)
            if op!=0x1400: r[d]=v&255
        elif w&0xfe0f==0x9004: r[(w>>4)&31]=fb[r[30]|r[31]<<8]; cyc+=2
        elif w&0xfc00==0x1c00:
            d=(w>>4)&31; s=(w&15)|((w>>5)&16); v=r[d]+r[s]+c; c=int(v>255); r[d]=v&255; z=int(r[d]==0)
        elif w&0xfe0f in (0x9403,0x940a):
            d=(w>>4)&31; r[d]=(r[d]+(1 if w&15==3 else -1))&255; z=int(r[d]==0)
        else: raise AssertionError((pc-1,hex(w)))
        if len(ev)>=max_events: break
    return ev,cyc
