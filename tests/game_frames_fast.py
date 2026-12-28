"""Game primitives, custom painter interoperability, and deferred callback delivery."""
import ctypes as c,json,os,subprocess,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    tmp=Path(d)
    src=tmp/'frame.dgn'
    src.write_text('''import "dragon/ui" as *
import "package:dragon_game" as *
import "package:dragon_game/ui" as *
class Probe extends Game {
    func init() { super.init(width: 100, height: 100) this.total = 0 }
    func update(dt) { me = this
        Platform.invoke("gyro.read", {}, func(r) { me.total += r.n })
    }
    func draw(g) {
        col = 0xFF123456
        g.rect(1,2,3,4,col)
        g.rrect(1,2,3,4,5,col)
        g.circle(6,7,8,col)
        g.ellipse(10,20,3,4,col)
        g.ring(6,7,8,2,col)
        g.line(1,2,3,4,2,col)
        g.polygon([[1,2],[3,4],[5,6]],col)
        g.text("é🙂",1,2,12,col,"center",True)
        g.add(func(cv) { cv.drawRect(7,8,9,10,Paint(color: Color(0xFFFFFFFF))) })
        g.text(str(this.total),0,0,12,col)
    }
}
func main(){ runApp(App(home:Screen(body:GameView(Probe())))) }
''')
    libpath=tmp/'game.so'
    subprocess.run([root/'dragon','--app',src,'-o',libpath],env=dict(os.environ,DRAGON_HOME=str(root),PATH=''),check=True)
    lib=c.CDLL(str(libpath))
    def api(name,rest,*args):
        f=getattr(lib,'dgn_app_'+name); f.restype=rest; f.argtypes=args; return f
    S=c.c_char_p; I=c.c_int64
    init=api('init',S,S,S);render=api('render',S)
    tick=api('tick',I,I);calls=api('platform_calls',S)
    result=api('platform_result',c.c_int,S,S);dirty=api('is_dirty',c.c_int)
    assert init(str(tmp).encode(),b'{"width":100,"height":100,"top":0,"bottom":0}')==b''
    def canvases(x):
        if isinstance(x,dict):
            if x.get('type')=='canvas':yield x
            for v in x.values():yield from canvases(v)
        elif isinstance(x,list):
            for v in x:yield from canvases(v)
    def ops(): return list(canvases(json.loads(render())))[0]['ops']
    o=ops()
    assert [x['op'] for x in o]==['rect','rect','rrect','circle','oval','circle','line','path','text','rect','text'],o
    assert o[1]['paint']=={'color':'#FF123456'},o[1]
    assert o[5]['paint']['style']=='stroke' and o[6]['paint']['cap']=='round'
    assert o[7]['cmds']==[['M',1,2],['L',3,4],['L',5,6],['Z']]
    assert o[8]['text']=='é🙂' and o[8]['style']['weight']==800
    assert o[9]['paint']['color']=='#FFFFFFFF'
    tick(10000)
    for i in range(1,101):
        assert tick(10000+i*16)==16
        pending=json.loads(calls())
        gyro=[x for x in pending if x['method']=='gyro.read']
        assert len(gyro)==1,pending
        assert result(gyro[0]['id'].encode(),b'{"n":2}') and dirty()
    assert not result(b'unknown',b'{}')
    assert ops()[-1]['text']=='200' and not dirty()
print('PASS game primitive output, custom painter and 100 deferred gyro replies')
