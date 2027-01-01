"""Range-proven reciprocal division, invalidated proofs, and typed list fill."""
from pathlib import Path
import ast, os, random, subprocess, tempfile

root=Path(__file__).resolve().parents[1]
env=dict(os.environ,DRAGON_HOME=str(root),PATH=os.environ.get("DRAGON_TEST_PATH",""))
rng=random.Random(8021)
divisors=[1,2,3,4,5,7,10,31,127,65535,65536,1073741823,1073741824,2147483647]
values=[-2**63,-2**63+1,-2147483649,-2147483648,-1,0,1,2,3,4,5,6,7,8,2147483646,2147483647,2147483648,2**63-1]
values += [rng.randrange(-2**63,2**63) for _ in range(30)]
source=[]; expected=[]
for d in divisors:
    source.append(f"""
func div_{d}(x: int) -> int {{
    x=x & 2147483647
    var y=x
    return floor_int(y/{d})+int(x/{d})
}}
func split_{d}(x: int, flag: int) -> int {{
    x=x & 2147483647
    if flag==1 {{ x=-17 }}
    return floor_int(x/{d})
}}
func loop_{d}(x: int) -> int {{
    var sum: int=0
    for (var j: int=0;j<6;j++) {{
        x=(x*31+j) & 2147483647
        sum=sum+floor_int(x/{d})
    }}
    return sum
}}
""")
    for x in values:
        # A signed literal passed as written, including INT64_MIN.
        source.append(f"showln(div_{d}({x}),split_{d}({x},0),split_{d}({x},1),loop_{d}({x}))")
        n=x&2147483647
        total=0
        for j in range(6):
            n2=(x*31+j)&2147483647;x=n2;total+=n2//d
        expected.append(f"{2*(n//d)} {n//d} {-17//d} {total}")
source.append(r'''
func fresh(n: int,v) {
    var a: list[float]=fill_list(n,v)
    if n<=0 {return len(a)}
    a[0]=3.25
    return [len(a),a[0],a[n-1]]
}
showln(fresh(10000,2))
showln(fresh(10000,-2.5))
showln(fresh(0,"unused"))
showln(fresh(-1,"unused"))
try {fresh(12,"bad") showln("NO ERROR")} catch(e) {showln(e)}
func alias_test() {
    var base=fill_list(3,2)
    var typed: list[float]=base
    typed[1]=2.25
    showln(base)
}
alias_test()
''')
expected+=['[10000, 3.25, 2.0]','[10000, 3.25, -2.5]','0','0','a must hold floats, not string','[2.0, 2.25, 2.0]']
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp);src=p/'probe.dgn';src.write_text('\n'.join(source))
    results=[]
    for mode in ([],['--generic']):
        out=p/'probe'
        subprocess.run([root/'dragon','-c',src,'-o',out,*mode],check=True,env=env,timeout=180)
        result=subprocess.check_output([out],text=True,env=env,timeout=120).splitlines()
        # Dragon may display integral decimals without .0. Compare the exact
        # numeric oracle above and use generic mode as the formatting oracle.
        assert result[:len(values)*len(divisors)]==expected[:len(values)*len(divisors)],next(((i,a,b) for i,(a,b) in enumerate(zip(result,expected)) if a!=b),result[-10:])
        results.append(result)
    assert results[0]==results[1], (results[0][-10:],results[1][-10:])
    tail=results[0][-6:]
    assert tail[2:4]==['0','0'] and 'must hold floats' in tail[4] and tail[4]!='NO ERROR',tail
    for i in (0,1,5):
        assert ast.literal_eval(tail[i])==ast.literal_eval(expected[-6+i]),tail
    print('PASS',len(values)*len(divisors),'independent division rows, control-flow proof invalidation, packed list fills and alias fallback')
