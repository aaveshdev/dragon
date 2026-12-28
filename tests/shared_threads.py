"""Run actual Dragon workers and GC through a concurrently called native library."""
from pathlib import Path
import ctypes as c, concurrent.futures as cf, os, subprocess, tempfile
root=Path(__file__).resolve().parents[1]
env=dict(os.environ,PATH='',DRAGON_HOME=str(root))
with tempfile.TemporaryDirectory() as d:
    src=Path(d)/'workers.dgn'
    src.write_text('''import "thread"
func worker(x: int) -> int {sleep(0.001) return x*3}
func calculate(x: int) -> int {
    var job=thread.spawn(worker,[x])
    gc()
    return await job
}
func failed(x: int) -> int {raise "worker failed"}
func recover(x: int) -> int {
    try {var result=await thread.spawn(failed,[x])} catch (why) {return x+1}
    return 0
}
''')
    subprocess.run([root/'dragon','--lib',src,'-o',Path(d)/'workers'],check=True,env=env)
    lib=c.CDLL(str(Path(d)/'libworkers.so'))
    for fn in [lib.calculate,lib.recover]:
        fn.argtypes=[c.c_int64]
        fn.restype=c.c_int64
    with cf.ThreadPoolExecutor(6) as e:
        assert list(e.map(lib.calculate,range(500)))==[3*i for i in range(500)]
        assert list(e.map(lib.recover,range(50)))==[i+1 for i in range(50)]
    print('PASS concurrent callers, worker sleep, GC, joins and exception recovery')
