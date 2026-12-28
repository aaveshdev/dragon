"""Counted loops that add or mix numbers: optimized/generic and independent oracle."""
import os, pathlib, subprocess, tempfile, random
root=pathlib.Path(__file__).resolve().parents[1]
suffix=".exe" if os.name=="nt" else ""
r=random.Random(29)
cases=[(-123,0,0),(-123,0,1),(-1,3,12),(0,0,33),(7,-5,10),(1000003,0,15),(2147483647,0,53),(9223372036854775807,0,5)]
cases += [(r.randrange(-10000000,10000000),r.randrange(-10,10),r.randrange(10,150)) for _ in range(80)]
source=[]
expected=[]
for name,op,k in [('prime','%',1000003),('mask','&',2147483647),('mask_small','&',15),('nonmask','&',23),('zero','&',0),('indexed','&',65535),('indexed_zero','&',0),('indexed_max','&',2147483647)]:
    indexed=name.startswith('indexed')
    term='i' if indexed else '23'
    source.append(f'func {name}(x,i,n) {{ while i<n {{ x=(x*17+{term}) {op} {k} i=i+1 }} return x }}')
    for x,i,n in cases:
        source.append(f'showln({name}({x},{i},{n}))')
        for j in range(i,n):
            x=(x*17+(j if indexed else 23)+(1<<63))%(1<<64)-(1<<63)
            x=x%k if op=='%' else x&k
        expected.append(str(x))
# Typed C-style loops and the final loop counter must also match.
source.append("func typed_mix(x: int,start: int,n: int) -> int { var i: int=start for (i=start; i<n; i++) { x=(x*31+i)&65535 } return x ^ i }")
for x,i,n in cases:
    source.append(f"showln(typed_mix({x},{i},{n}))")
    for j in range(i,n):
        x=(x*31+j)&65535
    expected.append(str(x ^ max(i,n)))
# Dragon remainder may use signed rather than floor semantics, so compare
# its generic path for the negative/overflow modular cases. Mask cases have
# a separately computed independent oracle.
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d); src=p/'probe.dgn'; src.write_text('\n'.join(source))
    outputs=[]
    for flags in ([],['--generic']):
        exe=p/(('generic' if flags else 'optimized')+suffix)
        subprocess.run([root/('dragon'+suffix),'-c',src,'-o',exe,*flags],check=True)
        outputs.append(subprocess.check_output([exe],text=True).splitlines())
    assert outputs[0]==outputs[1],next((i,a,b) for i,(a,b) in enumerate(zip(*outputs)) if a!=b)
    assert outputs[0][len(cases):]==expected[len(cases):]
    print(f'PASS {len(expected)} affine outputs, optimized/generic; {len(expected)-len(cases)} independent mask checks')
