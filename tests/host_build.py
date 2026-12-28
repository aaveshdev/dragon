"""Generate host test programs using only the Dragon compiler, then copy the test."""
import os,shutil,sys,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
target=sys.argv[1]
if target not in ['linux-arm64','linux-x64','windows-x64']:raise SystemExit('expected linux-arm64, linux-x64 or windows-x64')
out=root/'build'/target/'checks'
for src,flags,name in [('examples/int.dgn',[],'numbers'),('tests/nl2.dgn',['--lib'],'sample'),('examples/counter/lib/main.dgn',['--app'],'counter.dll' if target=='windows-x64' else 'libcounter.so')]:
    subprocess.run([root/'dragon','--target',target,'-c',root/src,*flags,'-o',out/name],env=dict(os.environ,PATH='',DRAGON_HOME=str(root)),check=True)
shutil.copy(root/'tests/native_host.py',out)
print(out)
