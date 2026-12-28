"""Native emitted AVR instruction tests; no physical hardware claim."""
import pathlib,tempfile,struct
from embedded_peripherals import ROOT,D,build,Card
from avrc_model import run
from embedded_cpp import thumbmodel,xtmodel
from embedded_headers import call
def fat_volume():
    # MBR partition with two FATs and one-sector clusters, sparse generated medium.
    base=2048;reserved=32;fsize=600;clusters=66000;total=reserved+2*fsize+clusters
    data=base+reserved+2*fsize
    mbr=bytearray(512);mbr[450]=0x0c;struct.pack_into('<II',mbr,454,base,total);mbr[510:]=b'\x55\xaa'
    b=bytearray(512);b[0:3]=b'\xeb\x58\x90';struct.pack_into('<H',b,11,512);b[13]=1
    struct.pack_into('<H',b,14,reserved);b[16]=2;b[21]=0xf8
    struct.pack_into('<I',b,32,total);struct.pack_into('<I',b,36,fsize);struct.pack_into('<I',b,44,2);struct.pack_into('<HH',b,48,1,6);b[510:]=b'\x55\xaa'
    fat=bytearray(512)
    for i,c in enumerate([0x0ffffff8,0xffffffff,0x0fffffff,0x0fffffff,7,0x0fffffff,0x0ffffff7,0x0fffffff,0x0fffffff]):
        struct.pack_into('<I',fat,i*4,c)
    def ent(name,attr,c,size):
        e=bytearray(32);e[:11]=name;e[11]=attr;struct.pack_into('<H',e,20,c>>16);struct.pack_into('<H',e,26,c&65535);struct.pack_into('<I',e,28,size);return e
    def directory(*entries):return b''.join(entries).ljust(512,b'\0')
    root=directory(ent(b'DIR        ',16,3,0),ent(b'EMPTY   TXT',32,0,0),ent(b'READONLYBIN',33,4,3),ent(b'BROKEN  TXT',32,6,1024),ent(b'FULL    TXT',32,8,512))
    sub=directory(ent(b'LOG     TXT',32,4,515))
    hint=bytearray(512);struct.pack_into('<I',hint,0,0x41615252);struct.pack_into('<III',hint,484,0x61417272,65000,9);struct.pack_into('<I',hint,508,0xaa550000)
    blocks={0:bytes(mbr),base:bytes(b),base+1:bytes(hint),base+7:bytes(hint),base+reserved:bytes(fat),base+reserved+fsize:bytes(fat),
            data:root,data+1:sub,data+2:b'A'+bytes(510)+b'Z',data+4:bytes(512),data+5:b'xyz'+bytes(509),data+6:bytes(511)+b'Z'}
    return blocks,data
def main():
    with tempfile.TemporaryDirectory() as tmp:
        t=pathlib.Path(tmp)
        for name in ("mqtt","websocket","sensors_extra","can"):
            m,n=run(build(ROOT/"tests/embedded"/(name+".c"),t/(name+".hex")),limit=10_000_000)
            assert m[0x25]==0x42,(name,m[0x25],n)
            print(f"PASS {name} generated protocol instructions ({n:,} steps)")
        blocks,data=fat_volume();card=Card(blocks)
        original=dict(blocks)
        m,n=run(build(ROOT/'tests/embedded/fat32.c',t/'fat.hex'),limit=70_000_000,read_hook=card.read,write_hook=card.write)
        assert m[0x2b]==0x42,(m[0x2b],n,card.history)
        assert blocks[data+5][:4]==b'xy!\0'
        assert all(blocks[k]==v for k,v in original.items() if k not in {data,data+1,data+5,2080,2680,2049,2055})
        assert blocks[2080]==blocks[2680]
        assert struct.unpack_from('<I',blocks[2080],8*4)[0]==10
        assert struct.unpack_from('<I',blocks[2080],9*4)[0]==0x0fffffff
        assert struct.unpack_from('<I',blocks[2080],10*4)[0]==0x0fffffff
        assert blocks[data+7][:3]==b'AB\0' and blocks[data+8][:2]==b'X\0'
        assert struct.unpack_from('<II',blocks[2049],488)==(0xffffffff,0xffffffff)
        assert blocks[2049]==blocks[2055]
        src=t/'native.dgn'
        src.write_text('import "arduino"\npin_mode(18, OUTPUT)\ndigital_write(18,HIGH)\npin_mode(19,INPUT_PULLUP)\nreg_write32(0x3ffe9000,digital_read(19))\n')
        out=t/'esp32.elf';call(src,out,'esp32-ram',['--load-address','0x40080000','--stack-address','0x3ffb8000'])
        mem=xtmodel(out,{0x3ff4403c:1<<19})
        assert mem[0x3ff44024]==1<<18 and mem[0x3ff44008]==1<<18 and mem[0x3ff49074]==0x2700 and mem[0x3ffe9000]==1
        print('PASS classic ESP32 GPIO matrix and input/output in Xtensa model')
        src.write_text('import "arduino"\npin_mode(45,OUTPUT)\ndigital_write(45,HIGH)\npin_mode(0,INPUT_PULLUP)\nreg_write32(0x20004000,digital_read(0))\n')
        out=t/'stm.elf';call(src,out,'stm32f103-ram')
        mem=thumbmodel(out,{0x40010808:1})
        assert mem[0x40021018]==20 and mem[0x40011004]==0x200000 and mem[0x40011010]==1<<13 and mem[0x40010800]==8 and mem[0x20004000]==1
        print('PASS STM32F103 GPIO APB2 enable, CRL/CRH and BSRR in Thumb model')
        src.write_text('pwm_begin(2,16,999)\npwm_duty(2,500)\npwm_attach(3)\npwm_duty(3,250)\npwm_duty(2,-1)\npwm_duty(3,1001)\nreg_write32(0x20008000,adc_read(26))\n')
        out=t/'pico.elf';call(src,out,'rp2040-ram')
        mem=thumbmodel(out,{0x4000c008:0x4121,0x4004c004:2345})
        assert mem[0x40050014]==1 and mem[0x40050024]==999 and mem[0x40050020]==(250<<16)|500 and mem[0x20008000]==2345
        print('PASS RP2040 dual PWM compare and ADC register sequence in Thumb model')

        print(f'PASS FAT32 MBR, nested 8.3 directories, fragmented file seek/read/overwrite, create/append, mirrored FAT and FSInfo, EOF, bad cluster and read-only flag ({n:,} instructions)')
if __name__=='__main__':main()
