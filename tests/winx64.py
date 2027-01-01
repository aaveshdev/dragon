#!/usr/bin/env python3
"""Run windows-x64 PE images (and DLLs they load) in the Unicorn x86-64 emulator.

A test harness, not Windows. It maps the PE sections at their preferred base, fills the import table with stub
addresses and implements the few msvcrt / kernel32 functions the compiler's programs import, following the
Windows x64 calling convention (arguments in rcx, rdx, r8, r9 then the stack above the 32 byte shadow space;
variadic doubles travel in the integer slots). Libraries named with --dll are mapped too and found by
LoadLibraryA / GetProcAddress, so a foreign call executes real code compiled for the Microsoft x64 ABI.
It validates generated code and the PE layout. It does not prove the image loads on a real Windows machine.

Usage: winx64.py image.exe [--dll lib.dll]... [-- args...]    (prints program output, exits with its status)
Needs: pip install unicorn
"""
import math, re, struct, sys
from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE, UcError
from unicorn.x86_const import *

PAGE = 0x1000
STACK_TOP = 0x7f000000
STACK_SIZE = 8 * 1024 * 1024
HEAP_BASE = 0x20000000
HEAP_SIZE = 256 * 1024 * 1024
DATA_BASE = 0x10000000
HOOK_BASE = 0x70000000
EXIT_ADDR = 0x6ff00000


class Done(Exception):
    def __init__(self, code):
        self.code = code


def up(n, a=PAGE):
    return (n + a - 1) // a * a


class Image:
    def __init__(self, path):
        self.path = path
        d = self.data = open(path, 'rb').read()
        assert d[:2] == b'MZ'
        pe = struct.unpack_from('<I', d, 60)[0]
        assert d[pe:pe + 4] == b'PE\0\0'
        machine, nsec, _, _, _, optsize, _ = struct.unpack_from('<HHIIIHH', d, pe + 4)
        assert machine == 0x8664, hex(machine)
        opt = pe + 24
        assert struct.unpack_from('<H', d, opt)[0] == 0x20b
        self.entry = struct.unpack_from('<I', d, opt + 16)[0]
        self.base = struct.unpack_from('<Q', d, opt + 24)[0]
        self.size = struct.unpack_from('<I', d, opt + 56)[0]
        self.dirs = [struct.unpack_from('<II', d, opt + 112 + 8 * i) for i in range(16)]
        self.sections = []
        for i in range(nsec):
            o = opt + optsize + i * 40
            vs, va, rs, rp = struct.unpack_from('<IIII', d, o + 8)
            self.sections.append((va, vs, rp, rs))

    def offset(self, rva):
        for va, vs, rp, rs in self.sections:
            if va <= rva < va + max(vs, rs):
                return rp + rva - va
        raise ValueError('rva %#x not in a section' % rva)

    def cstr(self, rva):
        o = self.offset(rva)
        return self.data[o:self.data.index(b'\0', o)].decode('latin-1')

    def exports(self):
        rva, size = self.dirs[0]
        out = {}
        if not rva:
            return out
        o = self.offset(rva)
        n_funcs, n_names, funcs, names, ords = struct.unpack_from('<IIIII', self.data, o + 20)
        for i in range(n_names):
            nm = self.cstr(struct.unpack_from('<I', self.data, self.offset(names) + 4 * i)[0])
            ordinal = struct.unpack_from('<H', self.data, self.offset(ords) + 2 * i)[0]
            out[nm] = self.base + struct.unpack_from('<I', self.data, self.offset(funcs) + 4 * ordinal)[0]
        return out

    def imports(self):
        rva, size = self.dirs[1]
        res = []
        if not rva:
            return res
        p = self.offset(rva)
        while True:
            ot, ts, fc, nm, ft = struct.unpack_from('<IIIII', self.data, p)
            if nm == 0:
                break
            dll = self.cstr(nm)
            lookup = ot or ft
            i = 0
            while True:
                v = struct.unpack_from('<Q', self.data, self.offset(lookup) + 8 * i)[0]
                if v == 0:
                    break
                assert not v >> 63, 'import by ordinal'
                res.append((dll, self.cstr(v + 2), ft + 8 * i))
                i += 1
            p += 20
        return res


class Emu:
    def __init__(self, exe, dlls, args):
        self.uc = uc = Uc(UC_ARCH_X86, UC_MODE_64)
        self.out = bytearray()
        self.heap = HEAP_BASE
        self.args = args
        self.dlls = [Image(d) for d in dlls]
        self.img = Image(exe)
        uc.mem_map(STACK_TOP - STACK_SIZE, STACK_SIZE)
        uc.mem_map(HEAP_BASE, HEAP_SIZE)
        uc.mem_map(DATA_BASE, PAGE * 16)
        uc.mem_map(HOOK_BASE, PAGE)
        uc.mem_map(EXIT_ADDR, PAGE)
        uc.mem_write(EXIT_ADDR, b'\xcc')
        self.data_top = DATA_BASE
        self.hooks = {}
        for im in [self.img] + self.dlls:
            self.map(im)
        self.stubs = {}
        for dll, name, iat in self.img.imports():
            addr = HOOK_BASE + 8 * len(self.stubs)
            self.stubs[addr] = name
            uc.mem_write(self.img.base + iat, struct.pack('<Q', addr))
            uc.mem_write(addr, b'\xc3')
        uc.hook_add(UC_HOOK_CODE, self.on_code, begin=HOOK_BASE, end=HOOK_BASE + PAGE)
        uc.hook_add(UC_HOOK_CODE, self.on_exit, begin=EXIT_ADDR, end=EXIT_ADDR)
        # sse needs OSFXSR on some builds
        try:
            uc.reg_write(UC_X86_REG_CR4, uc.reg_read(UC_X86_REG_CR4) | 0x600)
        except Exception:
            pass

    def map(self, im):
        uc = self.uc
        uc.mem_map(im.base, up(im.size))
        for va, vs, rp, rs in im.sections:
            if rs:
                uc.mem_write(im.base + va, im.data[rp:rp + min(rs, max(vs, rs))])

    # helpers
    def rd(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def cstr(self, addr):
        out = bytearray()
        while True:
            c = self.rd(addr + len(out), 1)
            if c == b'\0':
                return bytes(out)
            out += c

    def put(self, data):
        a = self.data_top
        self.uc.mem_write(a, data)
        self.data_top = (a + len(data) + 15) & ~15
        return a

    def reg(self, name):
        return self.uc.reg_read(name)

    def arg(self, i):
        if i < 4:
            return self.reg([UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8, UC_X86_REG_R9][i])
        sp = self.reg(UC_X86_REG_RSP)
        return struct.unpack('<Q', self.rd(sp + 8 + 32 + 8 * (i - 4), 8))[0]

    def fmt(self, f, first):
        f = f.decode('latin-1')
        out = []
        n = [first]

        def nxt():
            v = self.arg(n[0])
            n[0] += 1
            return v
        i = 0
        while i < len(f):
            if f[i] != '%':
                out.append(f[i])
                i += 1
                continue
            m = re.match(r'%([-+ #0]*)(\*|\d+)?(?:\.(\*|\d+))?(hh|h|ll|l|z|j|t)?([diouxXeEfFgGcsp%])', f[i:])
            assert m, 'bad format ' + f
            flags, width, prec, length, conv = m.groups()
            i += m.end()
            if conv == '%':
                out.append('%')
                continue
            if width == '*':
                width = str(struct.unpack('<i', struct.pack('<I', nxt() & 0xffffffff))[0])
            if prec == '*':
                prec = str(struct.unpack('<i', struct.pack('<I', nxt() & 0xffffffff))[0])
            spec = '%' + (flags or '') + (width or '') + ('.' + prec if prec is not None else '')
            if conv in 'diouxX':
                v = nxt()
                if length in ('l', 'll', 'z', 'j', 't'):
                    v = v & (2 ** 64 - 1)
                    if conv in 'di' and v >= 2 ** 63:
                        v -= 2 ** 64
                else:
                    v = v & 0xffffffff
                    if conv in 'di' and v >= 2 ** 31:
                        v -= 2 ** 32
                out.append((spec + ('d' if conv in 'di' else conv)) % v)
            elif conv in 'eEfFgG':
                v = struct.unpack('<d', struct.pack('<Q', nxt()))[0]
                out.append((spec + conv) % v)
            elif conv == 'c':
                out.append((spec + 'c') % chr(nxt() & 255))
            elif conv == 's':
                out.append((spec + 's') % self.cstr(nxt()).decode('latin-1'))
            elif conv == 'p':
                out.append('%#x' % nxt())
        return ''.join(out).encode('latin-1')

    def ret(self, value=0, double=None):
        uc = self.uc
        uc.reg_write(UC_X86_REG_RAX, value & (2 ** 64 - 1))
        if double is not None:
            uc.reg_write(UC_X86_REG_XMM0, int.from_bytes(struct.pack('<d', double) + b'\0' * 8, 'little'))
        sp = self.reg(UC_X86_REG_RSP)
        ra = struct.unpack('<Q', self.rd(sp, 8))[0]
        uc.reg_write(UC_X86_REG_RSP, sp + 8)
        uc.reg_write(UC_X86_REG_RIP, ra)

    # hooks
    def on_exit(self, uc, addr, size, ud):
        raise Done(self.reg(UC_X86_REG_RAX) & 0xffffffff)

    MATH1 = {'sqrt': math.sqrt, 'sin': math.sin, 'cos': math.cos, 'tan': math.tan, 'atan': math.atan, 'asin': math.asin,
             'acos': math.acos, 'exp': math.exp, 'log': math.log, 'log10': math.log10, 'floor': math.floor,
             'ceil': math.ceil, 'fabs': math.fabs, 'sinh': math.sinh, 'cosh': math.cosh, 'tanh': math.tanh,
             'trunc': math.trunc, 'log2': math.log2, 'cbrt': lambda v: math.copysign(abs(v) ** (1 / 3), v)}
    MATH2 = {'pow': math.pow, 'atan2': math.atan2, 'fmod': math.fmod, 'hypot': math.hypot}

    def xmm(self, i):
        return struct.unpack('<d', (self.reg(UC_X86_REG_XMM0 + i) & (2 ** 64 - 1)).to_bytes(8, 'little'))[0]

    def on_code(self, uc, addr, size, ud):
        name = self.stubs.get(addr)
        if name is None:
            return
        if name in self.MATH1 or name in self.MATH2:
            try:
                v = self.MATH1[name](self.xmm(0)) if name in self.MATH1 else self.MATH2[name](self.xmm(0), self.xmm(1))
            except (ValueError, OverflowError, ZeroDivisionError):
                v = float('nan')
            return self.ret(0, double=float(v))
        h = getattr(self, 'api_' + name, None)
        if h is None:
            raise RuntimeError('unimplemented import ' + name)
        h()

    def api_LoadLibraryA(self):
        path = self.cstr(self.arg(0)).decode('latin-1').lower()
        for k, d in enumerate(self.dlls):
            stem = d.path.lower().replace('\\', '/').rsplit('/', 1)[-1].rsplit('.', 1)[0]
            if stem in path:
                return self.ret(0x10000 + k)
        return self.ret(0)

    def api_GetProcAddress(self):
        h = self.arg(0) - 0x10000
        name = self.cstr(self.arg(1)).decode('latin-1')
        if 0 <= h < len(self.dlls):
            return self.ret(self.dlls[h].exports().get(name, 0))
        return self.ret(0)

    def api___getmainargs(self):
        argv = [b'prog'] + [a.encode() for a in self.args]
        ptrs = [self.put(a + b'\0') for a in argv]
        arr = self.put(b''.join(struct.pack('<Q', p) for p in ptrs) + struct.pack('<Q', 0))
        env = self.put(struct.pack('<Q', 0))
        self.uc.mem_write(self.arg(0), struct.pack('<i', len(argv)))
        self.uc.mem_write(self.arg(1), struct.pack('<Q', arr))
        self.uc.mem_write(self.arg(2), struct.pack('<Q', env))
        self.ret(0)

    def api_calloc(self):
        n = self.arg(0) * self.arg(1)
        a = (self.heap + 15) & ~15
        self.heap = a + max(n, 1)
        assert self.heap < HEAP_BASE + HEAP_SIZE, 'emulated heap exhausted'
        self.ret(a)

    def api_malloc(self):
        a = (self.heap + 15) & ~15
        self.heap = a + max(self.arg(0), 1)
        assert self.heap < HEAP_BASE + HEAP_SIZE, 'emulated heap exhausted'
        self.ret(a)

    def api_realloc(self):
        old, n = self.arg(0), self.arg(1)
        a = (self.heap + 15) & ~15
        self.heap = a + max(n, 1)
        assert self.heap < HEAP_BASE + HEAP_SIZE, 'emulated heap exhausted'
        if old:
            self.uc.mem_write(a, self.rd(old, n))
        self.ret(a)

    def api_free(self):
        self.ret(0)

    def api_memcpy(self):
        d, s, n = self.arg(0), self.arg(1), self.arg(2)
        self.uc.mem_write(d, self.rd(s, n))
        self.ret(d)

    def api_memmove(self):
        self.api_memcpy()

    def api_memset(self):
        d, c, n = self.arg(0), self.arg(1) & 255, self.arg(2)
        self.uc.mem_write(d, bytes([c]) * n)
        self.ret(d)

    def api_memcmp(self):
        a, b = self.rd(self.arg(0), self.arg(2)), self.rd(self.arg(1), self.arg(2))
        self.ret((a > b) - (a < b))

    def api_strchr(self):
        s, c = self.cstr(self.arg(0)), self.arg(1) & 255
        k = (s + b'\0').find(bytes([c]))
        self.ret(0 if k < 0 else self.arg(0) + k)

    def api_strncmp(self):
        n = self.arg(2)
        a, b = self.cstr(self.arg(0))[:n], self.cstr(self.arg(1))[:n]
        self.ret((a > b) - (a < b))

    def api__errno(self):
        if not hasattr(self, 'errno_cell'):
            self.errno_cell = self.put(b'\0' * 8)
        self.ret(self.errno_cell)

    def api_strlen(self):
        self.ret(len(self.cstr(self.arg(0))))

    def api_strcmp(self):
        a, b = self.cstr(self.arg(0)), self.cstr(self.arg(1))
        self.ret((a > b) - (a < b))

    def api_strcspn(self):
        a, rej = self.cstr(self.arg(0)), self.cstr(self.arg(1))
        n = 0
        while n < len(a) and a[n:n + 1] not in [bytes([c]) for c in rej]:
            n += 1
        self.ret(n)

    def api_GetCurrentProcessId(self):
        self.ret(4242)

    def api_strspn(self):
        a, allowed = self.cstr(self.arg(0)), self.cstr(self.arg(1))
        self.ret(len(a) - len(a.lstrip(allowed)))

    def api_strstr(self):
        a, b = self.cstr(self.arg(0)), self.cstr(self.arg(1))
        k = a.find(b)
        self.ret(0 if k < 0 else self.arg(0) + k)

    def api_strtod(self):
        s = self.cstr(self.arg(0)).decode('latin-1')
        m = re.match(r'\s*[-+]?(\d+\.?\d*([eE][-+]?\d+)?|\.\d+([eE][-+]?\d+)?|inf(inity)?|nan)', s, re.I)
        v, used = (0.0, 0)
        if m:
            v, used = float(m.group(0)), m.end()
        if self.arg(1):
            self.uc.mem_write(self.arg(1), struct.pack('<Q', self.arg(0) + used))
        self.ret(0, double=v)

    def api__strtoi64(self):
        s = self.cstr(self.arg(0)).decode('latin-1')
        base = self.arg(2) or 10
        m = re.match(r'\s*[-+]?[0-9a-zA-Z]+', s)
        v, used = 0, 0
        if m:
            t = m.group(0)
            for k in range(len(t), 0, -1):
                try:
                    v = int(t[:k], base)
                    used = k
                    break
                except ValueError:
                    pass
        if self.arg(1):
            self.uc.mem_write(self.arg(1), struct.pack('<Q', self.arg(0) + used))
        self.ret(v)

    def api_printf(self):
        s = self.fmt(self.cstr(self.arg(0)), 1)
        self.out += s
        self.ret(len(s))

    def api__snprintf(self):
        s = self.fmt(self.cstr(self.arg(2)), 3)
        n = self.arg(1)
        if n:
            self.uc.mem_write(self.arg(0), s[:n - 1] + b'\0')
        self.ret(len(s))

    def api_putchar(self):
        self.out.append(self.arg(0) & 255)
        self.ret(self.arg(0) & 255)

    def api_fflush(self):
        self.ret(0)

    def api_exit(self):
        raise Done(self.arg(0) & 0xffffffff)

    def api_abort(self):
        raise Done(134)

    def run(self, limit):
        uc = self.uc
        sp = STACK_TOP - 0x1000
        uc.mem_write(sp, struct.pack('<Q', EXIT_ADDR))          # return address: rsp is 8 mod 16 at entry
        uc.reg_write(UC_X86_REG_RSP, sp)
        try:
            uc.emu_start(self.img.base + self.img.entry, EXIT_ADDR, count=limit)
        except Done as d:
            return d.code
        except UcError as e:
            rip = uc.reg_read(UC_X86_REG_RIP)
            raise RuntimeError('emulation stopped: %s at rip=%#x' % (e, rip))
        raise RuntimeError('instruction limit reached')


def main():
    argv = sys.argv[1:]
    dlls, args = [], []
    exe = None
    i = 0
    while i < len(argv):
        if argv[i] == '--dll':
            dlls.append(argv[i + 1])
            i += 2
        elif argv[i] == '--':
            args = argv[i + 1:]
            break
        else:
            exe = argv[i]
            i += 1
    emu = Emu(exe, dlls, args)
    code = emu.run(int(__import__('os').environ.get('WINX64_LIMIT', '400000000')))
    sys.stdout.buffer.write(bytes(emu.out))
    sys.stdout.flush()
    sys.exit(code)


if __name__ == '__main__':
    main()
