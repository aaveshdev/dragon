import subprocess as sp
from pathlib import Path
import tempfile
ROOT = Path(__file__).resolve().parents[1]
def check(mode):
    failed=[]
    cases=sorted(p for folder in ['reference','additional'] for p in (ROOT/'tests'/folder).glob('*.out'))
    with tempfile.TemporaryDirectory() as d:
        for p in cases:
            try:
                r=sp.run([ROOT/'dragon',*mode,'run',p.with_suffix('.dgn')],cwd=d,capture_output=True,timeout=25)
            except sp.TimeoutExpired:
                print(p.stem,'timeout')
                failed.append(p.stem)
                continue
            if r.returncode or r.stdout!=p.read_bytes():
                failed.append(p.stem)
                from itertools import zip_longest
                print(p.stem,r.returncode,r.stderr[:110],next(((i,str(x)[:90],str(y)[:90]) for i,(x,y) in enumerate(zip_longest(p.read_bytes().splitlines(),r.stdout.splitlines())) if x!=y),''))
        for name,status,expected in [
            ('native_integer_edge_parity',0,b'0\nTrue\n1\n64\n-9223372036854775808\n-4\n-1\n'),
            ('integer_out_of_range',1,b'out of signed 64-bit range')
        ]:
            path=ROOT/'tests/reference'/(name+'.dgn')
            r=sp.run([ROOT/'dragon',*mode,'run',path],cwd=d,capture_output=True,timeout=25)
            if r.returncode!=status or (r.stdout!=expected if status==0 else expected not in r.stdout+r.stderr):
                failed.append(name)
                print(name,r.returncode,r.stdout,r.stderr)
            cases.append(path)
    print(mode or ['optimized'],len(cases)-len(failed),'of',len(cases),'matched')
    return bool(failed)
if __name__=='__main__': raise SystemExit(check([]) | check(['--generic']))
