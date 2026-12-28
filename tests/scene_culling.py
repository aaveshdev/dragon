"""CPU model of Android conservative mesh-range culling.
Optional --game-zip measures submitted vertices for actual Ironstrike assets.
Does not run OpenGL or measure FPS.
"""
import argparse, itertools, math, random, statistics, struct, zipfile
from pathlib import Path

def outside(b, planes):
    if not all(math.isfinite(x) for x in b): return False
    for a,c,d,e in planes:
        x,y,z = (q*b[i+3 if q>=0 else i] for i,q in enumerate((a,c,d)))
        if x+y+z+e < -0.0001*(abs(x)+abs(y)+abs(z)+abs(e)+1): return True
    return False

def local(planes,x,y,z,yaw):
    cs,sn=math.cos(yaw),math.sin(yaw)
    return [(a*cs-c*sn,b,a*sn+c*cs,a*x+b*y+c*z+e) for a,b,c,e in planes]

def dot(a,b):return sum(x*y for x,y in zip(a,b))
def corners(b):return list(itertools.product(*[(b[i],b[i+3]) for i in range(3)]))
def camera(x,y,z,yaw,pitch=0,aspect=900/520,fov=72,far=170):
    cp=math.cos(pitch)
    f=(-math.sin(yaw)*cp,math.sin(pitch),math.cos(yaw)*cp)
    r=(-math.cos(yaw),0,-math.sin(yaw))
    u=(r[1]*f[2]-r[2]*f[1],r[2]*f[0]-r[0]*f[2],r[0]*f[1]-r[1]*f[0])
    t=1/math.tan(math.radians(fov)/2)
    s=t/aspect
    p=[tuple(f[i]+side*s*r[i] for i in range(3)) for side in (1,-1)]
    p += [tuple(f[i]+side*t*u[i] for i in range(3)) for side in (1,-1)]
    p += [f,tuple(-v for v in f)]
    return [(*v,-dot(v,(x,y,z))+(0 if i<4 else -.1 if i==4 else far)) for i,v in enumerate(p)]

def model():
    rng=random.Random(27)
    for _ in range(5000):
        b=[rng.uniform(-50,50) for _ in range(3)]
        b += [v+rng.uniform(0,40) for v in b]
        planes=camera(*(rng.uniform(-50,50) for _ in range(3)),rng.uniform(-math.pi,math.pi),rng.uniform(-1,1))
        x,y,z=(rng.uniform(-50,50) for _ in range(3)); yaw=rng.uniform(-math.pi,math.pi)
        cs,sn=math.cos(yaw),math.sin(yaw)
        world=[(cs*a+sn*c+x,b+y,-sn*a+cs*c+z) for a,b,c in corners(b)]
        if outside(b,local(planes,x,y,z,yaw)):
            assert any(all(dot(plane[:3],v)+plane[3]<0 for v in world) for plane in planes)
    assert not outside([-1,-1,-1,1,1,1],[(1,0,0,1)])
    assert not outside([float('nan'),0,0,1,1,1],[(1,0,0,-10)])
    assert outside([1,1,1,2,2,2],[(1,0,0,-10)])
    print('PASS 5000 transformed box checks, touching-plane and nonfinite fallback')

def asset_ranges(data):
    assert data[:4]==b'DGM1'
    count,=struct.unpack_from('<I',data,4); pos=8; total=0; parts=[]
    for _ in range(count):
        nl,=struct.unpack_from('<I',data,pos);pos+=4+nl
        n,=struct.unpack_from('<I',data,pos);pos+=4;total+=n
        ranges=[]
        if n>=768 and n%3==0:
            for start in range(0,n,768):
                end=min(start+768,n)
                xyz=[struct.unpack_from('<3f',data,pos+i*32) for i in range(start,end)]
                b=[min(r[j] for r in xyz) for j in range(3)]+[max(r[j] for r in xyz) for j in range(3)]
                ranges.append((end-start,b))
        else: ranges=[(n,None)]
        parts.append(ranges);pos+=n*32
    assert pos==len(data)
    return total,parts

def assets(path):
    with zipfile.ZipFile(path) as z:
        cameras={'downtown':(24,1.6,5,0),'highlands':(20,1.6,14,-.78),
                 'sandstone':(28,1.6,4,0),'refinery':(6,1.6,28,-1.57)}
        for name,c in cameras.items():
            key=next(k for k in z.namelist() if k.endswith('/assets/'+name+'.mesh'))
            total,parts=asset_ranges(z.read(key))
            ratios=[];calls=[]
            for yaw in [c[3]+i*math.pi/4 for i in range(8)]:
                p=camera(*c[:3],yaw)
                culled=0;draw=0
                for ranges in parts:
                    run=False
                    for n,b in ranges:
                        if b is not None and outside(b,p):culled+=n;run=False
                        elif not run:draw+=1;run=True
                ratios.append(100*culled/total);calls.append(draw)
            print(f'{name}: {total} vertices, {len(parts)} original parts, median culled {statistics.median(ratios):.1f}%, range {min(ratios):.1f}–{max(ratios):.1f}%, median draws {statistics.median(calls):.0f}')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--game-zip',type=Path);a=p.parse_args()
    model()
    if a.game_zip:assets(a.game_zip)
