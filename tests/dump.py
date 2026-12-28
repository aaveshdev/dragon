"""dump-tokens / dump-ast / dump-lint [native] match the golden files in tests/dump."""
import os, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
def main():
    dragon = os.environ.get('DRAGON_UNDER_TEST') or str(root / 'dragon')
    env = dict(os.environ, DRAGON_HOME=str(root), PATH='/usr/bin:/bin')
    d = root / 'tests/dump'; n = 0
    for src in sorted(d.glob('*.dgn')):
        for cmd, ext, extra in (('dump-tokens', 'tokens', []), ('dump-ast', 'ast', []), ('dump-lint', 'lint', []), ('dump-lint', 'nlint', ['native'])):
            r = subprocess.run([dragon, cmd, src.name, *extra], cwd=d, env=env, capture_output=True, text=True, timeout=60)
            want = (d / (src.stem + '.' + ext)).read_text()
            assert r.stdout == want, f'{cmd} {src.name} {extra}: output differs from the golden file'
            n += 1
    print(f'dump: {n} outputs identical')
if __name__ == '__main__': main()
