"""Test generated application events without a window system."""
import json, os, subprocess as sp, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH='',DRAGON_HOME=str(root),DRAGON_PACKAGES='',LD_BIND_NOW='1')
with tempfile.TemporaryDirectory() as td:
    dst=Path(td)/'app'
    sp.run([root/'dragon','build',root/'examples/controls','--platform','linux','-o',dst],env=env,check=True)
    def frames(*events):
        result=sp.check_output([dst,'--dump-frame',*events],env=env,timeout=15)
        return [json.loads(line)['root']['content']['body']['children'] for line in result.splitlines()]
    initial=frames()[0]
    assert [x['type'] for x in initial]==['text','textField','sizedBox','stack','slider']
    text=initial[1]['onChanged']+':é:🙂'
    edited=frames(text)[-1]
    assert edited[0]['text']==edited[1]['value']=='é:🙂'
    updated=frames(text,edited[-1]['onChanged']+':0.9')[-1]
    progress,percent=updated[3]['children']
    assert updated[-1]['value']==progress['value']==0.9 and percent['text']=='90%'
    print('PASS controls, UTF-8 input, slider event, progress and display formatting')
    sp.run([root/'dragon','build',root/'examples/selection','--platform','linux','-o',dst],env=env,check=True)
    initial=frames()[0]
    text,menu,flow,grid=initial
    assert flow['type']=='wrap' and grid['type']=='grid' and grid['columns']==2
    assert grid['children'][0]['padding']['t']==6 and grid['children'][1]['ignoring']
    event=menu['onChanged']+':'
    for choice in ['1','-1','3']:
        assert frames(event+choice)[-1][0]['text']=='Sky'
    changed=frames(event+'2')[-1]
    assert changed[0]['text']=='Leaf' and changed[1]['selected']==2
    assert changed[2]['children'][2]['selected']
    restored=frames(event+'2',changed[2]['children'][0]['onChanged'])[-1]
    assert restored[0]['text']=='Sky' and restored[1]['selected']==0
    print('PASS grid and wrap frames, disabled dropdown, bounds and radio changes')
