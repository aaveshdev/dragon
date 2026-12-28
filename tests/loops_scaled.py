"""Verify scaled-index masks, wraparound, and short-loop fallback."""
import os, pathlib, random, subprocess, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
SUFFIX='.exe' if os.name=='nt' else ''
rng=random.Random(30)
cases=[(7,0,0),(7,0,1),(7,0,8),(7,0,31),(7,0,32),(7,0,33),(7,0,65),(-1,-10,50),(9223372036854775807,0,70),(-9223372036854775807,-50,50)]
cases += [(rng.randrange(-10**9,10**9),i,i+rng.randrange(0,160)) for i in [rng.randrange(-10**6,10**6) for _ in range(70)]]
program=[];expected=[]
for name,coeff,expr,mask in [('k3',3,'i*3',65535),('rev3',3,'3*i',65535),('max',2147483647,'i*2147483647',2147483647),('zero',0,'i*0',0),('negmask',3,'i*3',23)]:
    program.append(f'func {name}(x: int, i: int, n: int) -> int {{ while i<n {{ x=(x*31+{expr}) & {mask} i=i+1 }} return x ^ i }}')
    for x,i,n in cases:
        program.append(f'showln({name}({x},{i},{n}))')
        for j in range(i,n):x=(x*31+j*coeff)&mask
        expected.append(str(x^max(i,n)))
for name,mask in [('fixed8',65535),('fixed32',2147483647)]:
    count=8 if name=='fixed8' else 32
    program.append(f'func {name}(x) {{ var i=0 while i<{count} {{ x=(x*31+7)&{mask} i=i+1 }} return x }}')
    for x,_,_ in cases:
        program.append(f'showln({name}({x}))')
        for _ in range(count):x=(x*31+7)&mask
        expected.append(str(x))
with tempfile.TemporaryDirectory() as d:
    folder=pathlib.Path(d); src=folder/'probe.dgn';src.write_text('\n'.join(program))
    for flags in ([],['--generic']):
        exe=folder/('probe'+SUFFIX)
        subprocess.run([ROOT/('dragon'+SUFFIX),'-c',src,'-o',exe,*flags],check=True)
        actual=subprocess.check_output([exe],text=True).splitlines()
        assert actual==expected,next((i,a,b) for i,(a,b) in enumerate(zip(actual,expected)) if a!=b)
    print(f'PASS {len(expected)} scaled-index and short-loop outputs against an independent oracle in both modes')
