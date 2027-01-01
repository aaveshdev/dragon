"""Random conditions that set the same variable on both sides.
The result of this compiler against another one, for example the last release:
    DRAGON_REFERENCE=/path/to/other/dragon-folder python3 tests/compare_choices.py
"""
import os,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));REF=os.environ.get('DRAGON_REFERENCE')
if not REF: print('SKIP needs DRAGON_REFERENCE');sys.exit(0)
import random,subprocess,os,sys
import tempfile;D=tempfile.mkdtemp()
def ex(R,d=0):
    r=R.random()
    if d>1 or r<.4: return R.choice(['x','y','z','i','1','3','-2','0','7','a[i & 7]'] if d==0 else ['x','y','z','i','1','3','-2'])
    return '(%s %s %s)'%(ex(R,d+1),R.choice(['+','-','*','&','|','^','+','<<','>>']) ,R.choice([ex(R,d+1),str(R.randint(0,5))])) if R.random()<.8 else '(%s %% %d)'%(ex(R,d+1),R.choice([2,4,8,3,10]))
def cond(R):
    if R.random()<.4: return '%s %% %d %s 0'%(R.choice('xyzi'),R.choice([1,2,4,8,3,1024]),R.choice(['==','!=']))
    return '%s %s %s'%(R.choice('xyzi'),R.choice(['<','>','<=','>=','==','!=']),R.choice(['x','y','z','i','0','5','-3','100000000000']))
def st(R,d=0):
    r=R.random();v=R.choice('xyz')
    if r<.5: return 'if %s { %s%s = %s } else { %s = %s }'%(cond(R),'var t%d: int = %s '%(d,ex(R)) if R.random()<.2 else '',v,sh(ex(R)),v if R.random()<.9 else R.choice('xyz'),sh(ex(R)))
    if r<.6: return 'if %s { %s = %s }'%(cond(R),v,sh(ex(R)))
    if r<.7: return 'a[%s & 7] = %s'%(R.choice('xyzi'),v)
    if r<.8 and d<1: return 'var j: int = i & 7 while j > 0 and a[j - 1] %s %s { a[j] = a[j - 1] j-- %s } a[j] = %s'%(R.choice('<>'),v,st(R,d+1) if R.random()<.3 else '',v)
    return '%s = %s'%(v,sh(ex(R)))
def sh(e): return e
bad=0
for seed in range(10):
    R=random.Random(seed);n=60;src=''
    for f in range(n):
        src+='func f%d(x: int, y: int, z: int, n: int) { var a: list[int] = [5, -1, 9, 3, 3, -7, 100, 2] for (var i: int = 0; i < n; i++) { %s } return [x, y, z, a] }\n'%(f,' '.join(st(R) for _ in range(R.randint(1,4))))
    for f in range(n):
        for _ in range(4): src+='try { showln(str(f%d(%s, %s, %s, %d))) } catch(e) { showln("error", e) }\n'%(f,*[R.choice(['0','1','(-1)','7','12345','(-99)','9223372036854775807','(-9223372036854775807)','4611686018427387904']) for _ in range(3)],R.choice([0,1,9,40]))
    p=D+'/sl';open(p+'.dgn','w').write(src);o=[]
    for h,t in ((REF,0),(ROOT,0)):
        c=subprocess.run([h+'/dragon','-c',p+'.dgn','-o',p+('a' if h==REF else 'b')],env=dict(os.environ,DRAGON_HOME=h),capture_output=True,text=True)
        if c.returncode: print(seed,c.stdout[:500],c.stderr[:300]);sys.exit(1)
        o.append(subprocess.run([p+('a' if h==REF else 'b')],capture_output=True,text=True,timeout=120).stdout.splitlines())
    for k in (1,):
        if o[0]!=o[k]:
            bad+=1;i=next((i for i,(a,b) in enumerate(zip(o[0],o[k])) if a!=b),-1);print(seed,'x64' if k==1 else 'arm',len(o[0]),len(o[k]),i,o[0][i][:150],'|',o[k][i][:150] if i<len(o[k]) else '')
print('bad',bad,len(o[0]),'lines')
sys.exit(bad>0)
