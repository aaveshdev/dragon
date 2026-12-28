"""Compiler-independent RV32IM instruction/packet checks, not hardware radio tests."""
import os,struct,subprocess,tempfile,pathlib
from rv32c_model import run
ROOT=pathlib.Path(__file__).resolve().parents[1]
def checksum(b):
    if len(b)%2:b+=b'\0'
    s=sum(struct.unpack('!%dH'%(len(b)//2),b))
    while s>>16:s=(s&65535)+(s>>16)
    return (~s)&65535
class Peer:
    def __init__(self,ws=False):
        self.ws=ws;self.seq=800;self.ack=0;self.port=50500 if ws else 1883;self.remote=80 if ws else 0
        self.queue=[];self.messages=[];self.drop_syn=not ws;self.bad_checksum=False
        if ws:self.packet(2)
    def packet(self,flags,payload=b'',corrupt=False):
        ip=bytearray(struct.pack('!BBHHHBBHII',0x45,0,40+len(payload),0,0x4000,64,6,0,0xc0a80101,0xc0a80102))
        struct.pack_into('!H',ip,10,checksum(ip))
        tcp=bytearray(struct.pack('!HHIIBBHHH',self.port,self.remote,self.seq,self.ack,0x50,flags,1024,0,0)+payload)
        struct.pack_into('!H',tcp,16,checksum(ip[12:20]+struct.pack('!BBH',0,6,len(tcp))+tcp))
        if corrupt:tcp[-1]^=1
        self.queue.append(bytes(ip+tcp))
        if not corrupt:self.seq=(self.seq+len(payload)+bool(flags&2)+bool(flags&1))&0xffffffff
    def send(self,p):
        assert len(p)>=40 and checksum(p[:20])==0 and checksum(p[12:20]+struct.pack('!BBH',0,6,len(p)-20)+p[20:])==0
        assert p[12:20]==bytes.fromhex('c0a80102c0a80101')
        a,b,seq,ack,off,flags,win,_,_=struct.unpack_from('!HHIIBBHHH',p,20)
        self.remote=a;assert b==self.port
        body=p[20+(off>>4)*4:]
        if flags&2:
            self.ack=(seq+1)&0xffffffff
            if self.drop_syn:self.drop_syn=False;return
            if self.ws:
                self.packet(16)
                self.packet(24,b'GET / HTTP/1.1\r\nHost: test\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n')
            else:self.packet(18)
        elif body:
            assert seq==self.ack,(seq,self.ack)
            self.ack=(seq+len(body))&0xffffffff
            self.messages.append(body)
            self.packet(16)
            if self.ws:
                if body.startswith(b'HTTP/1.1 101'):
                    assert b's3pPLMBiTxaQ9kYGzzhZRbK+xOo=' in body
                    self.packet(24,b'\x81\x82abcd'+bytes([ord('H')^97,ord('i')^98]))
            elif body[0]==0x10:self.packet(24,b'\x20\x02\x00\x00')
            elif body[0]==0x82:self.packet(24,b'\x90\x03'+body[2:4]+b'\x00')
            elif body[0]==0x30:
                self.packet(24,b'\x30\x05\x00\x01tNO',corrupt=True)
                self.packet(24,b'\x30\x05\x00\x01tOK')
    def hook(self,m,a,n,v):
        if a!=0x10000100:return
        def word(x):return sum(m.get(x+i,0)<<(i*8) for i in range(4))
        ptr,size=word(a+4),word(a+8)
        if v==1:
            self.send(bytes(m.get(ptr+i,0) for i in range(size)));result=1
        elif v==2:
            p=self.queue.pop(0) if self.queue else b''
            assert len(p)<=size
            m.update(zip(range(ptr,ptr+len(p)),p));result=len(p)
        else:raise AssertionError(v)
        m.update(zip(range(a+12,a+16),struct.pack('<I',result)))
def build(src,out,target):
    subprocess.run([ROOT/'dragon','-c',src,'--target',target,'-o',out],cwd=ROOT,env={**os.environ,'PATH':'','DRAGON_HOME':str(ROOT)},check=True)
def main():
    with tempfile.TemporaryDirectory() as tmp:
        t=pathlib.Path(tmp)
        for target,suffix in [('esp32c3-ram','bin'),('rv32-ram','elf')]:
            for name in ['mqtt','ws']:
                p=Peer(name=='ws');out=t/(name+'.'+suffix)
                build(ROOT/'tests/embedded'/('native_tcp_'+name+'.c'),out,target)
                m,n=run(out,hook=p.hook)
                assert m.get(0x10000000)==0x42,(target,name,m.get(0x10000000),p.messages)
                if name=='mqtt':assert p.messages[-2]==b'\x30\x0c\x00\x05helloworld'
                else:assert p.messages[-1]==b'\x81\x02OK'
                print(f'PASS {target} native TCP/{name} IPv4 packet exchange ({n:,} instructions)')
        for name in ['rv32_abi.c','rv32_bridge.dgn','native_ble.c']:
            for target,suffix in [('esp32c3-ram','bin'),('rv32-ram','elf')]:
                out=t/(name+'.'+suffix)
                build(ROOT/'tests/embedded'/name,out,target);m,n=run(out)
                assert m.get(0x10000000)==0x42,(name,target,m.get(0x10000000))
                print(f'PASS {target} {name} ({n:,} instructions)')
        for target,suffix in [('esp32c3-ram','bin'),('rv32-ram','elf')]:
            p=Peer();out=t/('dragon.'+suffix)
            build(ROOT/'tests/embedded/native_tcp_dragon.dgn',out,target);m,n=run(out,hook=p.hook)
            assert m.get(0x10000000)==0x42,(target,m.get(0x10000000))
            assert p.messages[-2]==b'\x30\x0c\x00\x05helloworld'
            print(f'PASS {target} Dragon source to native TCP/MQTT ({n:,} instructions)')
        missing=t/'missing.c';missing.write_text('#include <NativeTCP.h>\nint main(void){TCP_config(1);return DN_connect(0,"1.2.3.4",80);}')
        out=t/'missing.bin'
        failed=subprocess.run([ROOT/'dragon','-c',missing,'--target','esp32c3-ram','-o',out],cwd=ROOT,env={**os.environ,'PATH':'','DRAGON_HOME':str(ROOT)},capture_output=True,text=True)
        assert failed.returncode and not out.exists() and 'undefined RV32 C function' in failed.stderr+failed.stdout
        print('PASS missing native link provider fails compilation (no silent ESP-AT fallback)')
        # Retain the complete existing AVR protocol fixtures, on the new backend.
        for name in ['mqtt','websocket']:
            src=t/(name+'.c');s=(ROOT/'tests/embedded'/(name+'.c')).read_text()
            src.write_text(s.replace('#include <avr/io.h>','').replace('ESP_','DN_').replace('PORTB=','*(volatile uint32_t*)0x10000000='))
            out=t/(name+'.bin');build(src,out,'esp32c3-ram');m,n=run(out)
            assert m.get(0x10000000)==0x42,(name,m.get(0x10000000))
            print(f'PASS {name} full protocol fixture without AT ({n:,} instructions)')
if __name__=='__main__':main()
