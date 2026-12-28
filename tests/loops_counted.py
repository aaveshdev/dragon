"""Independent loop IR, runtime trip-count, specialization, and arithmetic tests."""
import os, pathlib, random, subprocess, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
SUFFIX='.exe' if os.name=='nt' else ''
rng=random.Random(1931)
source=['''func dyn(seed: int, start: int, end: int, extra: int) -> int {
    var h: int=seed
    for (var j: int=start;j<end;j++) {h=(h*17+j*5)&262143}
    return (h^extra)+end
}
func mod(seed: int, n: int) -> int {
    var h: int=seed
    for (var j:int=0;j<n;j++) {h=(h*13+11)%1009}
    return h
}
func steps(seed:int,n:int)->int {
    var h:int=seed
    for (var j:int=0;j<n;j++) {h=h+j}
    return h*3+n
}
func mutable(seed:int,n:int)->int {
    n=n+2
    var h:int=seed
    for (var j:int=0;j<n;j++) {h=h+j}
    return h
}
func quotient(a:int,d:int)->int {return floor_int(a/d)}
func shortcall(x:int)->int {return steps(x,7)}
func mutatecall(x:int)->int {return mutable(x,7)}
func divcall(x:int)->int {return quotient(x,7)}
func dynbound(x:int)->int {return dyn(x,-10,24,17)}
''']
expected=[]
def emit(expr,result):
    source.append('showln('+expr+')');expected.append(str(result))
for n in [-1,0,1,4,31,32,33,34,63,65,127,257]:
    for k in range(12):
        i=rng.randrange(-1000,1000);h=rng.randrange(-100000,100000);b=rng.randrange(10000)
        x=h
        for j in range(i,i+n):x=(x*17+j*5)&262143
        emit(f'dyn({h},{i},{i+n},{b})',(x^b)+i+n)
        x=rng.randrange(1009);seed=x
        for j in range(n):x=(x*13+11)%1009
        emit(f'mod({seed},{n})',x)
        emit(f'steps({h},{n})',(h+sum(range(n)))*3+n)
        emit(f'mutable({h},{n})',h+sum(range(n+2)))
for x in [-2000001,-19,-1,0,1,19,2000001]:
    emit(f'shortcall({x})',(x+sum(range(7)))*3+7)
    emit(f'mutatecall({x})',x+sum(range(9)))
    emit(f'divcall({x})',x//7)
    h=x
    for j in range(-10,24):h=(h*17+j*5)&262143
    emit(f'dynbound({x})',(h^17)+24)
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d);src=p/'holdouts.dgn';src.write_text('\n'.join(source));exe=p/('probe'+SUFFIX)
    for flags in ([],['--generic']):
        subprocess.run([ROOT/('dragon'+SUFFIX),'-c',src,'-o',exe,*flags],check=True)
        actual=subprocess.check_output([exe],text=True).splitlines()
        assert len(actual)==len(expected),(len(actual),len(expected))
        assert actual==expected,next((i,a,b) for i,(a,b) in enumerate(zip(actual,expected)) if a!=b)
print(f'PASS {len(expected)} independent outputs in optimized and generic modes')
