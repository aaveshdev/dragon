import os
def fib(n): return n if n<2 else fib(n-1)+fib(n-2)
def mix(n):
    s=1
    for i in range(n): s=(s*31+i)&65535
    return s
def divide(n,d):
    a=5
    for i in range(n):
        a=(a*31+i)&2147483647; a-=a//d
    return a
def spring(n):
    x=0.0; v=1.0
    for i in range(n): v-=x*0.01; x+=v*0.01
    return x
def sieve(n,z,o):
    a=[z]*(n+1); f=0
    for i in range(2,n+1):
        if a[i]==z:
            f+=1
            for j in range(i+i,n+1,i): a[j]=o
    return f
class Ball:
    __slots__=('x','v','hits')
    def __init__(s,x,v): s.x=x; s.v=v; s.hits=0
    def step(s,dt):
        s.x+=s.v*dt
        if s.x>10: s.v=-s.v; s.hits+=1
        if s.x<0: s.v=-s.v; s.hits+=1
def balls(n):
    a=[Ball(i/5,1.0+i) for i in range(50)]
    for k in range(n):
        for b in a: b.step(0.01)
    return sum(b.hits for b in a)
def words(n):
    m={}
    for i in range(n):
        k="k"+str(i%500); m[k]=m.get(k,0)+i
    return len(m)
def add_lists(n,k):
    a,b,c=[0.0]*1000,[1.5]*1000,[0.25]*1000
    for r in range(n):
        b[r%1000]=float(r)
        for i in range(1000): a[i]=b[i]+c[i]*k
    return a[7]
def total(n):
    a,t=[3]*1000,0
    for r in range(n):
        a[r%1000]=r
        for x in a: t+=x
    return t
def shell(n):
    a=[0]*n; x=12345
    for i in range(n): x=x*48271%2147483647; a[i]=x
    gap=n//2
    while gap>0:
        for i in range(gap,n):
            v=a[i]; j=i
            while j>=gap and a[j-gap]>v: a[j]=a[j-gap]; j-=gap
            a[j]=v
        gap//=2
    return a[n//2]
def knap(items,cap):
    best=[0]*(cap+1)
    for i in range(1,items+1):
        w=i*7%91+5; v=i*13%83+1
        for c in range(cap,w-1,-1):
            t=best[c-w]+v
            if t>best[c]: best[c]=t
    return best[cap]
def matmul(n):
    a=[i%17 for i in range(n*n)]; b=[i%13 for i in range(n*n)]; c=[0]*(n*n)
    for i in range(n):
        for j in range(n):
            s=0
            for k in range(n): s+=a[i*n+k]*b[k*n+j]
            c[i*n+j]=s
    return c[n*n-5]
def gcd(a,b):
    while b: a,b=b,a%b
    return a
def gcds(n): return sum(gcd(i&1023,36) for i in range(1,n+1))
class Vec:
    __slots__=('x','y','z')
    def __init__(s,x,y,z): s.x=x; s.y=y; s.z=z
    def plus(s,o): return Vec(s.x+o.x,s.y+o.y,s.z+o.z)
    def times(s,k): return Vec(s.x*k,s.y*k,s.z*k)
    def dot(s,o): return s.x*o.x+s.y*o.y+s.z*o.z
def vecs(n):
    p=Vec(0.0,0.0,0.0); v=Vec(1.0,.5,.25); s=0.0
    for i in range(n): p=p.plus(v.times(.001)); s+=p.dot(v)
    return s
print({'shell':lambda:shell(1000000),'knap':lambda:knap(400,200000),'matmul':lambda:matmul(400),'gcds':lambda:gcds(20000000),'vecs':lambda:vecs(50000000),'divide_by':lambda:divide(100000000,int(os.environ.get('BY',7))),'add_lists':lambda:add_lists(300000,2.0),'total':lambda:total(300000),'fib':lambda:fib(35),'mix':lambda:mix(300000000),'divide':lambda:divide(100000000,7),'spring':lambda:spring(100000000),'sieve':lambda:sieve(10000000,0,1),'sieve_float':lambda:sieve(10000000,0.0,1.0),'balls':lambda:balls(2000000),'words':lambda:words(3000000),'objects':lambda:len([Ball(i,0.5) for i in range(1000000)]),'texts':lambda:len(["k"+str(i) for i in range(1000000)])}[os.environ['BENCH']]())
