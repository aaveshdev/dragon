"""Headless event batching and regeneration of missing iOS native outputs."""
import ctypes as c, json, os, plistlib, shutil, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH='',DRAGON_HOME=str(root),DRAGON_CC='/missing',CC='/missing',DRAGON_RUNTIME='/missing')
def run(*args,cwd=None):
    p=subprocess.run([root/'dragon',*args],cwd=cwd,env=env,capture_output=True,text=True,timeout=100)
    assert p.returncode==0,(args,p.stdout,p.stderr)
    return p.stdout
with tempfile.TemporaryDirectory() as d:
    tmp=Path(d)
    src=tmp/'touch.dgn'
    src.write_text('''import "dragon/ui" as *
var total=0
class Controls extends View {
    func build(context) {
        return Col(children: [Text(str(total)),Touch(framePaced: True,onPanUpdate: func(p){total=total+1},child: Text("game")),Touch(onPanUpdate: func(p){total=total+1},child:Text("normal"))])
    }
}
func main() {runApp(App(home: Screen(body: Controls())))}
''')
    libpath=tmp/'touch.so';run('--app',src,'-o',libpath)
    lib=c.CDLL(str(libpath))
    def api(name,r,*args):
        f=getattr(lib,'dgn_app_'+name);f.restype=r;f.argtypes=args;return f
    S=c.c_char_p;I=c.c_int64
    init=api('init',S,S,S);render=api('render',S);ev=api('event',c.c_int,S);dirty=api('is_dirty',c.c_int)
    assert init(str(tmp).encode(),b'{"width":320,"height":200}')==b''
    children=lambda:json.loads(render())['root']['content']['body']['children']
    items=children()
    assert items[1]['framePaced'] is True and 'framePaced' not in items[2],items
    key=items[1]['onPanUpdate'].encode()
    for i in range(100):assert ev(key+b':2,3')
    assert dirty() and children()[0]['text']=='100'
    assert not dirty()
    # Existing foreign Swift project, missing generated native directory.
    app=tmp/'project';shutil.copytree(root/'examples/counter',app)
    ios=app/'ios';(ios/'Sources').mkdir(parents=True)
    sentinel=ios/'Sources/custom.swift';sentinel.write_text('// preserved\n')
    project=ios/'project.yml';project.write_text('name: preserved\n')
    fw=ios/'Native/dragon_lib.xcframework'
    for sim in [True,False,True]:
        msg=run('ios','build',*(['--simulator'] if sim else []),cwd=app)
        assert 'kept' in msg and sentinel.read_text()=='// preserved\n'
        assert project.read_text()=='name: preserved\n'
        libs=plistlib.loads((fw/'Info.plist').read_bytes())['AvailableLibraries']
        assert len(libs)==(1 if sim and not (fw/'ios-arm64/libdragon_lib.a').exists() else 2)
        assert (ios/'Sources/dragon_lib.h').read_bytes()==(root/'app/app_header.h').read_bytes()
        for l in libs:
            folder=fw/l['LibraryIdentifier']
            assert (folder/l['LibraryPath']).stat().st_size>0
            assert (folder/'Headers/dragon_lib.h').read_bytes()==(root/'app/app_header.h').read_bytes()
    print('PASS frame-paced input event delivery and existing iOS project native header/metadata regeneration')
