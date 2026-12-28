"""Generate real host projects containing a package and verify their wiring."""
import json, os, shutil, subprocess, tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH=os.environ.get('DRAGON_TEST_PATH',''),DRAGON_HOME=str(root),DRAGON_PACKAGES='')
def build(platform,success=True):
    out=tmp/platform
    # `init` writes the project without running Gradle or dotnet, which could not
    # download the made-up dependencies below.
    command=[root/'dragon','build',app,'--platform',platform,'-o',out]
    if platform in ('android','windows'):command=[root/'dragon',platform,'init','-o',out]
    r=subprocess.run(command,cwd=app if platform in ('android','windows') else tmp,env=env,capture_output=True,timeout=60)
    assert (r.returncode==0)==success,(r.stdout,r.stderr)
    if not success:assert b'invalid plugin' in r.stdout+r.stderr
    return out
with tempfile.TemporaryDirectory() as d:
    tmp=Path(d)
    app=tmp/'sample'
    shutil.copytree(root/'examples/counter',app)
    src=app/'lib/main.dgn'
    src.write_text('import "package:echo" as *\n'+src.read_text())
    package=app/'packages/echo'
    (package/'lib').mkdir(parents=True)
    (package/'lib/echo.dgn').write_text('func echo(v) {return v}')
    meta={'name':'echo','android':{'plugin':'Echo','permissions':['android.permission.RECORD_AUDIO'],'gradle':['org.example:echo:1.2']},
          'windows':{'plugin':'Echo','nuget':['Example.Echo:1.2']},
          'ios':{'plugin':'Echo','infoPlist':{'NSMicrophoneUsageDescription':'Record "audio"'}}}
    manifest=package/'package.json'
    manifest.write_text(json.dumps(meta))
    sources={'android':('kotlin','kt','package org.dragonlang.runtime\nclass Echo(ctx: PluginContext): DragonPlugin { override val namespace = "echo" }'),
             'ios':('swift','swift','final class Echo: DragonPlugin { let namespace = "echo"; init(context: PluginContext) {} }'),
             'windows':('cs','cs','namespace DragonRuntime { class Echo : DragonPluginBase { public override string Namespace => "echo"; public Echo(PluginContext ctx) {} } }')}
    for name,(folder,ext,code) in sources.items():
        path=package/'native'/name/folder/('Echo.'+ext)
        path.parent.mkdir(parents=True)
        path.write_text(code)
        dest=build(name)
        assert [p.read_text() for p in dest.rglob(path.name)]==[code]
        registry=next(dest.rglob('DragonPlugins.'+ext)).read_text()
        assert registry.count('Echo(')==1
        if name=='android':
            xml=ET.parse(dest/'app/src/main/AndroidManifest.xml')
            assert 'android.permission.RECORD_AUDIO' in str([x.attrib for x in xml.iter()])
            assert 'org.example:echo:1.2' in (dest/'app/build.gradle.kts').read_text()
        if name=='windows':
            assert ET.parse(dest/'DragonApp.csproj').find('.//PackageReference').attrib=={'Include':'Example.Echo','Version':'1.2'}
        if name=='ios':
            assert json.dumps('Record "audio"') in (dest/'project.yml').read_text()
        print('PASS',name,'package source, registry and metadata')
    meta['ios']['plugin']='Echo()'
    manifest.write_text(json.dumps(meta))
    build('ios',False)
    print('PASS invalid plugin class rejected')
    src.write_text(''.join(f'import "package:dragon_{m}" as *\n' for m in ['audio','web','net'])+(root/'examples/counter/lib/main.dgn').read_text())
    # net needs no libcurl in an app: Java, Foundation and WinHTTP do the work.
    for name,lib in [('android','libcurl.so'),('ios','libcurl.a'),('windows','libcurl.dll')]:
        if name=='windows':
            dll=app/'native/windows/dll'/lib
            dll.parent.mkdir(parents=True)
            dll.write_bytes(b'copy-test\x00\xff')
        dest=build(name)
        registry=next(dest.rglob('DragonPlugins.*')).read_text()
        assert all(registry.count('Dragon'+m+'Plugin(')==1 for m in ['Audio','Web'])
        deps=json.loads((dest/'native-dependencies.json').read_text())
        assert not any(lib in v or 'winhttp.dll' in v for v in deps.values()),deps
        if name=='android':
            xml=ET.parse(dest/'app/src/main/AndroidManifest.xml')
            assert xml.find('application/service') is not None
        if name=='ios':assert 'UIBackgroundModes' in (dest/'project.yml').read_text()
        if name=='windows':assert (dest/lib).read_bytes()==(dest/'Native'/lib).read_bytes()==dll.read_bytes()
        print('PASS',name,'audio, web, network and native dependencies')
