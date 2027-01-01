"""Guarded scalar loop bounds: normal, unoptimised and generic executions."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(os.environ, DRAGON_HOME=str(ROOT))
SOURCE = r'''
func ascending(a: list[int], lo: int, hi: int) -> int {
    var s: int = 0
    for (var i: int = lo; i < hi; i++) { s = s + a[i] }
    return s
}
func descending(a: list[int], lo: int, hi: int, offset: int) -> int {
    var s: int = 0
    for (var i: int = hi; i >= lo; i--) { s = s + a[i-offset] }
    return s
}
func stride(a: list[int], b: list[int], n: int, base: int, factor: int) -> int {
    var s: int = 0
    for (var i: int = 0; i < n; i++) { s = s + a[base+i] * b[i*factor+base] }
    return s
}
func write(a: list[int], b: list[int], n: int) -> int {
    var s: int = 0
    for (var i: int = 0; i < n; i++) {
        a[i] = b[i] + 1
        s = s + b[i]
    }
    return s
}
func floats(a: list[float], b: list[float], n: int) -> float {
    var s: float = 0.0
    for (var i: int = 0; i < n; i++) { s = s + a[i] * b[i] }
    return s
}
func exits(a: list[int], n: int) -> int {
    var s: int = 0
    for (var i: int = 0; i < n; i++) {
        if i == 1 { continue }
        if i == 5 { break }
        s = s + a[i]
    }
    return s
}
func shrink(a) { a.pop() }
func changes(a: list[int], n: int) -> int {
    var s: int = 0
    for (var i: int = 0; i < n; i++) {
        if i == 2 { shrink(a) }
        s = s + a[i]
    }
    return s
}
func stepped(a: list[int], n: int, step: int) -> int {
    var s: int = 0
    for (var i: int = 0; i < n; i = i + step) { s = s + a[i] }
    return s
}
func maybe(a: list[int], n: int, j: int) -> int {
    var s: int = 0
    for (var i: int = 0; i < n; i++) {
        if i > 1 { j = i }
        s = s + a[j]
    }
    return s
}
func overflow(a: list[int], base: int, n: int) -> int {
    var s: int = 0
    for (var i: int = 0; i < n; i++) { s = s + a[i+base] }
    return s
}
func run() {
    var a = [1,2,3,4,5,6,7,8]
    showln(ascending(a,0,8))
    showln(ascending(a,2,5))
    showln(ascending(a,-3,0))
    showln(ascending(a,5,2))
    showln(ascending([],0,0))
    showln(descending(a,2,7,2))
    showln(descending(a,2,0,0))
    showln(stride(a,a,3,1,2))
    showln(stride(a,a,3,4,-1))
    showln(write(a,a,4),a)
    showln(floats([1.5,2.5,3.5],[2.5,3.5,4.5],3))
    showln(exits(a,100))
    showln(stepped(a,8,2))
    showln(maybe(a,5,-1))
    try {showln(maybe(a,5,999))} catch(e) {showln("caught")}
    showln(changes(a,4),a)
    try {showln(ascending(a,0,99))} catch(e) {showln("caught")}
    try {showln(ascending(a,-99,-98))} catch(e) {showln("caught")}
    try {showln(overflow(a,9223372036854775807,2))} catch(e) {showln("caught")}
    try {showln(overflow(a,-9223372036854775808,2))} catch(e) {showln("caught")}
    try {showln(stride(a,a,3,1,9223372036854775807))} catch(e) {showln("caught")}
}
run()
'''
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    src = tmp / "ranges.dgn"
    src.write_text(SOURCE)
    outputs = []
    for name, flags, setting in [("guarded", [], "1"), ("checked", [], "0"), ("generic", ["--generic"], "0")]:
        exe = tmp / name
        env = dict(ENV, DRAGON_BOUNDS=setting, DRAGON_BOUNDS_TRACE="1")
        build = subprocess.run([ROOT/"dragon", "-c", src, "-o", exe, *flags], env=env, text=True, capture_output=True, timeout=120)
        assert build.returncode == 0, build.stdout + build.stderr
        if name == "guarded":
            assert "range guard: t:stride " in build.stdout and "range guard: t:descending " in build.stdout, build.stdout
            assert "range guard: t:maybe " not in build.stdout, build.stdout
            print(build.stdout.strip())
        else:
            assert "range guard:" not in build.stdout, build.stdout
        run = subprocess.run([exe], env=env, text=True, capture_output=True, timeout=30)
        assert run.returncode == 0, (name, run.stdout, run.stderr)
        outputs.append(run.stdout)
    assert outputs[0] == outputs[1] == outputs[2], outputs
    # This compiler emits AArch64 directly; no external assembler is needed.
    cross = subprocess.run([ROOT/"dragon", "-c", src, "-o", tmp/"arm", "--target", "linux-arm64"], env=dict(ENV, DRAGON_BOUNDS_TRACE="1"), text=True, capture_output=True, timeout=120)
    assert cross.returncode == 0, cross.stdout + cross.stderr
    assert "range guard:" in cross.stdout, cross.stdout
print("Loop range guards: checked/generic parity and AArch64 compilation passed")
