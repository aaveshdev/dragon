"""Generated AVR firmware protocol regressions; no host C compiler used.
CPU model + fake devices, not a timing simulator or physical board validation."""
import pathlib,tempfile,struct,os,subprocess,collections,binascii
from arm32_ffi import decode_hex
from avrc_model import run
from embedded_cpp import xtmodel
ROOT=pathlib.Path(__file__).resolve().parents[1]
D=pathlib.Path(os.environ.get('DRAGON_TEST_COMPILER',ROOT/'dragon'))
def build(src,out,ok=True):
    p=subprocess.run([D,'-c',src,'--target','avr-uno','-o',out],env=dict(os.environ,PATH='',DRAGON_HOME=str(ROOT)),capture_output=True,timeout=120)
    assert (p.returncode==0)==ok,(src,p.returncode,p.stdout,p.stderr)
    if ok:return decode_hex(out)
    assert not out.exists()
class Card:
    def __init__(self, blocks=None):
        self.blocks=blocks;self.address=0
        self.selected=False;self.cmd=[];self.response=collections.deque();self.last=255
        self.history=[];self.config=[];self.writing=False;self.bytes=[];self.written=None
    def write(self,a,v,mem):
        if a==0x28:self.config.append(v)
        if a==0x25:
            if v:
                self.selected=False;self.cmd=[];self.response.clear()
                self.writing=False
            else:self.selected=True
        if a!=0x4e:return
        self.last=255
        if not self.selected:return
        if self.response:
            self.last=self.response.popleft();return
        if self.writing:
            if not self.bytes:
                if v==0xfe:self.bytes.append(v)
            else:
                self.bytes.append(v)
                if len(self.bytes)==515:
                    data=bytes(self.bytes[1:513])
                    assert int.from_bytes(bytes(self.bytes[-2:]),'big')==binascii.crc_hqx(data,0)
                    self.written=data;
                    if self.blocks is not None:self.blocks[self.address]=data
                    self.writing=False;self.response.extend([5,0,0,255])
            return
        if not self.cmd:
            if 0x40<=v<=0x7f:self.cmd=[v]
            return
        self.cmd.append(v)
        if len(self.cmd)<6:return
        c=self.cmd[0]-0x40;n=int.from_bytes(bytes(self.cmd[1:5]),'big');crc=self.cmd[-1];self.cmd=[]
        self.history.append((c,n))
        if c==0:assert crc==0x95;self.response.extend([1])
        elif c==8:assert crc==0x87 and n==0x1aa;self.response.extend([1,0,0,1,0xaa])
        elif c==55:self.response.extend([1])
        elif c==41:self.response.extend([0])
        elif c==58:self.response.extend([0,0xc0,0xff,0x80,0])
        elif c==17:
            data=bytes(range(256))*2 if self.blocks is None else self.blocks.get(n,bytes(512));crc=binascii.crc_hqx(data,0)
            if n==9 and self.blocks is None:crc^=1
            self.response.extend([0,255,0xfe,*data,crc>>8,crc&255])
        elif c==24:self.address=n;self.response.extend([0]);self.writing=True;self.bytes=[]
        else:raise AssertionError((c,n))
    def read(self,a,mem):
        if a==0x4e:return self.last
class Panel:
    def __init__(self):
        self.spi=[];self.pins=[];self.eeprom=bytearray([255])*1024;self.writes=[];self.commit=False
    def write(self,a,v,m):
        if a==0x4e:self.spi.append(v)
        if a==0x28:self.pins.append((m[0x2b],v))
        if a==0x3f:
            address=m[0x41]|m[0x42]<<8
            if v&1:m[0x40]=self.eeprom[address];m[0x3f]&=~1
            if v&4:self.commit=True
            if v&2:
                assert self.commit
                self.eeprom[address]=m[0x40];self.writes.append((address,m[0x40]))
                self.commit=False;m[0x3f]&=~6
    def read(self,a,m):
        if a==0x4d:return 128 # transfer complete
class TWI:
    def __init__(self):
        self.started=False;self.phase='';self.ptr=0;self.history=[]
        self.reg=bytearray([0x56,0x34,0x12,4,0x29,2,0x24]+[0]*8+[0x80])
    def write(self,a,v,m):
        if a!=0xbc or not v&128:return
        if v&16:
            self.started=False;self.phase='';m[0xbc]&=~16;self.history.append('STOP');return
        if v&32:
            m[0xb9]=0x10 if self.started else 8
            self.history.append('RESTART' if self.started else 'START')
            self.started=True;self.phase='address';return
        if self.phase=='address':
            addr=m[0xbb]>>1;reading=m[0xbb]&1
            self.history.append((addr,reading))
            if addr!=0x68:m[0xb9]=0x48 if reading else 0x20
            else:m[0xb9]=0x40 if reading else 0x18
            self.phase='read' if reading else 'reg';return
        if self.phase=='reg':
            self.ptr=m[0xbb];self.phase='write';m[0xb9]=0x28;return
        if self.phase=='write':
            self.reg[self.ptr]=m[0xbb];self.ptr+=1;m[0xb9]=0x28;return
        if self.phase=='read':
            m[0xbb]=self.reg[self.ptr];self.ptr+=1;m[0xb9]=0x50 if v&64 else 0x58;return
        raise AssertionError(self.phase)
class Displays:
    def __init__(self):
        self.pins=[0]*20;self.lcd=[];self.matrix=[];self.bits=[]
    def write(self,a,v,m):
        if a!=0x28:return
        pin=m[0x2b];old=self.pins[pin];self.pins[pin]=v
        if pin==2 and old==0 and v==1:
            self.lcd.append((self.pins[1],sum(self.pins[i+3]<<i for i in range(4))))
        if pin==8 and old==0 and v==1 and self.pins[9]==0:self.bits.append(self.pins[7])
        if pin==9 and old==0 and v==1 and self.bits:
            assert len(self.bits)==16,len(self.bits)
            self.matrix.append((sum(b<<(7-i) for i,b in enumerate(self.bits[:8])),sum(b<<(7-i) for i,b in enumerate(self.bits[8:]))))
            self.bits=[]
def main():
    with tempfile.TemporaryDirectory() as td:
        t=pathlib.Path(td)
        for name in ('esp_protocol','uart'):
            words=build(ROOT/'tests/embedded'/f'{name}.c',t/f'{name}.hex')
            m,n=run(words,limit=10_000_000)
            assert m[0x25]==0x42,(name,m[0x25],n)
            print(f'PASS {name}: generated AVR instructions ({n:,} steps)')
        card=Card()
        words=build(ROOT/'tests/embedded/sd_protocol.c',t/'sd.hex')
        m,n=run(words,limit=10_000_000,read_hook=card.read,write_hook=card.write)
        assert m[0x2b]==0x42,(m[0x2b],card.history,n)
        assert card.history==[(0,0),(8,0x1aa),(55,0),(41,0x40000000),(58,0),(17,7),(24,8),(17,9)]
        assert card.config==[3,0] and card.written[17]==99 and card.written[18]==18
        print(f'PASS SDHC init/read/write/CRC rejection against SPI model ({n:,} steps)')
        panel=Panel()
        words=build(ROOT/'tests/embedded/display_eeprom.c',t/'panel.hex')
        assert any(words[i:i+2]==(0x9afa,0x9af9) for i in range(len(words)-1))
        m,n=run(words,limit=10_000_000,read_hook=panel.read,write_hook=panel.write)
        assert m[0x25]==0x42,(m[0x25],panel.writes,n)
        assert panel.spi[:16]==[0xef,0xdf,0xbf,0x7f]+[255]*12,panel.spi[:16]
        assert panel.spi[16:64]==[255]*48
        assert panel.spi[64:80]!=[255]*16
        assert panel.writes==[(42,99),(42,100)],panel.writes
        print(f'PASS HUB12 row scan, text, EEPROM bounds/wear-saving/adjacent SBI ({n:,} steps)')
        displays=Displays()
        words=build(ROOT/'tests/embedded/lcd_matrix.c',t/'lcd.hex')
        m,n=run(words,write_hook=displays.write)
        assert m[0x25]==0x42,(m[0x25],n)
        assert displays.lcd[:4]==[(0,3),(0,3),(0,3),(0,2)]
        seq=displays.lcd[4:]
        assert len(seq)%2==0
        cmds=[(seq[i][0],(seq[i][1]<<4)|seq[i+1][1]) for i in range(0,len(seq),2)]
        assert cmds==[(0,0x28),(0,8),(0,1),(0,6),(0,12),(0,0xc0),(1,65),(0,8)],cmds
        assert displays.matrix==[(12,0),(15,0),(9,0),(11,7),(10,1)]+[(i,0) for i in range(1,9)]+[(12,1),(3,0x81),(10,15),(12,0)],displays.matrix
        print(f'PASS LCD four-bit command/data and MAX7219 16-bit register frames ({n:,} steps)')
        twi=TWI()
        words=build(ROOT/'tests/embedded/i2c_servo.c',t/'i2c.hex')
        m,n=run(words,limit=10_000_000,write_hook=twi.write)
        assert m[0x25]==0x42,(m[0x25],twi.history,n)
        assert 'RESTART' in twi.history and twi.reg[:7]==bytes([9,8,7,5,1,3,0x24]) and twi.reg[15]==0
        print(f'PASS I2C repeated START, NACK, buffer limits, RTC date and Timer1 servo scheduling ({n:,} steps)')
        for name in ('arith_ptr','shifts_ops','structs_funcs'):
            words=build(ROOT/'tests/avrc'/f'{name}.c',t/f'{name}.hex')
            output=bytearray();expected=(ROOT/'tests/avrc'/f'{name}.out').read_bytes()
            def uart_write(a,v,m):
                if a==0xc6:output.append(v)
            def uart_read(a,m):
                if a==0xc0:return 0x60
            m,n=run(words,read_hook=uart_read,write_hook=uart_write,stop=lambda m:len(output)>=len(expected))
            assert output==expected,name
        print('PASS three existing C language fixtures: exact serial output in CPU model')
        files=sorted((ROOT/'examples'/'avr-native').glob('*.dgn'))
        assert len(files)>=9
        for file in files:
            build(file,t/(file.stem+'.hex'))
        print('PASS all AVR native-header Dragon examples compile with empty PATH')
        src=t/'bad.dgn';src.write_text('import "avr/native"\nimport "ESP8266_AT.h"\nimport "BluetoothSerial.h"\nfunc setup() {}\nfunc loop() {}')
        build(src,t/'bad.hex',False)
        src.write_text('import "avr/native"\nimport "DMD.h"\nimport "SPI.h"\nfunc setup() {}\nfunc loop() {}')
        build(src,t/'bad.hex',False)
        print('PASS conflicting UART/SPI driver imports rejected')
        gpio=ROOT/'examples'/'esp8266'/'gpio.dgn';elf=t/'gpio.elf';image=t/'gpio.bin'
        def xtbuild(target,out):
            p=subprocess.run([D,'-c',gpio,'--target',target,'--load-address','0x40100000','--stack-address','0x3fffc000','-o',out],env=dict(os.environ,PATH='',DRAGON_HOME=str(ROOT)),capture_output=True,timeout=60)
            assert p.returncode==0,p.stderr
        xtbuild('esp8266-ram',elf);xtbuild('esp8266-image',image)
        mem=xtmodel(elf,{0x60000318:32,0x6000083c:0xffffffff,0x60000840:0xffffffff})
        assert mem[0x60000310]==16 and mem[0x60000304]==16 and mem[0x60000314]==32
        assert mem[0x6000083c]==0xfffffe0f and mem[0x60000840]==0xfffffe8f
        data=image.read_bytes();assert data[:4]==bytes([0xe9,1,2,0x40]) and len(data)%16==0
        entry,addr,n=struct.unpack_from('<III',data,4);assert entry==addr==0x40100000 and n%4==0
        checksum=0xef
        for b in data[16:16+n]:checksum^=b
        assert data[-1]==checksum and not any(data[16+n:-1])
        assert data[16:16+n].rstrip(b'\0')==elf.read_bytes()[4096:].rstrip(b'\0')
        print('PASS ESP8266 GPIO machine instructions and ROM image framing/checksum')
if __name__=='__main__':main()
