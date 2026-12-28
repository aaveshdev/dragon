"""Host module and optimized-code checks. Run from an extracted tree."""
import ctypes, ctypes.util, datetime, hashlib, hmac, json, os, random, shutil, socket, struct
import sys, traceback
import base64
import subprocess as sp, tempfile, threading, uuid, wave, zipfile, zlib
from pathlib import Path
if not __debug__:raise SystemExit("Run without -O")
root=Path(__file__).resolve().parents[1]
compiler=root/'dragon'
manifest=json.loads((root/'tests/host_exports.json').read_text())

def run(src,expected=None):
    path=tmp/'probe.dgn'
    path.write_text(src)
    env=dict(os.environ,PATH=os.environ.get('DRAGON_TEST_PATH',''),DRAGON_HOME=str(root),DGN_DISK=str(tmp/'disk.bin'),
             DRAGON_RUNTIME='/missing',CC='/missing',DRAGON_PACKAGES='',NO_PROXY='*',no_proxy='*')
    for cmd in [[compiler,'-c',path,'-o',tmp/'probe'],[tmp/'probe']]:
        p=sp.run(cmd,env=env,cwd=tmp,capture_output=True,timeout=30,text=True)
        assert p.returncode==0,(cmd,p.returncode,p.stdout[-500:],p.stderr[-500:])
    lines=p.stdout.splitlines()
    if expected is not None:
        assert lines==expected, ([(i,x,y) for i,(x,y) in enumerate(zip(lines,expected)) if x!=y][:6],len(lines),len(expected),lines[:2])
    return lines

def registry():
    src=[]; expected=[]
    for name,names in manifest.items():
        src.append(f'import "{name}"')
        for key in names:
            src.append(f'showln("{name}.{key}",typeof({name}["{key}"]))')
            expected.append(name+'.'+key+' '+('number' if key.isupper() else 'function'))
    run('\n'.join(src),expected)
    print('PASS',len(expected),'public names and types across',len(manifest),'host modules')
    run('''import "math" as nums
import "crypto"
import "json"
var calc=nums.sqrt
func apply(f,x) {return f(x)}
showln(calc(49),apply(crypto.sha256,"abc"),json["encode"]([1,2]))
var other=nums
showln(other.cos(0),typeof(other),other.PI)
''',['7 '+hashlib.sha256(b'abc').hexdigest()+' [1,2]','1 map 3.141592653589793'])

def core():
    lines=run(r'''import "file"
import "path"
import "time"
import "os"
import "uuid"
import "base64"
import "net"
showln(file.mkdir("tmp"),file.mkdir("tmp"),path.resolve(".")==os.cwd(),path.resolve("missing"))
showln(file.write_bytes_slice("tmp/x",[1,0,255,4],1,3),file.read_bytes("tmp/x"))
showln(file.write_bytes_slice("tmp/x","abc",2,1),file.size("tmp/x"),file.delete("tmp/x"),file.rmdir("tmp"))
showln(path.basename("dir\\a.b"),path.dirname("dir\\a.b"),path.extname(".hidden"))
showln(net.utf8_decode([13,65,0,66,67],1,4),net.utf8_decode(net.utf8_encode("中🙂")),net.f64_from(net.f64_bytes(-3.25)))
showln(base64.decode("/w=="),base64.decode("YQ=="),base64.decode("invalid"))
showln(time.date_now().str)
showln(time.date().timestamp)
showln(uuid.v4())
showln(uuid.v4())
''')
    assert lines[:6]==['True True True null','True [0, 255]','False 2 True True','a.b dir .hidden','AB 中🙂 -3.25','� a null'],lines
    assert abs(datetime.datetime.strptime(lines[6],'%Y-%m-%d %H:%M:%S').timestamp()-int(lines[7]))<3
    assert lines[8]!=lines[9] and all(uuid.UUID(x).version==4 for x in lines[8:])
    print('PASS file, path, time, OS, UUID, base64, UTF-8 and f64')
def crypto():
    lines=run('''import "crypto"
showln(crypto.sha256("abc"))
showln(crypto.sha512([97,98,99]))
showln(crypto.md5(""))
showln(crypto.hmac_sha256("key","abc"))
showln(crypto.pbkdf2("abc","salt",2048,33))
var k=crypto.random_bytes()
var msg=[0,255,1,3,0]
var data=crypto.aes_encrypt(msg,k)
showln(len(k),len(data),crypto.aes_decrypt(data,k))
data[2]=data[2]^1
try {showln(crypto.aes_decrypt(data,k))} catch(e) {showln(e)}
showln(crypto.aes_decrypt(crypto.aes_encrypt([],k),k))
''',[hashlib.sha256(b'abc').hexdigest(),hashlib.sha512(b'abc').hexdigest(),hashlib.md5(b'').hexdigest(),
     hmac.digest(b'key',b'abc','sha256').hex(),str(list(hashlib.pbkdf2_hmac('sha256',b'abc',b'salt',2048,33))),
     '32 33 [0, 255, 1, 3, 0]','AES Decryption failed','[]'])
    print('PASS OpenSSL digests, HMAC, PBKDF2, random, GCM round trips and tamper rejection')

def documents():
    rng=random.Random(91)
    big=bytes(rng.randrange(7) for _ in range(300000))
    with zipfile.ZipFile(tmp/'b.zip','w') as z:
        z.writestr('big',big,compress_type=zipfile.ZIP_DEFLATED)
        z.writestr('stored',big[:5000],compress_type=zipfile.ZIP_STORED)
    run('''import "zip"
import "crypto"
showln(crypto.sha256(zip.read_bytes("b.zip","big")),len(zip.read_bytes("b.zip","stored")),zip.info("b.zip","big").size)
''',[hashlib.sha256(big).hexdigest()+' 5000 300000'])
    with zipfile.ZipFile(tmp/'a.zip','w') as z:
        z.writestr('abc','Hello',compress_type=zipfile.ZIP_DEFLATED)
        z.writestr('bin',b'\0\xff')
        z.writestr('dir/',b'')
    run('''import "xml"
import "zip"
import "file"
var doc=xml.parse("<r xmlns:x='urn:x'><x:p a='&amp;'>1<b>2</b>3</x:p><b/></r>")
var child=xml.find(doc,"x:p")
showln(child.local,child.ns,child.text,child.inner_text,xml.attr(child,"a"),len(xml.find_all(doc,"b")))
try {xml.parse("<a></b>")} catch(e) {showln("invalid")}
showln(zip.list("a.zip"),zip.exists("a.zip","bin"),zip.info("a.zip","dir/").is_dir)
showln(zip.read_string("a.zip","abc"),zip.read_bytes("a.zip","bin"))
showln(zip.extract("a.zip","bin","out"),file.read_bytes("out"))
try {zip.read_string("a.zip","bad")} catch(e) {showln("missing")}
''',['p urn:x 13 123 & 2','invalid','[abc, bin, dir/] True True','Hello [0, 255]','True [0, 255]','missing'])
    print('PASS XML namespaces, mixed content, errors and all six ZIP operations')

def memory():
    (tmp/'disk.bin').write_bytes(bytes(1024))
    run('''import "struct"
import "mem"
import "hw"
import "disk"
import "ffi"
var crt=ffi.loadlib("libc.so.6")
showln(ffi.loadlib_call(crt,"strdup","dragon"))
showln(struct.def("v",[["f32","x"],["float","y"]]))
var v=struct.create("v")
struct.set(v,"x",2.5)
showln(struct.get(v,"x"))
var buf=mem.alloc(16)
var addr=mem.addr(buf)
mem.write_int(buf,0,123456)
mem.write_float(addr,4,-1.5)
showln(mem.read_byte(buf,0),mem.read_int(buf,0),mem.read_float(addr,4),mem.read_mem_int(addr,0))
mem.write_byte(buf,16,1)
showln(mem.read_byte(buf,16))
var p=hw.alloc(1024,64)
hw.poke8(p,255)
hw.poke16(p+1,256)
hw.poke32(p+3,4294967295)
hw.poke64(p+7,-9)
showln(p%64,hw.peek8(p),hw.peek16(p+1),hw.peek32(p+3),hw.peek64(p+7))
hw.memset(p,0,512)
hw.poke_str(p,"dragon")
hw.memcpy(p+512,p,512)
showln(disk.size(),disk.write_from(0,1,p+512),disk.read_to(0,1,p),hw.peek_str(p,6))
showln(disk.write(1,"test"),disk.read(1,1).trim(),disk.write(2,"no"))
hw.free(p)
''',['dragon','8','2.5','64 123456 -1.5 123456','null','0 255 256 4294967295 -9','2 True True dragon','True test False'])
    print('PASS struct, memory, FFI, aligned allocation and image-backed disk bounds')

def optimized():
    rng=random.Random(7201)
    ds=[1,2,3,5,7,17,31,63,97,127,128,255,65537,1000003,2147483647]+[rng.randrange(3,2**31) for _ in range(32)]
    xs=[-2**63,2**63-1,-1,0,1]+[rng.randrange(-2**63,2**63) for _ in range(32)]
    # Runtime arguments prevent constant folding of the remainders.
    src=['func check(x) {']+[f'showln(x%{d})' for d in ds]+['}']+[f'check({x})' for x in xs]
    run('\n'.join(src),[str((abs(x)%d)*(-1 if x<0 else 1)) for x in xs for d in ds])
    words=[''.join(rng.choices('abcé中🙂',k=i)) for i in range(260)]
    run('\n'.join(f'showln(len("{w}"))' for w in words),[str(len(w)) for w in words])
    print('PASS signed remainder matrix and UTF-8 vector tails')

def media():
    from PIL import Image
    image=Image.new("RGBA",(3,2),(255,0,0,255))
    image.save(tmp/'x.png')
    image.save(tmp/'x.webp',lossless=True)
    (tmp/'input.z').write_bytes(zlib.compress(b'dragon'))
    with wave.open(str(tmp/'x.wav'),'wb') as w:
        w.setparams((1,2,8000,0,'NONE',''))
        w.writeframes(struct.pack('<4h',17,18,19,20))
    shutil.copyfile(root/'app/hosts/MaterialIcons-Regular.ttf',tmp/'test.ttf')
    run('''import "hw"
import "file"
import "font"
import "pdf"
func loadData(name,p) {
    var data=file.read_bytes(name)
    var i=0
    while i<len(data) {hw.poke8(p+i,data[i]) i=i+1}
    return i
}
var p=hw.alloc(4096)
var out=p+2048
var size=loadData("input.z",p)
showln(hw.inflate(p,size,out,32),hw.peek_str(out,6))
hw.poke32(p,16843009)
hw.png_unfilter(p,3,1,1)
showln(hw.peek8(p+1),hw.peek8(p+2),hw.peek8(p+3))
hw.poke_str(p,"pass")
hw.poke_str(p+10,"salt")
showln(hw.pbkdf2_sha1(p,4,p+10,4,out),hw.peek32(out))
size=loadData("x.png",p)
showln(hw.img_info(p,size,out),hw.peek32(out),hw.peek32(out+4),hw.img_decode(p,size,out,6),hw.peek32(out))
size=loadData("x.wav",p)
var sound=hw.aud_open(p,size,out)
showln(hw.peek32(out),hw.peek32(out+4),hw.aud_read(sound,out,2),hw.peek16(out))
showln(hw.aud_seek(sound,1),hw.aud_read(sound,out,1),hw.peek16(out),hw.aud_close(sound))
hw.free(p)
var f=font.load("test.ttf")
var g=font.load_bytes("Test",file.read_bytes("test.ttf"))
showln(f.family==g.family,font.measure(f,"AB",16)>0,font.line_height(f,16)>0,font.char_width(g,"A",16)>0)
var doc=pdf.create()
pdf.register_font(doc,f,"custom")
var page=pdf.add_page(doc)
pdf.draw_text(page,"Dragon",10,200,{"size":16})
pdf.draw_text(page,"X",10,100,{"font":"custom"})
pdf.draw_rect(page,20,40,10,10,1,0,0)
pdf.draw_image(page,file.read_bytes("x.png"),50,50,30,20)
pdf.draw_line(page,10,10,80,80)
pdf.add_page(doc,500,500)
showln(file.write_bytes("test.pdf",pdf.save(doc)))
''',['6 dragon','1 2 3','0 '+str(int.from_bytes(hashlib.pbkdf2_hmac('sha1',b'pass',b'salt',4096,32)[:4],'little')),
     '0 3 2 0 4294901760','8000 1 2 17','0 1 18 0','True True True True','True'])
    pdf=(tmp/'test.pdf').read_bytes()
    assert pdf.startswith(b'%PDF-') and b'%%EOF' in pdf
    if shutil.which('pdftotext'):
        assert b'Dragon' in sp.check_output(['pdftotext',tmp/'test.pdf','-'])
    print('PASS font metrics, PDF text and images, inflate, PNG, WebP and PCM audio')

def webp():
    from PIL import Image
    Image.new("RGBA",(3,2),(255,0,0,255)).save(tmp/'x.webp',lossless=True)
    run('''import "hw"
import "file"
var p=hw.alloc(4096)
var out=p+2048
var data=file.read_bytes("x.webp")
var i=0
while i<len(data) {hw.poke8(p+i,data[i]) i=i+1}
showln(hw.webp_info(p,len(data),out),hw.peek32(out),hw.peek32(out+4),hw.webp_decode(p,len(data),out,6,3),hw.peek32(out))
hw.free(p)
''',['0 3 2 0 4294901760'])
    print('PASS WebP')

def codecs():
    # A 0.1 s tone in MP3 and Ogg Vorbis, and a two-frame GIF.
    (tmp/'x.mp3').write_bytes(base64.b64decode(
        'SUQzBAAAAAAACgAAAAAAAAAAAAD/4zjAAAAAAAAAAAAASW5mbwAAAA8AAAAEAAAB+ACSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpK2'
        'tra2tra2tra2tra2tra2tra2tra2tra229vb29vb29vb29vb29vb29vb29vb29vb2/////////////////////////////////8A'
        'AAAATGF2ZiBsYW1lAAAAAAAAAAAAAAAAJAOgAAAAAAAAAfg4SoimAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAD/4xjEAArwBtW5QQAC/0dw22AGD4Pg+9QIAgcg+D5/E4Pg+iCBxEHwffgg67/DHAb9IY5d/OdPu6UmhzhZxDf8'
        'ZUQlHKELf4P/4xjEDxCZQpABlFAAbwfqB7kAGXEScA+JgOZHWB3qYe+AaAJAKisIoLr/8hHoqkQ+Hxpv//kKA0JQkDX/iU6DSuV7'
        'fJTLZqX/4xjEBw55CqABmUAAP//09vcblsefWK///Pv+cPTBF9CAMyCQcDr/9g4MhKASE4Oi1k//wlQno1ksVZ/zpWdXTEFNRTMu'
        'MTD/4xjECAAAA0gBwAAAMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVU='))
    (tmp/'x.ogg').write_bytes(base64.b64decode(
        'T2dnUwACAAAAAAAAAAAAAAAAAAAAAOEUWLYBHgF2b3JiaXMAAAAAAUAfAAAAAAAAgFcAAAAAAACZAU9nZ1MAAAAAAAAAAAAAAAAA'
        'AAEAAADSMjkZCzD///////////+1A3ZvcmJpcwYAAABmZm1wZWcBAAAAFgAAAGVuY29kZXI9TGF2YyBsaWJ2b3JiaXMBBXZvcmJp'
        'cxJCQ1YBAAABAAxSFCElGVNKYwiVUlIpBR1jUFtHHWPUOUYhZBBTiEkZpXtPKpVYSsgRUlgpRR1TTFNJlVKWKUUdYxRTSCFT1jFl'
        'oXMUS4ZJCSVsTa50FkvomWOWMUYdY85aSp1j1jFFHWNSUkmhcxg6ZiVkFDpGxehifDA6laJCKL7H3lLpLYWKW4q91xpT6y2EGEtp'
        'wQhhc+211dxKasUYY4wxxsXiUyiC0JBVAAABAABABAFCQ1YBAAoAAMJQDEVRgNCQVQBABgCAABRFcRTHcRxHkiTLAkJDVgEAQAAA'
        'AgAAKI7hKJIjSZJkWZZlWZameZaouaov+64u667t6roOhIasBADIAAAYhiGH3knMkFOQSSYpVcw5CKH1DjnlFGTSUsaYYoxRzpBT'
        'DDEFMYbQKYUQ1E45pQwiCENInWTOIEs96OBi5zgQGrIiAIgCAACMQYwhxpBzDEoGIXKOScggRM45KZ2UTEoorbSWSQktldYi55yU'
        'TkompbQWUsuklNZCKwUAAAQ4AAAEWAiFhqwIAKIAABCDkFJIKcSUYk4xh5RSjinHkFLMOcWYcowx6CBUzDHIHIRIKcUYc0455iBk'
        'DCrmHIQMMgEAAAEOAAABFkKhISsCgDgBAIMkaZqlaaJoaZooeqaoqqIoqqrleabpmaaqeqKpqqaquq6pqq5seZ5peqaoqp4pqqqp'
        'qq5rqqrriqpqy6ar2rbpqrbsyrJuu7Ks256qyrapurJuqq5tu7Js664s27rkearqmabreqbpuqrr2rLqurLtmabriqor26bryrLr'
        'yratyrKua6bpuqKr2q6purLtyq5tu7Ks+6br6rbqyrquyrLu27au+7KtC7vourauyq6uq7Ks67It67Zs20LJ81TVM03X9UzTdVXX'
        'tW3VdW1bM03XNV1XlkXVdWXVlXVddWVb90zTdU1XlWXTVWVZlWXddmVXl0XXtW1Vln1ddWVfl23d92VZ133TdXVblWXbV2VZ92Vd'
        '94VZt33dU1VbN11X103X1X1b131htm3fF11X11XZ1oVVlnXf1n1lmHWdMLqurqu27OuqLOu+ruvGMOu6MKy6bfyurQvDq+vGseu+'
        'rty+j2rbvvDqtjG8um4cu7Abv+37xrGpqm2brqvrpivrumzrvm/runGMrqvrqiz7uurKvm/ruvDrvi8Mo+vquirLurDasq/Lui4M'
        'u64bw2rbwu7aunDMsi4Mt+8rx68LQ9W2heHVdaOr28ZvC8PSN3a+AACAAQcAgAATykChISsCgDgBAAYhCBVjECrGIIQQUgohpFQx'
        'BiFjDkrGHJQQSkkhlNIqxiBkjknIHJMQSmiplNBKKKWlUEpLoZTWUmotptRaDKG0FEpprZTSWmopttRSbBVjEDLnpGSOSSiltFZK'
        'aSlzTErGoKQOQiqlpNJKSa1lzknJoKPSOUippNJSSam1UEproZTWSkqxpdJKba3FGkppLaTSWkmptdRSba21WiPGIGSMQcmck1JK'
        'SamU0lrmnJQOOiqZg5JKKamVklKsmJPSQSglg4xKSaW1kkoroZTWSkqxhVJaa63VmFJLNZSSWkmpxVBKa621GlMrNYVQUgultBZK'
        'aa21VmtqLbZQQmuhpBZLKjG1FmNtrcUYSmmtpBJbKanFFluNrbVYU0s1lpJibK3V2EotOdZaa0ot1tJSjK21mFtMucVYaw0ltBZK'
        'aa2U0lpKrcXWWq2hlNZKKrGVklpsrdXYWow1lNJiKSm1kEpsrbVYW2w1ppZibLHVWFKLMcZYc0u11ZRai621WEsrNcYYa2415VIA'
        'AMCAAwBAgAlloNCQlQBAFAAAYAxjjEFoFHLMOSmNUs45JyVzDkIIKWXOQQghpc45CKW01DkHoZSUQikppRRbKCWl1losAACgwAEA'
        'IMAGTYnFAQoNWQkARAEAIMYoxRiExiClGIPQGKMUYxAqpRhzDkKlFGPOQcgYc85BKRljzkEnJYQQQimlhBBCKKWUAgAAChwAAAJs'
        '0JRYHKDQkBUBQBQAAGAMYgwxhiB0UjopEYRMSielkRJaCylllkqKJcbMWomtxNhICa2F1jJrJcbSYkatxFhiKgAA7MABAOzAQig0'
        'ZCUAkAcAQBijFGPOOWcQYsw5CCE0CDHmHIQQKsaccw5CCBVjzjkHIYTOOecghBBC55xzEEIIoYMQQgillNJBCCGEUkrpIIQQQiml'
        'dBBCCKGUUgoAACpwAAAIsFFkc4KRoEJDVgIAeQAAgDFKOSclpUYpxiCkFFujFGMQUmqtYgxCSq3FWDEGIaXWYuwgpNRajLV2EFJq'
        'LcZaQ0qtxVhrziGl1mKsNdfUWoy15tx7ai3GWnPOuQAA3AUHALADG0U2JxgJKjRkJQCQBwBAIKQUY4w5h5RijDHnnENKMcaYc84p'
        'xhhzzjnnFGOMOeecc4wx55xzzjnGmHPOOeecc84556CDkDnnnHPQQeicc845CCF0zjnnHIQQCgAAKnAAAAiwUWRzgpGgQkNWAgDh'
        'AACAMZRSSimllFJKqKOUUkoppZRSAiGllFJKKaWUUkoppZRSSimllFJKKaWUUkoppZRSSimllFJKKaWUUkoppZRSSimllFJKKaWU'
        'UkoppZRSSimllFJKKaWUUkoppZRSSimllFJKKaWUUkoppZRSSimllFJKKaWUUkoppZRSSimVUkoppZRSSimllFJKKaUAIN8KBwD/'
        'BxtnWEk6KxwNLjRkJQAQDgAAGMMYhIw5JyWlhjEIpXROSkklNYxBKKVzElJKKYPQWmqlpNJSShmElGILIZWUWgqltFZrKam1lFIo'
        'KcUaS0qppdYy5ySkklpLrbaYOQelpNZaaq3FEEJKsbXWUmuxdVJSSa211lptLaSUWmstxtZibCWlllprqcXWWkyptRZbSy3G1mJL'
        'rcXYYosxxhoLAOBucACASLBxhpWks8LR4EJDVgIAIQEABDJKOeecgxBCCCFSijHnoIMQQgghREox5pyDEEIIIYSMMecghBBCCKGU'
        'kDHmHIQQQgghhFI65yCEUEoJpZRSSucchBBCCKWUUkoJIYQQQiillFJKKSGEEEoppZRSSiklhBBCKKWUUkoppYQQQiillFJKKaWU'
        'EEIopZRSSimllBJCCKGUUkoppZRSQgillFJKKaWUUkooIYRSSimllFJKCSWUUkoppZRSSikhlFJKKaWUUkoppQAAgAMHAIAAI+gk'
        'o8oibDThwgMQAAAAAgACTACBAYKCUQgChBEIAAAAAAAIAPgAAEgKgIiIaOYMDhASFBYYGhweICIkAAAAAAAAAAAAAAAABE9nZ1MA'
        'BCADAAAAAAAAAAAAAAIAAABdbzW0BRYTEhoUipSZWeEVAPxiBAAAhBQJd8qY8jLeRZKWmd2NVwDwVAEAAAAEQi7NpxSWlpl9G68A'
        'QFUAAACAkEIqAzSOzFBYySsAGCYCQAAgzWbuT2RPo4JNbzMGAW7Hk+DM1xtYCgAAgAoq5kNPtiQB'))
    (tmp/'x.gif').write_bytes(base64.b64decode(
        'R0lGODlhAwACAIEAAP8AAAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQABAAAACwAAAAAAwACAAAIBgABCBwYEAAh+QQB'
        'BwABACwAAAAAAwACAIEAAP8AAAAAAAAAAAAIBgABCBwYEAA7'))
    run('''import "hw"
import "file"
var p=hw.alloc(8192)
var out=p+4096
func loadData(name) {
    var data=file.read_bytes(name)
    var i=0
    while i<len(data) {hw.poke8(p+i,data[i]) i=i+1}
    return i
}
for name in ["x.mp3","x.ogg"] {
    var size=loadData(name)
    var sound=hw.aud_open(p,size,out)
    var rate=hw.peek32(out) var channels=hw.peek32(out+4)
    var total=0 var loud=False
    while True {
        var got=hw.aud_read(sound,out,256)
        if got<=0 {break}
        var i=0
        while i<got {var v=hw.peek16(out+i*2) if v>1000 and v<32000 {loud=True} i=i+1}
        total=total+got
    }
    showln(rate,channels,total>=700,loud,hw.aud_close(sound))
}
var size=loadData("x.gif")
showln(hw.anim_info(p,size,out),hw.peek32(out),hw.peek32(out+4))
showln(hw.anim_frame(p,size,0,out,6),hw.peek32(out))
showln(hw.anim_frame(p,size,1,out,6),hw.peek32(out))
showln(hw.anim_frame(p,size,2,out,6))
hw.free(p)
''',['8000 1 True True 0']*2+['2 3 2','40 4294901760','70 4278190335','-1'])
    print('PASS MP3, Ogg Vorbis and GIF animation')

def websockets():
    # Inspect the shared library used by generated executables, not the curl CLI.
    class CurlInfo(ctypes.Structure):
        _fields_=[('age',ctypes.c_int),('version',ctypes.c_char_p),
                 ('num',ctypes.c_uint),('host',ctypes.c_char_p),('features',ctypes.c_int),
                 ('ssl',ctypes.c_char_p),('ssl_num',ctypes.c_long),('zlib',ctypes.c_char_p),
                 ('protocols',ctypes.POINTER(ctypes.c_char_p))]
    name='libcurl.so.4' if sys.platform.startswith('linux') else ctypes.util.find_library('curl')
    curl=ctypes.CDLL(name)
    curl.curl_version_info.restype=ctypes.POINTER(CurlInfo)
    protocols=curl.curl_version_info(0).contents.protocols
    i=0
    while protocols[i] and protocols[i]!=b'ws':i+=1
    if not protocols[i]:
        print('SKIP WebSocket only, system libcurl lacks ws support')
        return
    from websockets.sync.server import serve
    def echo(ws):
        for message in ws:ws.send(message)
    with serve(echo,'127.0.0.1',0) as server:
        port=server.socket.getsockname()[1]
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            run('''import "net"
var c=net.ws_connect("ws://127.0.0.1:PORT",{},3000)
showln(c.ok,net.ws_recv(c,30))
showln(net.ws_send(c,"Dragon"),net.ws_recv(c,3000).data)
showln(net.ws_send(c,[0,255,3]),net.ws_recv(c,3000).data)
showln(net.ws_close(c),net.ws_close(c))
'''.replace('PORT',str(port)),['True null','True Dragon','True [0, 255, 3]','True False'])
        finally:
            server.shutdown();worker.join(3)
    print('PASS WebSocket text, binary and timeout')

def network():
    with socket.socket() as one,socket.socket() as two:
        for s in (one,two):s.bind(('127.0.0.1',0))
        http,tcp=[str(s.getsockname()[1]) for s in (one,two)]
    run('''import "net"
func reply(req,res) {res.send(req.method+req.path+req.body,200,{"X-Test":"yes"})}
func echo(sock) {var v=net.socket_read(sock) net.socket_send(sock,v) net.socket_close(sock)}
net.start_http_server(HTTPPORT,reply,"127.0.0.1")
net.socket_server(TCPPORT,echo,"127.0.0.1")
var url="http://127.0.0.1:HTTPPORT/a"
var r=net.request("POST",url,{},"123",3000)
showln(r.ok,r.status,r.body,r.headers["x-test"])
showln(net.request("GET",url,{},"",3000,True).body)
var a=await net.http_get(url)
var b=await net.http_post(url,"abc",{})
var c=await net.http_put(url,"abc")
var d=await net.http_delete(url)
showln(a.body,b.body,c.body,d.body)
var s=await net.socket_connect("127.0.0.1",TCPPORT)
showln(net.socket_send(s,"echo"),net.socket_read(s),net.socket_close(s),net.socket_close(s))
exit(0)
'''.replace('HTTPPORT',http).replace('TCPPORT',tcp),['True 200 POST/a123 yes','[71, 69, 84, 47, 97]','GET/a POST/aabc PUT/aabc DELETE/a','True echo True False'])
    print('PASS HTTP and TCP clients and servers')

def shared():
    src=tmp/'modulelib.dgn'
    src.write_text('''import "crypto"
import "xml"
import "uuid"
func digest(x: str) -> str {return crypto.sha256(x)}
func text(x: str) -> str {return xml.parse(x).inner_text}
func id() -> str {return uuid.v4()}
''')
    sp.run([compiler,'--lib',src,'-o',tmp/'modulelib'],env=dict(os.environ,DRAGON_HOME=str(root),PATH=os.environ.get('DRAGON_TEST_PATH','')),check=True)
    product=tmp/'libmodulelib.so'
    if sys.platform=='darwin':
        # Dragon writes a static library for macOS; link it as a dynamic one to load it here.
        product=tmp/'libmodulelib.dylib'
        sp.run(['clang','-dynamiclib','-o',str(product),'-Wl,-all_load',str(tmp/'libmodulelib.a'),'-lxml2'],check=True)
    lib=ctypes.CDLL(str(product))
    lib.dgn_free_string.argtypes=[ctypes.c_void_p]
    lib.dgn_free_string.restype=None
    def call(f,*args):
        f.argtypes=[ctypes.c_char_p]*len(args)
        f.restype=ctypes.c_void_p
        ptr=f(*args)
        assert ptr
        try:return ctypes.string_at(ptr).decode()
        finally:lib.dgn_free_string(ptr)
    for i in range(100):
        v=str(i).encode()
        assert call(lib.digest,v)==hashlib.sha256(v).hexdigest()
        assert call(lib.text,b'<r>'+v+b'</r>')==str(i)
        assert uuid.UUID(call(lib.id)).version==4
    print('PASS generated shared library with crypto, XML, UUID and caller cleanup')

def guards():
    src=tmp/'guard.dgn'
    src.write_text('''var xs=[-4611686018427387904,4611686018427387903,0,1,-1,2,3,9223372036854775807,-9223372036854775808,1.5]
var i=0
while i<len(xs) {
    var j=0
    while j<len(xs) {
        var x=xs[i]
        var y=xs[j]
        showln(x+y,x-y,x*y,x==y,x!=y,x<y,x<=y,x>y,x>=y,x&y,x|y,x^y)
        j=j+1
    }
    i=i+1
}
var values=["a",[1],4,5.75]
var k=-4
while k<5 {
    values[k]=values[k]
    showln(values[k])
    k=k+1
}
''')
    env=dict(os.environ,DRAGON_HOME=str(root),PATH=os.environ.get('DRAGON_TEST_PATH',''))
    def execute(*options):
        sp.run([compiler,'-c',src,*options,'-o',tmp/'guard'],env=env,check=True)
        return sp.check_output([tmp/'guard'],timeout=10)
    fast=execute()
    assert fast==execute('--generic') and len(fast.splitlines())==109
    print('PASS loop specialization vs generic execution, overflow and mixed fallback')

with tempfile.TemporaryDirectory(prefix='dragon-modules-') as td:
    tmp=Path(td)
    failed=[]
    for part in (registry,core,crypto,documents,memory,optimized,media,network,shared,guards,websockets,webp,codecs):
        # every part runs, so one failure does not hide the others
        try:part()
        except Exception:
            traceback.print_exc()
            failed.append(part.__name__)
    if failed:raise SystemExit('FAILED: '+', '.join(failed))
