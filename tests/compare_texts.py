"""Random functions that build up texts and hand them on at any time.
The result of this compiler against another one, for example the last release:
    DRAGON_REFERENCE=/path/to/other/dragon-folder python3 tests/compare_texts.py
"""
import os,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));REF=os.environ.get('DRAGON_REFERENCE')
if not REF: print('SKIP needs DRAGON_REFERENCE');sys.exit(0)
import random,subprocess,os,sys
import tempfile;D=tempfile.mkdtemp()
def gen(R,f):
    names=['s','t']
    def val(d=0):
        return R.choice(['"ab"','"é✓"','str(i)','""','"%s"'%('x'*R.choice([1,7,30,200])),'k','t','s','s[0]','len(s)','i','2.5','null','[1,s]','f%d(2)'%(f-1) if f%4==3 else '"z"'])
    def st(d):
        r=R.random();n=R.choice(names);m=R.choice(names)
        if r<.45: return '%s = %s%s'%(n,n,''.join(' + '+val() for _ in range(R.randint(1,3))))
        if r<.5: return '%s += %s'%(n,val())
        if r<.6: return 'keep.push(%s)'%n
        if r<.66: return 'var k = %s keep.push(k)'%n
        if r<.7: return 'd["k" + str(i %% 3)] = %s'%n
        if r<.75: return '%s = %s'%(n,R.choice([m,'""','"new"','str(i)']))
        if r<.8: return 'o.f = %s'%n
        if r<.84: return 'if %s == %s { keep.push("same") }'%(n,m)
        if r<.88: return 'if len(%s) > 5 { keep.push(%s[2], len(%s)) }'%(n,n,n)
        if r<.91: return 'for c in %s { if len(%s) < 60 { %s = %s + c } }'%(n,n,n,n)
        if r<.94: return 'try { %s = %s + "p" + bad(i) } catch(e) { keep.push(%s) }'%(n,n,n)
        if d<2: return 'for (var j%d = 0; j%d < %d; j%d++) { %s }'%(d,d,R.randint(1,4),d,' '.join(st(d+1) for _ in range(R.randint(1,3))))
        return 'keep.push(%s.upper())'%n
    ret=R.choice(['s','t','[s,t,keep,d,o.f]','s + t','[s,t,keep,d,o.f]'])
    extra=R.choice(['','','','var g = func() { return s } keep.push(g())','keep.push(id(s)) s = s + "after"'])
    return '''func f%d(n) { var s = %s var t = "" var k = "q" var keep = [] var d = {} var o = O()
 for (var i = 0; i < n; i++) { if len(s) > 400 { s = "" } if len(t) > 400 { t = "" } if len(keep) > 40 { keep = [] } %s }
 %s keep.push(s) s = s + "!" keep.push(s) return %s }
'''%(f,R.choice(['""','"st"']),' '.join(st(0) for _ in range(R.randint(1,6))),extra,ret)
bad=0
for seed in range(10):
    R=random.Random(seed);n=60
    src='class O { func init() { this.f = "" } }\nfunc id(x) { return x }\nfunc bad(i) { if i % 2 == 0 { raise "no" } return "yes" }\n'+''.join(gen(R,f) for f in range(n))
    src+='var g = "" for (var z = 0; z < 50; z++) { g = g + "a" + str(z) if z == 20 { h = g } } showln(g, h)\nvar h = ""\n'.replace(' if z == 20 { h = g }',' if z == 20 { u.push(g) }').replace('showln(g, h)','showln(g, u)').replace('var g','var u = [] var g',1)
    src+=''.join('try { showln(%d, str(f%d(%d))) } catch(e) { showln(%d, "error", e) }\n'%(f,f,R.choice([1,3,12]),f) for f in range(n))
    open(D+'/tf.dgn','w').write(src);o=[]
    for h,n2 in ((REF,'a'),(ROOT,'b')):
        c=subprocess.run([h+'/dragon','-c',D+'/tf.dgn','-o',D+'/tf'+n2],env=dict(os.environ,DRAGON_HOME=h),capture_output=True,text=True)
        if c.returncode: print(c.stdout[:400],c.stderr[:300]);sys.exit(1)
        r=subprocess.run([D+'/tf'+n2],capture_output=True,timeout=100);o.append(r.stdout.decode('utf-8','replace').splitlines()+[str(r.returncode)])
    if o[0]!=o[1]:
        bad+=1
        for a,b in zip(*o):
            if a!=b: print(seed,'\n',a[:300],'\n',b[:300]);break
print('bad',bad,'lines',len(o[0]))
sys.exit(bad>0)
