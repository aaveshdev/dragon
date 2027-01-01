"""Random loops over lists: pairs of loops, tables, moving items.
The result of this compiler against another one, for example the last release:
    DRAGON_REFERENCE=/path/to/other/dragon-folder python3 tests/compare_loops.py 1
"""
import os,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));REF=os.environ.get('DRAGON_REFERENCE')
if not REF: print('SKIP needs DRAGON_REFERENCE');sys.exit(0)
import random,subprocess,sys,os
seed=int(sys.argv[1]) if len(sys.argv)>1 else 1;count=200;R=random.Random(seed)
import tempfile;D=tempfile.mkdtemp()
def ints(n,kind):
    if kind=='small': return [R.randint(-50,50) for _ in range(n)]
    if kind=='edge': return [R.choice([2**31-1,-2**31,2**31,-2**31-1,0,1,-1,7]) for _ in range(n)]
    if kind=='huge': return [R.choice([2**62-1,-2**62,2**61,2**60+3,5,-9]) for _ in range(n)]
    if kind=='one': 
        l=[R.randint(-9,9) for _ in range(n)]
        if l: l[R.randrange(n)]=R.choice([2**40,-2**45,2**62-5,2.5,'"t"','null','True',1e300])
        return l
def lit(l): return '['+', '.join('(%s)'%x if isinstance(x,(int,float)) and x<0 else str(x) for x in l)+']'
def kinds(): return R.choice(['small']*6+['edge','huge','one'])
def pair(f):
    if R.random()<.6: return pair2(f)
    n=R.choice([1,3,4,5,7,8,9,11,12,13,16,17,20,24,33]);m=R.choice([0,1,2,3,5,8,17]);fl=R.random()<.4
    n2=R.choice([n]*5+[n+1,max(1,n-1)])
    la,lb,lc=max(1,n*max(m,1)+R.choice([0,0,0,0,-1,3])),max(1,n*max(m,1)+R.choice([0,0,0,0,-1,3])),n*3+R.choice([0,0,0,-n-1])
    lc=max(1,lc)
    if fl:
        g=lambda n:[R.choice([0.5,-1.25,3.0,1e-9,1e200,-0.0,7.75]) for _ in range(n)];T='list[float]';z='0.0';v='float'
        A,B,C=g(la),g(lb),g(lc)
    else: k=kinds();A,B,C=ints(la,k),ints(lb,kinds()),ints(lc,'small');T='list[int]';z='0';v='int'
    ia=R.choice(['i*m+k','k+i*m','k','i*m+k-1','k*n+i','m-k','(i+1)*m-1-k']);ib=R.choice(['k*n+j','j+k*n','k*n2+j','k*n+j+1','k*2+j','j','k*k+j','k*n-j'])
    ic=R.choice(['i*n+j','j','i*n2+j','i+j','j-1','j*2'])
    prod=R.choice(['a[%s]*b[%s]'%(ia,ib),'b[%s]*a[%s]'%(ib,ia)])
    st=R.choice(['s=s+%s','s=s+%s','s=%s+s','s=s-%s'])%prod
    tgt=R.choice(['c','c','c','c','a']);k0=R.choice([0,0,0,1]);cc=R.choice(['<','<','<='])
    j0=R.choice([0,0,1,3])
    return '''func f%d(a: %s, b: %s, c: %s, n: int, m: int, n2: int) {
    for (var i: int = 0; i < 2; i++) { for (var j: int = %d; j %s n; j++) { var s: %s = %s for (var k: int = %d; k < m; k++) { %s } %s[%s] = s } }
}
'''%(f,T,T,T,j0,R.choice(['<','<','<','<=']),v,z,k0,st,tgt,ic),(A,B,C,T,n,m,n2)
def pick(f):
    if R.random()<.6: return pick2(f)
    n=R.choice([1,5,7,8,9,12,16,17,23,40,64,65]);k=kinds();A=ints(n,k);B=ints(max(1,n+R.choice([0,0,0,-1,5])),kinds())
    same=R.random()<.6;w=R.choice([0,1,2,3,5,7,8,9,15,16,30,-1,-3,-8,-20]);v=R.choice([0,1,5,-7,100,2**29,2**31,2**60,-2**62])
    src='b' if same else 'a';down=R.random()<.6;op=R.choice(['>','<','>=','<='])
    add=R.choice([' + v',' + v',' + 3',' - 2','']);sp=R.choice(['c - w','c + w','c - w','c','c - 2'])
    head='for (var c: int = hi; c %s lo; c--)'%R.choice(['>=','>']) if down else 'for (var c: int = lo; c %s hi; c++)'%R.choice(['<=','<'])
    dst=R.choice(['c','c','c','c + 1','c - lo'])
    test='t %s b[%s]'%(op,dst) if R.random()<.7 else 'b[%s] %s t'%(dst,op)
    lo=R.choice([0,max(w,0),max(w,0),max(w,0),max(-w,0),3]);hi=R.choice([n-1,n-1,n-1,n,n-1-abs(w),0])
    return '''func f%d(a: list[int], b: list[int], w: int, v: int, lo: int, hi: int) {
    for (var r: int = 0; r < 2; r++) { %s { var t: int = %s[%s]%s if %s { b[%s] = t } } }
}
'''%(f,head,src,sp,add,test,dst),(A,B,w,v,lo,hi)
def pick2(f):
    n=R.choice([9,12,16,17,23,31,40,64,65]);w=R.choice([0,1,2,3,4,5,6,7,8,9,11,16]);k=R.choice(['small']*4+['edge','huge','one'])
    w=min(w,n-1)
    A=ints(n,k);B=ints(n,R.choice(['small']*4+['edge','huge','one']));v=R.choice([0,1,5,-7,1000,-3,999999999]);down=R.random()<.5
    src=R.choice('bba');sg=R.choice('+-');lo,hi=(w,n-1) if sg=='-' else (0,n-1-w);hi-=R.choice([0,0,1]);lo+=R.choice([0,0,1])
    head='for (var c: int = hi; c >= lo; c--)' if down else 'for (var c: int = lo; c <= hi; c++)'
    op=R.choice('<>');t=R.choice(['t %s b[c]'%op,'b[c] %s t'%op])
    return '''func f%d(a: list[int], b: list[int], w: int, v: int, lo: int, hi: int) {
    for (var r: int = 0; r < 2; r++) { %s { var t: int = %s[c %s w]%s if %s { b[c] = t } } }
}
'''%(f,head,src,sg,R.choice([' + v',' + v',' + 3','']),t),(A,B,w,v,lo,hi)
def pair2(f):
    n=R.choice([4,5,7,8,9,12,13,16,17,20,24,33]);m=R.choice([1,2,3,5,8]);fl=R.random()<.4
    if fl:
        g=lambda n:[R.choice([0.5,-1.25,3.0,1e-9,1e200,-0.0,7.75,1/3]) for _ in range(n)];T='list[float]';z='0.0';v='float';A,B,C=g(n*m),g(n*m),g(2*n)
    else: k=R.choice(['small','small','edge','one']);A,B,C=ints(n*m,k),ints(n*m,R.choice(['small','small',k])),ints(2*n,'small');T='list[int]';z='0';v='int'
    x=['a[%s]'%R.choice(['i*m+k','k','k*n+i','i*m+k']),'b[%s]'%R.choice(['k*n+j','j+k*n'])]
    if R.random()<.4: x=x[::-1]
    return '''func f%d(a: %s, b: %s, c: %s, n: int, m: int, n2: int) {
    for (var i: int = 0; i < 2; i++) { for (var j: int = 0; j < n; j++) { var s: %s = %s for (var k: int = 0; k < m; k++) { s = s + %s * %s } c[i*n+j] = s } }
}
'''%(f,T,T,T,v,z,x[0],x[1]),(A,B,C,T,n,m,n)
def loop(f):
    n=R.choice([0,1,2,5,9,20]);A=ints(n,kinds());g=R.choice([1,1,2,3,0]);op=R.choice(['>','<','>='])
    c=R.choice(['j >= g and a[j - g] %s v'%op,'j > 0 and a[j - 1] %s v'%op])
    s='g' if 'g and' in c else '1'
    lim='' if g or s=='1' else ' and lim > 0'
    return '''func f%d(a: list[int], n: int, g: int) {
    var lim: int = 50
    for (var i: int = %d; i < n; i++) { var v: int = a[i] var j: int = i while %s and lim > 0 { a[j] = a[j - %s] j = j - %s lim = lim - 1 } a[j] = v }
}
'''%(f,R.choice([0,1]),c,s,s),(A,n+R.choice([0,0,0,1]),g)
src='';calls=''
for f in range(count):
    w=R.choice('ppkkl')
    if w=='p':
        s,(A,B,C,T,n,m,n2)=pair(f);src+=s
        calls+='try {var a: %s = %s var b: %s = %s var c: %s = %s f%d(a, b, c, %d, %d, %d) showln(%d, str(a), str(b), str(c))} catch(e) { showln(%d, "error", e) }\n'%(T,lit(A),T,lit(B),T,lit(C),f,n,m,n2,f,f)
    elif w=='k':
        s,(A,B,wd,v,lo,hi)=pick(f);src+=s
        calls+='try {var a: list[int] = %s var b: list[int] = %s f%d(a, b, %d, %d, %d, %d) showln(%d, str(a), str(b))} catch(e) { showln(%d, "error", e) }\n'%(lit(A),lit(B),f,wd,v,lo,hi,f,f)
    else:
        s,(A,n,g)=loop(f);src+=s
        calls+='try {var a: list[int] = %s f%d(a, %d, %d) showln(%d, str(a))} catch(e) { showln(%d, "error", e) }\n'%(lit(A),f,n,g,f,f)
import re
def own(l):
    m=re.search(r' f(\d+)\(a',l)
    if not l.startswith('try') or not m: return l
    f=m[1]
    l=re.sub(r'var ([abc]):',lambda q:'var %s%s:'%(q[1],f),l)
    l=re.sub(r' f%s\(a, b, c,'%f,' f%s(a%s, b%s, c%s,'%(f,f,f,f),l);l=re.sub(r' f%s\(a, b,'%f,' f%s(a%s, b%s,'%(f,f,f),l);l=re.sub(r' f%s\(a,'%f,' f%s(a%s,'%(f,f),l)
    return re.sub(r'str\(([abc])\)',lambda q:'str(%s%s)'%(q[1],f),l)
calls='\n'.join(own(l) for l in calls.split('\n'))
open(D+'/p.dgn','w').write(src+calls)
out={}
for n,h,env in (('old',REF,{}),('new',ROOT,{'DRAGON_BOUNDS_TRACE':'1'}),('off',ROOT,{'DRAGON_NESTS':'0','DRAGON_BOUNDS':'0'})):
    e=dict(os.environ,DRAGON_HOME=h,**env);r=subprocess.run([h+'/dragon','-c',D+'/p.dgn','-o',D+'/'+n],env=e,capture_output=True,text=True)
    if r.returncode: print('compile',n,(r.stdout+r.stderr)[:300]);sys.exit(1)
    if n=='new': hits=r.stdout.count('nest:')
    q=subprocess.run([D+'/'+n],capture_output=True,text=True,timeout=60);out[n]=(q.stdout+q.stderr[-300:]+str(q.returncode)).splitlines()
bad=0
for n in ('new','off'):
    if out[n]!=out['old']:
        for x,y in zip(out['old'],out[n]):
            if x!=y: print(seed,n,'\n old',x[:300],'\n new',y[:300]);bad=1;break
        else: print(seed,n,'length',len(out['old']),len(out[n]));bad=1
print(seed,'BAD' if bad else 'ok',len(out['new']),'lines',hits,'nests')
sys.exit(bad)
