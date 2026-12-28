"""Declared numbers, lists and class fields, in optimized and generic code."""
import os, re, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH=os.environ.get('DRAGON_TEST_PATH',''),DRAGON_HOME=str(root))
with tempfile.TemporaryDirectory() as folder:
    out=Path(folder)/'typed'
    for name in ['typed_numbers','typed_lists','typed_objects']:
        for args in ([],['--generic']):
            subprocess.run([root/'dragon','-c',root/'tests'/(name+'.dgn'),'-o',out,*args],env=env,check=True)
            text=subprocess.run([out],env=env,check=True,capture_output=True,text=True,timeout=60).stdout
            print(name,*args,text.strip().splitlines()[-1])
            assert re.search(r'checks \d+ failures 0$',text.strip()),text
print('PASS declared numbers, lists and class fields')
