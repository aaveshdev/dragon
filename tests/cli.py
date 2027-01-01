#!/usr/bin/env python3
"""Command line behaviour: create, bare run, repl, ui-dump, migrate, help, targets."""
import json, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'dragon')
fails = 0


def run(args, **kw):
    return subprocess.run([D] + args, capture_output=True, text=True, timeout=120, **kw)


def check(name, ok, detail=''):
    global fails
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '  ' + detail))
    if not ok:
        fails += 1


with tempfile.TemporaryDirectory() as t:
    r = run([])
    check('usage without arguments', 'USAGE:' in r.stdout and 'dragon create' in r.stdout and '--repl' in r.stdout)
    r = run(['--version'])
    check('version', re.match(r'Dragon v\d+\.\d+\.\d+\nBuild: +\d{4}-\d\d-\d\d\nTarget: +\w+-\w+\n', r.stdout))
    for topic in ['create', 'build', 'run', 'repl', 'ui-dump', 'migrate']:
        r = run(['help', topic])
        check('help ' + topic, r.returncode == 0 and r.stdout.strip() != '', r.stdout)

    r = run(['create', 'demo', '--package', 'com.example.demo'], cwd=t)
    m = json.load(open(os.path.join(t, 'demo/package.json'))) if r.returncode == 0 else {}
    check('create', m.get('package') == 'com.example.demo' and os.path.exists(os.path.join(t, 'demo/lib/pages/home.dgn')), r.stdout)
    check('create refuses a bad name', run(['create', '9bad'], cwd=t).returncode == 2)
    check('create refuses a non-empty directory', run(['create', 'demo'], cwd=t).returncode == 1)
    check('create refuses an unknown platform', run(['create', 'q', '--platforms', 'linux,foo'], cwd=t).returncode == 2)

    r = run(['ui-dump', 'demo', '--tap', 'Add one', '--tap', 'Add one', '--pretty'], cwd=t)
    check('ui-dump counts two taps', '"text": "2"' in r.stdout, r.stdout[-200:] + r.stderr)
    r = run(['build', 'demo', '--platform', 'android', '-o', os.path.join(t, 'out')], cwd=t)
    check('build android project', os.path.exists(os.path.join(t, 'out/app/src/main/jniLibs/arm64-v8a/libdragon_lib.so')), r.stdout)

    src = os.path.join(t, 'b.dgn')
    open(src, 'w').write('showln("bare")\nshowln(argv)\n(showln)("paren call")\nif (1+1)==2 { showln("cond") }\n')
    r = run([src, 'one', 'two words'])
    check('bare file with arguments and parentheses', r.stdout == 'bare\n[one, two words]\nparen call\ncond\n', r.stdout + r.stderr)

    session = '1+2\nvar x = 5\nx*2\nfunc f(a) {\n  return a+1\n}\nf(x)\nfunc f(a) { return a*100 }\nf(2)\n1/0\nundefined_thing\nx\nexit\n'
    r = run(['--repl'], input=session)
    out = r.stdout
    check('repl values', all(s in out for s in ['> 3\n', '> > 10\n', '6\n', '200\n']), out)
    check('repl errors', 'Division by zero' in out and "undefined variable 'undefined_thing'" in out, out)
    check('repl keeps state after errors', out.rstrip().endswith('5\n> ') or '> 5\n' in out, out)

    os.makedirs(os.path.join(t, 'mg'))
    open(os.path.join(t, 'mg/a.dgn'), 'w').write('var s = Scaffold(appBar: AppBar())\n')
    r = run(['migrate', os.path.join(t, 'mg')])
    check('migrate', 'Screen(' in open(os.path.join(t, 'mg/a.dgn')).read(), r.stdout)

    for target in ['linux-arm64', 'windows-x64', 'windows-arm64']:
        r = run(['-c', src, '--target', target, '-o', os.path.join(t, 'o-' + target)])
        check('target ' + target, r.returncode == 0, r.stdout)
    r = run(['-c', src, '--target', 'linux-x64,linux-arm64', '-o', os.path.join(t, 'multi')])
    check('multi-target', os.path.exists(os.path.join(t, 'multi-linux-x64')) and os.path.exists(os.path.join(t, 'multi-linux-arm64')), r.stdout)
    r = run(['-c', src, '--target', 'windows-x64', '--window', '-o', os.path.join(t, 'gui')])
    img = open(os.path.join(t, 'gui.exe'), 'rb').read()
    pe = int.from_bytes(img[60:64], 'little')
    check('--window sets the GUI subsystem', int.from_bytes(img[pe + 24 + 68:pe + 24 + 70], 'little') == 2)

print('cli suite: %s' % ('all passed' if not fails else '%d failed' % fails))
sys.exit(1 if fails else 0)
