"""C-to-AVR regressions (r18): compile real C with Dragon's own front end and run the HEX in
qemu-system-avr (Arduino Uno model), comparing the serial output with the golden files in tests/avrc/.
Skipped when qemu-system-avr is not installed.  Golden files were cross-checked against the host C
compiler on every line that does not depend on sizeof(int)/struct padding.
Usage: python3 tests/avrc.py [--update]"""
import pathlib, subprocess, os, sys, tempfile, shutil, time
root=pathlib.Path(__file__).resolve().parents[1]
D=pathlib.Path(os.environ.get('DRAGON_TEST_COMPILER',root/'dragon'))
here=root/'tests'/'avrc'
def hex2bin(text):
    mem=bytearray(); base=0
    for line in text.splitlines():
        if not line.startswith(':'):continue
        n=int(line[1:3],16); a=int(line[3:7],16); t=int(line[7:9],16)
        if t==0:
            end=base+a+n
            if len(mem)<end:mem.extend(b'\xff'*(end-len(mem)))
            mem[base+a:end]=bytes.fromhex(line[9:9+2*n])
        elif t==4:base=int(line[9:13],16)<<16
    return bytes(mem)
def run_qemu(binfile,seconds):
    p=subprocess.Popen(['qemu-system-avr','-M','uno','-bios',str(binfile),'-nographic','-serial','stdio','-monitor','none'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    time.sleep(seconds); p.kill(); out=p.stdout.read(); p.wait(); return out.decode('latin1')
def main():
    update='--update' in sys.argv
    if shutil.which('qemu-system-avr') is None:
        print('avrc: qemu-system-avr not installed, skipped'); return 0
    failures=0
    with tempfile.TemporaryDirectory() as tmp:
        tmp=pathlib.Path(tmp)
        for src in sorted(here.glob('*.c')):
            hexf=tmp/(src.stem+'.hex')
            env=dict(os.environ,PATH='',DRAGON_HOME=str(root))
            p=subprocess.run([D,'-c',src,'--target','avr-uno','-o',hexf],env=env,capture_output=True,timeout=120)
            if p.returncode!=0:
                print('FAIL compile',src.name,p.stderr.decode()[:300]);failures+=1;continue
            binf=tmp/(src.stem+'.bin'); binf.write_bytes(hex2bin(hexf.read_text()))
            out=run_qemu(binf,6 if src.stem in('isr_timer','arduino_loop') else 4)
            gold=src.with_suffix('.out')
            if update:gold.write_bytes(out.encode('latin1'));print('updated',gold.name);continue
            if out!=gold.read_bytes().decode('latin1'):
                print('FAIL output',src.name);failures+=1
                print('--- expected');print(gold.read_bytes().decode('latin1'));print('--- got');print(out)
            else:print('ok',src.name,len(hexf.read_text().splitlines()),'hex records')
    return 1 if failures else 0
if __name__=='__main__':sys.exit(main())
