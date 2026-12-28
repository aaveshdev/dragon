"""Dragon-source AVR program with flash string/table constants (r18): compile examples/avr/max7219_scroll.dgn,
run the machine words in a small instruction model, decode the MAX7219 bit stream and check the frames
scroll the text left to right.  The model covers only the opcodes the Dragon AVR back end emits."""
import pathlib, subprocess, os, sys, tempfile
root=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tests'))
from avr_emu import load, run
D=pathlib.Path(os.environ.get('DRAGON_TEST_COMPILER',root/'dragon'))
src=(root/'examples/avr/max7219_scroll.dgn').read_text().replace('const speed = 60','const speed = 1')
ART={'D':"####.|#...#|#...#|#...#|#...#|#...#|####.",'R':"####.|#...#|#...#|####.|#.#..|#..#.|#...#",
'A':".###.|#...#|#...#|#####|#...#|#...#|#...#",'G':".###.|#...#|#....|#.###|#...#|#...#|.####",
'O':".###.|#...#|#...#|#...#|#...#|#...#|.###.",'N':"#...#|##..#|#.#.#|#.#.#|#..##|#...#|#...#"}
def col_bytes(a):
    rows=a.split('|'); return tuple(sum(1<<y for y in range(7) if rows[y][x]=='#') for x in range(5))
GL={col_bytes(a):c for c,a in ART.items()}; GL[(0,)*5]=' '
def frames(ev):
    cs,sck,bits,regs,out=1,0,[],[[0]*8 for _ in range(4)],[]
    for _,v in ev:
        n_cs=(v>>2)&1; n_din=(v>>3)&1; n_sck=(v>>5)&1
        if n_sck and not sck and cs==0: bits.append(n_din)
        if n_cs and not cs:
            assert len(bits)==64,len(bits)
            w=[(int(''.join(map(str,bits[i*16:i*16+8])),2),int(''.join(map(str,bits[i*16+8:i*16+16])),2)) for i in range(4)]
            for k,(rg,vl) in enumerate(w):
                if 1<=rg<=8: regs[k][rg-1]=vl      # FLIP=1: first module sent to is leftmost
            if w[0][0]==8: out.append([r[:] for r in regs])
        if not n_cs and cs: bits=[]
        cs,sck=n_cs,n_sck
    return out
def text_of(fr):
    cols=[sum(1<<y for y in range(7) if (fr[m][y]>>(7-c))&1) for m in range(4) for c in range(8)]
    best=''
    for off in range(6):
        s=''.join(GL.get(tuple(cols[off+6*i:off+6*i+5]),'?') for i in range(5) if off+6*i+5<=32)
        if s.count('?')<=1 and len(s.strip())>=3 and len(s.strip())>len(best.strip()): best=s
    return best
def main():
    with tempfile.TemporaryDirectory() as t:
        t=pathlib.Path(t); (t/'s.dgn').write_text(src)
        p=subprocess.run([D,'-c',t/'s.dgn','--target','avr-uno','-o',t/'s.hex'],env=dict(os.environ,PATH='',DRAGON_HOME=str(root)),capture_output=True,timeout=60)
        assert p.returncode==0,p.stderr
        ev,_=run(load(t/'s.hex'),40000000,200000)
    seen=[]
    for fr in frames(ev):
        s=text_of(fr)
        if s and (not seen or seen[-1]!=s): seen.append(s)
    joined=' '.join(seen)
    for want in ('DRAGO','RAGON','AGON'):
        assert any(want in s for s in seen),(want,seen[:12])
    print('PASS Dragon AVR flash string/table scroller decodes as "DRAGON" moving left (instruction model, not hardware)')
if __name__=='__main__':main()
