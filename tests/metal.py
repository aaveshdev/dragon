"""Boot whole-language programs with no operating system and compare what they print."""
import os, shutil, subprocess as sp, tempfile
from itertools import zip_longest
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH='',DRAGON_HOME=str(root))
# how QEMU starts an image of each kind, and what its exit code says about the program's
MACHINES={
'x86_64':(['qemu-system-x86_64','-machine','pc','-cpu','max','-device','isa-debug-exit,iobase=0xf4,iosize=0x04'],
          lambda code: code>>1 if code&1 else None),
'aarch64':(['qemu-system-aarch64','-machine','virt','-cpu','cortex-a72'],None),
'riscv64':(['qemu-system-riscv64','-machine','virt','-bios','none'],lambda code: code),
}

def build(src,out,kind='x86_64',more=()):
    return sp.run([root/'dragon','--baremetal',kind,src,'-o',out,*more],env=env,capture_output=True)

def boot(image,log,memory='128M',timeout=60,kind='x86_64'):
    """Return (exit code or None, bytes written to the serial port). On AArch64 the code is not known."""
    command,meaning=MACHINES[kind]
    try:
        code=sp.run([*command,'-display','none','-monitor','none','-serial','file:'+str(log),
                     '-m',memory,'-no-reboot','-kernel',image],timeout=timeout).returncode
    except sp.TimeoutExpired: return None,log.read_bytes()
    return (meaning(code) if meaning else 'unknown'), log.read_bytes()

PROGRAMS={
'memory':('''class Node { func init(v) { this.v = v this.next = null } }
func chain(n) {
    var head = null
    for (var i = 0; i < n; i++) { var x = Node(i) x.next = head head = x }
    return head
}
func total(p) { var s = 0 while (p != null) { s = s + p.v p = p.next } return s }
var keep = []
for (var round = 0; round < 12; round++) {
    keep.push(chain(5000))
    if (len(keep) > 4) { keep.remove_at(0) }
    var words = []
    for (var i = 0; i < 20000; i++) { words.push("w" + str(i * round)) }
    var back = words.join(",").split(",")
    if (len(back) != 20000 or back[19999] != "w" + str(19999 * round)) { showln("wrong text", round) }
    var m = {}
    for (var j = 0; j < 3000; j++) { m["k" + str(j)] = [j, words[j]] }
    for (var j = 0; j < 3000; j = j + 2) { m.remove("k" + str(j)) }
    if (len(m) != 1500 or m["k2999"][0] != 2999) { showln("wrong map", round) }
    for (var k = 0; k < len(keep); k++) { if (total(keep[k]) != 12497500) { showln("wrong chain", round, k) } }
}
func deep(n) { return n == 0 ? 0 : 1 + deep(n - 1) }
showln("done", deep(20000))
''',0,b'done 20000\n','64M'),
'devices':('''import hw
import time
import crypto
import uuid
var a = hw.millis()
time.sleep_ms(300)
var b = hw.millis()
showln(b - a >= 300 and b - a < 600)
showln(time.now() > 1700000000, time.date_now().year > 2023)
showln(crypto.sha256("abc"))
showln(len(uuid.v4()), uuid.v4() != uuid.v4())
''',0,b'True\nTrue True\nba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\n36 True\n','128M'),
'fault':('import hw\nshowln("before")\nhw.poke8(600000000000, 1)\nshowln("after")\n',1,
         b'before\nDragon error: cannot write address 0x8bb2c97000 (instruction ','128M'),
'stack':('func down(n) { return 1 + down(n + 1) }\nshowln(down(0))\n',1,b'Dragon error: stack overflow\n','128M'),
'tasks':('''import task
var log = []
func work(name) { for (var i = 0; i < 3; i++) { log.push(name + str(i)) task.sleep(20) } }
var a = task.spawn(work, "a")
var b = task.spawn(work, "b")
showln(task.count())
task.wait(a) task.wait(b)
log.sort()
showln(log, task.count())
// two loops that never give way
var turns = [0, 0]
var stop = False
var c = task.spawn(func(x) { while (not stop) { turns[0] = turns[0] + 1 } })
var d = task.spawn(func(x) { while (not stop) { turns[1] = turns[1] + 1 } })
task.sleep(400) stop = True task.wait(c) task.wait(d)
showln(turns[0] > 100, turns[1] > 100)
var m = task.mutex() var inside = 0 var worst = 0
for (var k = 0; k < 6; k++) {
    task.spawn(func(q) { for (var i = 0; i < 4; i++) { task.locked(m, func() { inside = inside + 1 if (inside > worst) { worst = inside } task.sleep(2) inside = inside - 1 }) } }, k)
}
while (task.count() > 1) { task.sleep(5) }
showln("at once", worst)
''',0,b'3\n[a0, a1, a2, b0, b1, b2] 1\nTrue True\nat once 1\n','128M'),
'no_memory':('var big = []\nfor (var i = 0; i < 9000000; i++) { big.push(i * 0.5) }\nshowln("no")\n',1,
             b'Dragon error: out of memory\n','32M'),
}

def kernel(tmp,qemu):
    """A folder of kernel functions, a file inside the image, and a user program."""
    (tmp/'kernel').mkdir()
    (tmp/'kernel'/'con.dgn').write_text('func m_con_double(a,n) {return integer(un(param(a,n,0))*2)}\n'
                                         'func metalArguments() {return C_malloc(8)}\n')
    (tmp/'note.txt').write_text('some text\n')
    src=tmp/'main.dgn'
    src.write_text('import con\nimport hw\nimport blob\n'
                   'showln(con.double(21), blob.count(), blob.name(0), blob.size(0), chr(hw.peek8(blob.addr(0))))\n')
    out=tmp/'kernel.elf'
    r=build(src,out,more=['--kernel',tmp/'kernel','--embed',tmp/'note.txt'])
    if r.returncode: return (r.stdout+r.stderr).decode(errors='replace')[-300:]
    if qemu:
        got=boot(out,tmp/'kernel.log')
        if got!=(0,b'42 1 note.txt 10 s\n'): return got
    r=build(src,tmp/'user.dxe','dxe',['--kernel',tmp/'kernel'])
    if r.returncode: return (r.stdout+r.stderr).decode(errors='replace')[-300:]
    if (tmp/'user.dxe').read_bytes()[:4]!=b'DXE1': return 'not a DXE1 file'

def programs(kind,tmp,jobs):
    """Names of the programs that do not do what they should on this kind of machine."""
    failed=[]
    qemu=shutil.which(MACHINES[kind][0][0])
    if not qemu: print('SKIP booting,',MACHINES[kind][0][0],'is not installed')
    src=tmp/'program.dgn'
    for i,(name,text,code,want,memory) in enumerate(jobs):
        # programs with nothing but whole numbers are compiled another way, the list prevents that
        src.write_text(text+'\nvar whole_language = [0]\n',encoding='utf-8')
        out=tmp/(kind+str(i)+'.elf')
        r=build(src,out,kind)
        if r.returncode:
            failed.append(name)
            print('FAIL',kind,name,'does not compile:',(r.stdout+r.stderr).decode(errors='replace')[-300:])
            continue
        if not qemu: continue
        got_code,got=boot(out,tmp/(kind+str(i)+'.log'),memory,kind=kind)
        if got_code in (code,'unknown') and (got.startswith(want) if name=='fault' else got==want): continue
        failed.append(name)
        print('FAIL',kind,name,'exit',got_code,next(((n,x,y) for n,(x,y) in enumerate(zip_longest(want.splitlines(),got.splitlines())) if x!=y),''))
    return failed

def main():
    failed=0
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        jobs=[(name,text,code,want,memory) for name,(text,code,want,memory) in PROGRAMS.items()]
        for folder in ('reference','additional'):
            for p in sorted((root/'tests'/folder).glob('*.out')):
                if p.stem!='thread_spawn': jobs.append((p.stem,p.with_suffix('.dgn').read_text(encoding='utf-8'),0,p.read_bytes(),'128M'))
        for kind in MACHINES:
            bad=programs(kind,tmp,jobs)
            failed+=len(bad)
            print('FAIL' if bad else 'PASS',kind,len(jobs)-len(bad),'of',len(jobs),'programs without an operating system')
        src=tmp/'program.dgn'
        src.write_text('async func f() { return 1 }\nshowln(await f())\n')
        r=build(src,tmp/'refused.elf')
        if r.returncode==0 or b'not available without an operating system' not in r.stdout+r.stderr:
            failed+=1
            print('FAIL threads are not refused',(r.stdout+r.stderr)[-300:])
        problem=kernel(tmp,shutil.which('qemu-system-x86_64'))
        if problem:
            failed+=1
            print('FAIL kernel files',problem)
    print('FAIL' if failed else 'PASS','programs without an operating system')
    return bool(failed)
if __name__=='__main__': raise SystemExit(main())
