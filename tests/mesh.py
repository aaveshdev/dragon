"""Lossless mesh sidecars and conservative clip-plane math (CPU model)."""
import math, random, struct, sys, itertools, statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ironstrike/tools'))
from index_meshes import MAPS, verify, unpack
from scene_culling import camera, outside
assets=ROOT/'ironstrike/assets'
for name in MAPS:
    original=(assets/(name+'.mesh')).read_bytes()
    encoded=(assets/(name+'.dgi')).read_bytes()
    verify(original,encoded)
    print(f'PASS {name}: exact material and ordered triangle bytes; indexed size {len(encoded):,}/{len(original):,}')
# Compare Metal clip extraction with direct homogeneous point tests.
rng=random.Random(28)
for _ in range(5000):
    m=[rng.uniform(-5,5) for _ in range(16)]
    planes=[]
    for axis,sign in ((0,1),(0,-1),(1,1),(1,-1),(2,0),(2,-1)):
        planes.append([m[c*4+axis] if sign==0 else m[c*4+3]+sign*m[c*4+axis] for c in range(4)])
    p=[rng.uniform(-20,20) for _ in range(3)]+[1]
    x,y,z,w=[sum(m[c*4+r]*p[c] for c in range(4)) for r in range(4)]
    expected=[w+x,w-x,w+y,w-y,z,w-z]
    actual=[sum(a*b for a,b in zip(q,p)) for q in planes]
    assert all(math.isclose(a,b,abs_tol=1e-9) for a,b in zip(expected,actual))
print('PASS 5000 Metal clip-plane extractions')
# Sample the actual indexed chunk boundaries at the game's spawn.
for name in ('sandstone','pineridge'):
    data=(assets/(name+'.dgi')).read_bytes(); parts=[]
    count,=struct.unpack_from('<I',data,4); pos=8; total=0
    for _ in range(count):
        nl,=struct.unpack_from('<I',data,pos);pos+=4+nl
        nv,ni=struct.unpack_from('<II',data,pos);pos+=8;total+=ni
        v=[struct.unpack_from('<3f',data,pos+i*32) for i in range(nv)]
        pos+=nv*32
        ix=[i for i, in struct.iter_unpack('<H',data[pos:pos+ni*2])]
        pos+=ni*2
        ranges=[]
        for start in range(0,ni,768):
            xyz=[v[i] for i in ix[start:start+768]]
            ranges.append((len(xyz),[min(r[j] for r in xyz) for j in range(3)]+[max(r[j] for r in xyz) for j in range(3)]))
        parts.append(ranges)
    ratio=[]; draws=[]
    for yaw in [i*math.pi/4 for i in range(8)]:
        planes=camera(30,1.62,4,yaw)
        culled=draw=0
        for ranges in parts:
            run=False
            for n,b in ranges:
                if outside(b,planes):culled+=n;run=False
                elif not run:draw+=1;run=True
        ratio.append(100*culled/total);draws.append(draw)
    print(f'{name}: illustrative eight-view median culling {statistics.median(ratio):.1f}% of submitted index references; {statistics.median(draws):.1f} draw ranges (not GPU FPS)')
