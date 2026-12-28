#!/usr/bin/env python3
"""Win32 desktop executable for windows-arm64 against mocked USER32, under Unicorn.

Runs the counter example built with --desktop: the window class is registered, controls
are created through CreateWindowExW (twelve arguments, the last four on the stack), one
click message is delivered to the window procedure, and the controls are rebuilt with
the new count. The same sequence is checked for windows-x64 in tests/winabi.py.
Needs: pip install unicorn
"""
import importlib.util, os, struct, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    from unicorn.arm64_const import *
except ImportError:
    print('SKIP windows-arm64 desktop UI: pip install unicorn')
    sys.exit(0)
spec = importlib.util.spec_from_file_location('winarm', ROOT + '/tests/winarm.py')
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)

CALLBACK_RETURN = W.THREAD_EXIT + 0x100


class Ui(W.Emu):
    def __init__(self, path):
        super().__init__(path, [])
        self.uc.mem_write(CALLBACK_RETURN, struct.pack('<I', 0xd65f03c0))
        self.uc.hook_add(W.UC_HOOK_CODE, self.on_callback_return, begin=CALLBACK_RETURN, end=CALLBACK_RETURN + 4)
        self.proc = None
        self.captions = []
        self.polls = 0
        self.saved = None

    def wide(self, p):
        out = bytearray()
        while True:
            c = self.rd(p + len(out), 2)
            if c == b'\0\0':
                return out.decode('utf-16-le')
            out += c

    def c_RegisterClassW(self):
        self.proc = struct.unpack('<Q', self.rd(self.x(0) + 8, 8))[0]
        return 1

    def c_CreateWindowExW(self):
        parent = self.stack_arg(0)
        if parent:
            self.captions.append((self.wide(self.x(1)), self.wide(self.x(2)), self.stack_arg(1)))
            return 40 + self.stack_arg(1)
        return 9

    def c_GetMessageW(self):
        self.polls += 1
        return 1 if self.polls == 1 else 0

    def c_DispatchMessageW(self):
        uc = self.uc
        self.saved = uc.context_save()
        self.resume = uc.reg_read(UC_ARM64_REG_X30)
        for i, v in enumerate((9, 273, 2, 42)):
            uc.reg_write(UC_ARM64_REG_X0 + i, v)
        uc.reg_write(UC_ARM64_REG_X30, CALLBACK_RETURN)
        uc.reg_write(UC_ARM64_REG_PC, self.proc)

    def on_callback_return(self, uc, addr, size, user):
        uc.context_restore(self.saved)
        uc.reg_write(UC_ARM64_REG_X0, 0)
        uc.reg_write(UC_ARM64_REG_PC, self.resume)

    def c_GetClientRect(self):
        self.wr(self.x(1) + 8, struct.pack('<ii', 800, 600))
        return 1

    def noop(self):
        return 1
    c_GetStockObject = c_GetModuleHandleW = c_LoadCursorW = c_SetTimer = c_DestroyWindow = noop
    c_SendMessageW = c_DefWindowProcW = c_PostQuitMessage = c_EnableWindow = noop
    c_TranslateMessage = c_ShowWindow = c_SetWindowTextW = noop


tmp = tempfile.mkdtemp()
exe = os.path.join(tmp, 'desktop')
r = subprocess.run([ROOT + '/dragon', '--target', 'windows-arm64', '--desktop', '-c', ROOT + '/examples/counter/lib/main.dgn', '-o', exe],
                   capture_output=True, text=True, env=dict(os.environ, DRAGON_HOME=ROOT))
if r.returncode:
    print('FAIL compile', r.stdout.strip()[:200])
    sys.exit(1)
e = Ui(exe + '.exe')
code = e.run()
want = [('STATIC', 'Count 0', 1), ('BUTTON', 'Add', 2), ('STATIC', 'Count 1', 1), ('BUTTON', 'Add', 2)]
if e.captions == want and code[0] in ('exit', 'return') and code[1] == 0:
    print('PASS windows-arm64 desktop UI: window class, controls through CreateWindowExW, click and rebuild (mocked USER32)')
    sys.exit(0)
print('FAIL', code, e.captions)
sys.exit(1)
