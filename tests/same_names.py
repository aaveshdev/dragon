"""Variables of the same name: separate blocks, and declarations that disagree."""
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRAGON = ROOT / "dragon"
ENV = dict(os.environ, DRAGON_HOME=str(ROOT))

EXPECTED = """7 [7, 8] int
[1.5, 2] number
9 [9, 4611686018427387904]
x-y
loop
over
[1.5, 2]
text!
0 1 0.5 1.5 
x5
0.5
[0.5, 1, 1]
[5, 6, 6]
2 1
1.5
1
[2]
9 [9, 8]
0 1 0.5 1.5 
x5
other
4
[2]
2
2 2
7
"""

REFUSED = {
    "nested block": "func f() {\n  var b: list[float] = [1]\n  if True { var b: list[int] = [7] }\n  showln(b)\n}\nf()\n",
    "same block": "var a = 1\nvar b: list[int] = [1]\nvar b: list[float] = [2]\nshowln(b)\n",
    "parameter": "func f(b: list[int]) {\n  showln(b)\n  if True { var b: list[float] = [1] }\n}\nf([3])\n",
}


def build(source, output):
    return subprocess.run([str(DRAGON), "-c", str(source), "-o", str(output)],
                          env=ENV, capture_output=True, text=True, timeout=120)


with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    result = build(ROOT / "tests/same_names.dgn", folder / "names")
    assert result.returncode == 0, result.stdout + result.stderr
    run = subprocess.run([str(folder / "names")], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and run.stdout == EXPECTED, run.stdout + run.stderr
    print("ok separate blocks")
    for name, text in REFUSED.items():
        source = folder / "refused.dgn"
        source.write_text(text)
        result = build(source, folder / "refused")
        said = result.stdout + result.stderr
        assert result.returncode != 0 and "b is declared with two types" in said, name + ": " + said
        assert "refused.dgn:3:" in said, name + ": " + said
        print("ok refused in", name)
