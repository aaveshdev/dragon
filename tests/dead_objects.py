"""What a function no longer uses must not stay in memory while it is in a loop."""
import os, subprocess, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = dict(os.environ, DRAGON_HOME=str(root))
PROGRAM = '''
class Node {
    left: Node
    right: Node
    func init(l: Node, r: Node) { this.left = l this.right = r }
}
func build(depth: int) -> Node {
    if depth == 0 { return Node(null, null) }
    return Node(build(depth - 1), build(depth - 1))
}
func count(t: Node) -> int {
    if t.left == null { return 1 }
    return 1 + count(t.left) + count(t.right)
}
func main() {
    var first: int = count(build(16))
    var kept: Node = build(10)
    var sum: int = 0
    for (var i: int = 0; i < 3000; i++) { sum = sum + count(build(6)) }
    showln(first, sum, gc("stats")[2] < 20000, count(kept))
}
main()
'''
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / 'p.dgn').write_text(PROGRAM)
    subprocess.run([str(root / 'dragon'), '-c', str(d / 'p.dgn'), '-o', str(d / 'p')], check=True, env=env)
    out = subprocess.run([str(d / 'p')], capture_output=True, text=True, check=True).stdout
    assert out == '131071 381000 True 2047\n', out
print('PASS objects that are no longer used go away during a loop')
