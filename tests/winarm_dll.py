#!/usr/bin/env python3
"""Call the exports of a windows-arm64 DLL under Unicorn, the way a Windows host would.

Checks the Windows ARM64 calling convention at the export boundary: arguments in
x0..x7 and d0..d7, result in x0 or d0, x18 and the callee-saved registers
x19..x30 and d8..d15 preserved, and DllMain returning TRUE. The DLL is built
from tests/nl2.dgn. This is an instruction-level test, not a Windows loader.

Usage: winarm_dll.py [compiler]       Needs: pip install unicorn
"""
import os, struct, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    from unicorn.arm64_const import *
    from unicorn import UC_HOOK_CODE
except ImportError:
    print('SKIP windows-arm64 DLL exports: pip install unicorn')
    sys.exit(0)
sys.path.insert(0, ROOT + '/tests')
import importlib.util
spec = importlib.util.spec_from_file_location('winarm', ROOT + '/tests/winarm.py')
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)

compiler = sys.argv[1] if len(sys.argv) > 1 else ROOT + '/dragon'
tmp = tempfile.mkdtemp()
dll = os.path.join(tmp, 'lib')
r = subprocess.run([compiler, '--target', 'windows-arm64', '-c', ROOT + '/tests/nl2.dgn', '--lib', '-o', dll],
                   capture_output=True, text=True, env=dict(os.environ, DRAGON_HOME=ROOT))
if r.returncode:
    print('FAIL compile:', r.stdout.strip()[:200], r.stderr.strip()[:200])
    sys.exit(1)


class Dll(W.Emu):
    def __init__(self, path):
        super().__init__(path, [])
        d = self.data
        pe = struct.unpack_from('<I', d, 60)[0]
        assert struct.unpack_from('<H', d, pe + 22)[0] & 0x2000, 'not a DLL'
        exp_rva, _ = struct.unpack_from('<II', d, pe + 24 + 112)
        o = self.va2off(exp_rva)
        n, = struct.unpack_from('<I', d, o + 24)
        funcs, names, ords = struct.unpack_from('<III', d, o + 28)
        self.exports = {}
        for i in range(n):
            nm = struct.unpack_from('<I', d, self.va2off(names) + 4 * i)[0]
            ordi = struct.unpack_from('<H', d, self.va2off(ords) + 2 * i)[0]
            fr = struct.unpack_from('<I', d, self.va2off(funcs) + 4 * ordi)[0]
            self.exports[self.cstr_at(nm)] = self.base + fr
        self.entry = self.base + self.entry_rva
        uc = self.uc
        uc.reg_write(UC_ARM64_REG_X18, W.TEB)

    def call(self, addr, ints=(), floats=()):
        uc = self.uc
        poison = {}
        for k in list(range(19, 29)):
            poison[k] = 0x1111111100000000 + k
            uc.reg_write(UC_ARM64_REG_X0 + k, poison[k])
        uc.reg_write(UC_ARM64_REG_X29, 0x2222222222222222)
        dp = {}
        for k in range(8, 16):
            dp[k] = 0x3333333300000000 + k
            uc.reg_write(UC_ARM64_REG_D0 + k, dp[k])
        for i, v in enumerate(ints):
            uc.reg_write(UC_ARM64_REG_X0 + i, v & 0xffffffffffffffff)
        for i, f in enumerate(floats):
            uc.reg_write(UC_ARM64_REG_D0 + i, struct.unpack('<Q', struct.pack('<d', f))[0])
        uc.reg_write(UC_ARM64_REG_SP, W.STACK_TOP - 4096)
        uc.reg_write(UC_ARM64_REG_X30, W.EXIT_ADDR)
        try:
            uc.emu_start(addr, 0, count=50000000)
        except W.Done as e:
            if e.args[0][0] != 'return':
                raise
        for k, v in poison.items():
            assert uc.reg_read(UC_ARM64_REG_X0 + k) == v, 'x%d not preserved' % k
        assert uc.reg_read(UC_ARM64_REG_X29) == 0x2222222222222222, 'x29 not preserved'
        for k, v in dp.items():
            assert uc.reg_read(UC_ARM64_REG_D0 + k) & 0xffffffffffffffff == v, 'd%d not preserved' % k
        assert uc.reg_read(UC_ARM64_REG_X18) == W.TEB, 'x18 changed'
        return self.x(0), self.d0()

    def cstring(self, s):
        p = self.alloc(len(s) + 1)
        self.wr(p, s.encode() + b'\0')
        return p


e = Dll(dll + '.dll')
bad = 0


def check(label, got, want):
    global bad
    if got == want:
        print('PASS', label)
    else:
        print('FAIL', label, 'got', got, 'want', want)
        bad += 1


rv, _ = e.call(e.entry, [e.base, 1, 0])
check('DllMain(PROCESS_ATTACH) returns TRUE', rv & 0xffffffff, 1)
x = e.exports
check('add(2,3)', e.call(x['add'], [2, 3])[0], 5)
check('add(-7,3)', e.call(x['add'], [-7, 3])[0] - (1 << 64), -4)
check('fact(10)', e.call(x['fact'], [10])[0], 3628800)
check('fib(20)', e.call(x['fib'], [20])[0], 6765)
check('hyp(3.0,4.0) in d0', e.call(x['hyp'], [], [3.0, 4.0])[1], 5.0)
check('isbig(101)', e.call(x['isbig'], [101])[0] & 0xffffffff, 1)
p = e.call(x['greet'], [e.cstring('Aavesh')])[0]
check('greet("Aavesh")', e.cstr(p), b'hi Aavesh!')
check('lens("dragon")', e.call(x['lens'], [e.cstring('dragon')])[0], 12)
l = e.call(x['words'], [e.cstring('a bb ccc')])[0]
n = e.call(x['dgn_strlist_len'], [l])[0]
item = e.cstr(e.call(x['dgn_strlist_get'], [l, 2])[0])
check('words("a bb ccc") has 3 items, third is ccc', (n, item), (3, b'ccc'))
sys.exit(1 if bad else 0)
