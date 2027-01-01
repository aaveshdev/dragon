"""Fused text, block list fill, map indexing and bounded GC."""
import os
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = dict(os.environ, DRAGON_HOME=str(root), PATH=os.environ.get("DRAGON_TEST_PATH", ""))
code = r'''
func format_number(n: int) {
    return "hé🙂:" + str(n)
}
func test() {
    showln(format_number(0), format_number(-1))
    showln(format_number(-9223372036854775808))
    showln(format_number(9223372036854775807))
    var empty = fill_list(65537, null)
    showln(len(empty),empty[0],empty[32768],empty[65536])
    empty[65536] = 42
    gc()
    showln(empty[0],empty[65536],len(fill_list(-1,null)))
    var item = [42]
    var a = fill_list(65537, item)
    a[65536][0] = 99
    gc()
    showln(len(a),a[0][0],a[32768][0],a[65536][0])
    var rows = []
    var m = {}
    for (var i: int = 0; i < 20000; i++) {
        var row = [i, "k" + str(i)]
        row.push(row)
        rows.push(row)
        m["k" + str(i)] = i
    }
    gc()
    var valid = 0
    for (var i: int = 0; i < 20000; i++) {
        if rows[i][2][0] == i and rows[i][1] == "k" + str(i) and m["k" + str(i)] == i {valid++}
    }
    showln(valid)
    // Deleting from a collision cluster must preserve every remaining key,
    // even after a table grows or is rehashed.
    for (var i: int = 0; i < 5000; i++) {m.remove("k" + str(i*3))}
    valid=0
    for (var i: int = 0; i < 20000; i++) {
        if i<15000 and i%3==0 {
            if m["k"+str(i)]==null {valid++}
        } else {
            if m["k"+str(i)]==i {valid++}
        }
    }
    gc()
    showln(len(m), valid, rows[19999][2][0])
}
test()
'''
expected = ['hé🙂:0 hé🙂:-1', 'hé🙂:-9223372036854775808',
            'hé🙂:9223372036854775807', '65537 null null null',
            'null 42 0', '65537 99 99 99',
            '20000', '15000 20000 19999']
with tempfile.TemporaryDirectory() as directory:
    p = Path(directory)
    src = p / 'runtime.dgn'
    src.write_text(code, encoding='utf-8')
    for mode in ([], ['--generic']):
        out = p / 'runtime'
        subprocess.run([root/'dragon','-c',src,'-o',out,*mode],env=env,check=True,timeout=120)
        result = subprocess.run([out],env=env,check=True,capture_output=True,text=True,timeout=120)
        assert result.stdout.splitlines() == expected, (mode, result.stdout)
print('PASS native allocation, text, hash indexing and large object graph GC (optimized and generic)')
