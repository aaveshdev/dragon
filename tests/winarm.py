#!/usr/bin/env python3
"""Run windows-arm64 PE images in the Unicorn AArch64 emulator.

This is a test harness, not Windows: it loads the PE sections, fills the import
address table with stub addresses and implements the few msvcrt functions the
programs import, following the Windows ARM64 calling convention (arguments in
x0..x7, variadic floating point values passed in integer registers, x18 is
reserved and must never change). It validates the generated machine code and
the PE layout. It does not prove the image loads on a real Windows ARM64
machine.

Usage: winarm.py image.exe [args...]   (prints program output, exits with its status)
Needs: pip install unicorn
"""
import struct, sys
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn.arm64_const import *

PAGE = 0x1000
HOOK_BASE = 0x70000000
STACK_TOP = 0x7f000000
STACK_SIZE = 8 * 1024 * 1024
HEAP_BASE = 0x20000000
HEAP_SIZE = 512 * 1024 * 1024
DATA_BASE = 0x10000000          # argv strings and the like
EXIT_ADDR = 0x6ff00000
THREAD_EXIT = 0x6ff10000
THREAD_STACK = 0x60000000
THREAD_STACK_SIZE = 256 * 1024
MAX_THREADS = 400
TEB = 0x6e000000


class Done(Exception):
    pass


def up(n, a=PAGE):
    return (n + a - 1) // a * a


class Emu:
    def __init__(self, path, args):
        self.image = path
        self.data = open(path, 'rb').read()
        self.args = args
        self.out = bytearray()
        self.code = None
        self.heap = HEAP_BASE
        self.sizes = {}
        self.files = {}
        self.next_file = 100
        self.calls = 0
        self.load()

    # -------------------------------------------------------------- loader
    def load(self):
        d = self.data
        assert d[:2] == b'MZ'
        pe = struct.unpack_from('<I', d, 60)[0]
        assert d[pe:pe + 4] == b'PE\0\0'
        machine, nsec, _, _, _, optsize, _ = struct.unpack_from('<HHIIIHH', d, pe + 4)
        assert machine == 0xaa64, hex(machine)
        opt = pe + 24
        assert struct.unpack_from('<H', d, opt)[0] == 0x20b
        self.entry_rva = struct.unpack_from('<I', d, opt + 16)[0]
        self.base = struct.unpack_from('<Q', d, opt + 24)[0]
        self.size = struct.unpack_from('<I', d, opt + 56)[0]
        self.hdrsize = struct.unpack_from('<I', d, opt + 60)[0]
        dirs = opt + 112
        self.import_rva, self.import_size = struct.unpack_from('<II', d, dirs + 8)
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.reg_write(UC_ARM64_REG_CPACR_EL1, 0x300000)
        uc.mem_map(self.base, up(self.size))
        uc.mem_write(self.base, d[:self.hdrsize])
        sec = opt + optsize
        for i in range(nsec):
            name, vsize, va, rawsize, rawptr = struct.unpack_from('<8sIIII', d, sec + 40 * i)
            uc.mem_write(self.base + va, d[rawptr:rawptr + min(rawsize, vsize)])
        uc.mem_map(STACK_TOP - STACK_SIZE, STACK_SIZE)
        uc.mem_map(HEAP_BASE, HEAP_SIZE)
        uc.mem_map(DATA_BASE, 0x100000)
        uc.mem_map(HOOK_BASE, 0x10000)
        uc.mem_map(EXIT_ADDR, PAGE)
        uc.mem_map(THREAD_EXIT, PAGE)
        uc.mem_map(THREAD_STACK, MAX_THREADS * THREAD_STACK_SIZE)
        uc.mem_write(THREAD_EXIT, struct.pack('<I', 0xd65f03c0))
        uc.hook_add(UC_HOOK_CODE, self.on_thread_exit, begin=THREAD_EXIT, end=THREAD_EXIT + 4)
        # cooperative threads: a switch happens only inside a blocking import
        self.threads = [{'ctx': None, 'state': 'run', 'ret': 0, 'on': None}]
        self.cur = 0
        self.locks = {}
        uc.mem_map(TEB, PAGE)
        # every stub is a single "ret"; the Python handler runs before it executes
        names = self.read_imports()
        self.stubs = {}
        for i, (slot, name) in enumerate(names):
            addr = HOOK_BASE + 16 * i
            uc.mem_write(addr, struct.pack('<I', 0xd65f03c0))
            uc.mem_write(self.base + slot, struct.pack('<Q', addr))
            self.stubs[addr] = name
        uc.mem_write(EXIT_ADDR, struct.pack('<I', 0xd65f03c0))
        uc.hook_add(UC_HOOK_CODE, self.on_code, begin=HOOK_BASE, end=HOOK_BASE + 0x10000)
        uc.hook_add(UC_HOOK_CODE, self.on_exit, begin=EXIT_ADDR, end=EXIT_ADDR + 4)
        self.names = names

    def cstr_at(self, rva):
        e = self.data.find(b'\0', self.va2off(rva))
        return self.data[self.va2off(rva):e].decode()

    def va2off(self, rva):
        d = self.data
        pe = struct.unpack_from('<I', d, 60)[0]
        nsec = struct.unpack_from('<H', d, pe + 6)[0]
        optsize = struct.unpack_from('<H', d, pe + 20)[0]
        sec = pe + 24 + optsize
        for i in range(nsec):
            name, vsize, va, rawsize, rawptr = struct.unpack_from('<8sIIII', d, sec + 40 * i)
            if va <= rva < va + max(vsize, rawsize):
                return rawptr + rva - va
        raise ValueError('rva %x' % rva)

    def read_imports(self):
        out = []
        at = self.import_rva
        while True:
            oft, _, _, namerva, first = struct.unpack_from('<IIIII', self.data, self.va2off(at))
            if namerva == 0:
                break
            t = oft
            slot = first
            while True:
                ent = struct.unpack_from('<Q', self.data, self.va2off(t))[0]
                if ent == 0:
                    break
                out.append((slot, self.cstr_at(ent + 2)))
                t += 8
                slot += 8
            at += 20
        return out

    # ------------------------------------------------------------ helpers
    def x(self, n):
        return self.uc.reg_read(UC_ARM64_REG_X0 + n)

    def setx(self, n, v):
        self.uc.reg_write(UC_ARM64_REG_X0 + n, v & 0xffffffffffffffff)

    def sp(self):
        return self.uc.reg_read(UC_ARM64_REG_SP)

    def stack_arg(self, k):
        return struct.unpack('<Q', self.uc.mem_read(self.sp() + 8 * k, 8))[0]

    def rd(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def cstr(self, a):
        out = bytearray()
        while True:
            c = self.rd(a + len(out), 1)
            if c == b'\0':
                return bytes(out)
            out += c

    def wr(self, a, b):
        self.uc.mem_write(a, bytes(b))

    def d0(self):
        v = self.uc.reg_read(UC_ARM64_REG_D0)
        return struct.unpack('<d', struct.pack('<Q', v & 0xffffffffffffffff))[0]

    def setd0(self, f):
        self.uc.reg_write(UC_ARM64_REG_D0, struct.unpack('<Q', struct.pack('<d', f))[0])

    def alloc(self, n):
        n = max(16, up(n, 16))
        p = self.heap
        self.heap += n + 16
        if self.heap > HEAP_BASE + HEAP_SIZE:
            raise Done(('out of memory', 1))
        self.sizes[p] = n
        return p

    # varargs follow the Windows ARM64 rule: every argument is an integer register
    # slot (x0..x7) and then the stack. Doubles arrive as their bit pattern.
    def vararg_reader(self, first):
        idx = [first]

        def nxt():
            i = idx[0]
            idx[0] += 1
            return self.x(i) if i < 8 else self.stack_arg(i - 8)
        return nxt

    def fmt(self, f, nxt):
        out = bytearray()
        i = 0
        while i < len(f):
            c = f[i:i + 1]
            if c != b'%':
                out += c
                i += 1
                continue
            j = i + 1
            while j < len(f) and f[j:j + 1] in b'-+ #0123456789.*lhzjtqL':
                j += 1
            spec = f[i + 1:j].decode()
            conv = f[j:j + 1].decode()
            i = j + 1
            if '*' in spec:
                spec = spec.replace('*', str(nxt() & 0xffffffff))
            longs = spec.count('l') + spec.count('z') + spec.count('j') + spec.count('q')
            core = spec.replace('l', '').replace('z', '').replace('j', '').replace('t', '').replace('q', '').replace('h', '')
            if conv == '%':
                out += b'%'
            elif conv in 'di':
                v = nxt()
                v &= 0xffffffffffffffff if longs else 0xffffffff
                bits = 64 if longs else 32
                if v >> (bits - 1):
                    v -= 1 << bits
                out += (('%' + core + 'd') % v).encode()
            elif conv in 'uxXo':
                v = nxt() & (0xffffffffffffffff if longs else 0xffffffff)
                out += (('%' + core + conv) % v).encode()
            elif conv == 's':
                out += (('%' + core + 's') % self.cstr(nxt()).decode('latin1')).encode('latin1')
            elif conv == 'c':
                out += bytes([nxt() & 255])
            elif conv in 'eEfFgGaA':
                bits = nxt()
                val = struct.unpack('<d', struct.pack('<Q', bits))[0]
                out += self.cfmt('%' + core + conv, val).encode()
            elif conv == 'p':
                out += ('0x%x' % nxt()).encode()
            else:
                raise Done(('unsupported format %' + spec + conv, 1))
        return bytes(out)

    @staticmethod
    def cfmt(spec, val):
        if val != val:
            return 'nan' if val == val else '-nan(ind)'
        if val in (float('inf'), float('-inf')):
            return 'inf' if val > 0 else '-inf'
        return spec % val

    # ---------------------------------------------------------------- run
    def on_exit(self, uc, addr, size, user):
        raise Done(('return', self.x(0) & 0xffffffff))

    # ------------------------------------------------------- threads
    # CreateThread starts a context that runs when the current one blocks (lock,
    # condition wait, Sleep, SwitchToThread) or finishes. Threads switch only at
    # those calls; SRW locks are tracked so a lock holder is never overtaken.
    def runnable(self):
        n = len(self.threads)
        return [(self.cur + k) % n for k in range(1, n + 1)
                if self.threads[(self.cur + k) % n]['state'] == 'run']

    def switch_away(self, state, on, ret):
        uc = self.uc
        me = self.threads[self.cur]
        me['state'] = state
        me['on'] = on
        me['ret'] = ret
        me['resume'] = uc.reg_read(UC_ARM64_REG_X30)
        me['ctx'] = uc.context_save()
        self.any_ctx = me['ctx']
        order = self.runnable()
        if not order:
            raise Done(('deadlock: every thread is waiting', 1))
        self.resume(order[0])

    def resume(self, k):
        uc = self.uc
        t = self.threads[k]
        self.cur = k
        if t.get('fresh'):
            t['fresh'] = False
            uc.context_restore(self.any_ctx)
            uc.reg_write(UC_ARM64_REG_SP, t['sp'])
            uc.reg_write(UC_ARM64_REG_X0, t['arg'])
            uc.reg_write(UC_ARM64_REG_X30, THREAD_EXIT)
            uc.reg_write(UC_ARM64_REG_PC, t['fn'])
            return
        uc.context_restore(t['ctx'])
        uc.reg_write(UC_ARM64_REG_X0, t['ret'])
        uc.reg_write(UC_ARM64_REG_PC, t['resume'])

    def c_CreateThread(self):
        free = [i for i, t in enumerate(self.threads) if t['state'] == 'done']
        k = free[0] if free else len(self.threads)
        if k >= MAX_THREADS:
            raise Done(('too many threads for the test harness', 1))
        base = THREAD_STACK + k * THREAD_STACK_SIZE
        if self.x(5):
            self.wr(self.x(5), struct.pack('<I', k))
        rec = {'ctx': None, 'state': 'run', 'ret': 0, 'on': None, 'fresh': True,
               'sp': base + THREAD_STACK_SIZE - 64, 'arg': self.x(3), 'fn': self.x(2)}
        if k == len(self.threads):
            self.threads.append(rec)
        else:
            self.threads[k] = rec
        return 1000 + k

    def c_CloseHandle(self):
        return 1

    def release_lock(self, addr):
        self.locks[addr] = None
        for k, t in enumerate(self.threads):
            if t['state'] == 'lock' and t['on'] == addr:
                self.locks[addr] = k
                t['state'] = 'run'
                break

    def c_SleepConditionVariableSRW(self):
        cv, lock = self.x(0), self.x(1)
        self.release_lock(lock)
        me = self.threads[self.cur]
        me['relock'] = lock
        if not [k for k in self.runnable() if k != self.cur]:
            raise Done(('deadlock: condition wait with no other thread', 1))
        self.switch_away('wait', cv, 1)

    def c_WakeAllConditionVariable(self):
        for k, t in enumerate(self.threads):
            if t['state'] == 'wait' and t['on'] == self.x(0):
                lock = t['relock']
                if self.locks.get(lock) is None:
                    self.locks[lock] = k
                    t['state'] = 'run'
                else:
                    t['state'] = 'lock'
                    t['on'] = lock
        return 0

    def yield_now(self):
        order = [k for k in self.runnable() if k != self.cur]
        if order:
            self.switch_away('run', None, 0)

    def on_thread_exit(self, uc, addr, size, user):
        me = self.threads[self.cur]
        me['state'] = 'done'
        order = self.runnable()
        if not order:
            raise Done(('deadlock: every thread is waiting', 1))
        self.resume(order[0])

    def on_code(self, uc, addr, size, user):
        name = self.stubs.get(addr)
        if name is None:
            raise Done(('stray hook %x' % addr, 1))
        if uc.reg_read(UC_ARM64_REG_X18) != TEB:
            raise Done(('x18 changed before call to ' + name, 1))
        self.calls += 1
        h = getattr(self, 'c_' + name.lstrip('_'), None)
        if h is None:
            raise Done(('unimplemented import ' + name, 1))
        r = h()
        if r is not None:
            self.setx(0, r)

    def run(self):
        uc = self.uc
        uc.reg_write(UC_ARM64_REG_SP, STACK_TOP - 64)
        uc.reg_write(UC_ARM64_REG_X30, EXIT_ADDR)
        uc.reg_write(UC_ARM64_REG_X18, TEB)
        try:
            uc.emu_start(self.base + self.entry_rva, 0, count=int(__import__('os').environ.get('WINARM_LIMIT', '400000000')))
            raise Done(('instruction limit', 1))
        except Done as e:
            self.code = e.args[0]
        except Exception as e:
            self.code = ('emulation fault: %s at pc=%x' % (e, uc.reg_read(UC_ARM64_REG_PC)), 1)
        return self.code

    # ----------------------------------------------------------- msvcrt
    def c_getmainargs(self):
        argv = [b'prog.exe'] + [a.encode() for a in self.args]
        ptrs = []
        cur = DATA_BASE + 0x1000
        for a in argv:
            self.wr(cur, a + b'\0')
            ptrs.append(cur)
            cur += len(a) + 1
        table = DATA_BASE + 0x8000
        self.wr(table, struct.pack('<%dQ' % (len(ptrs) + 1), *ptrs, 0))
        self.wr(self.x(0), struct.pack('<i', len(argv)))
        self.wr(self.x(1), struct.pack('<Q', table))
        self.wr(self.x(2), struct.pack('<Q', DATA_BASE + 0x9000))
        self.wr(DATA_BASE + 0x9000, b'\0' * 8)
        return 0

    def c_malloc(self):
        return self.alloc(self.x(0))

    def c_calloc(self):
        return self.alloc(self.x(0) * self.x(1))      # fresh pages are zero

    def c_realloc(self):
        old, n = self.x(0), self.x(1)
        p = self.alloc(n)
        if old:
            self.wr(p, self.rd(old, min(self.sizes.get(old, n), n)))
        return p

    def c_strdup(self):
        b = self.cstr(self.x(0)) + b'\0'
        p = self.alloc(len(b))
        self.wr(p, b)
        return p


    # ------------------------------------------------------------ sqlite
    # winsqlite3.dll stand-in for the emulator: Python's sqlite3 runs the SQL, the
    # program's calls arrive with Windows ARM64 argument registers (x0..x7, d0).
    def sq(self):
        if not hasattr(self, 'sqh'):
            self.sqh = {}
            self.sqn = 0x5000
            self.sqerr = b''
            self.sqkeep = []
        return self.sqh

    def sq_new(self, obj):
        self.sq()
        self.sqn += 16
        self.sqh[self.sqn] = obj
        return self.sqn

    def sq_text(self, b):
        p = self.alloc(len(b) + 1)
        self.wr(p, b + b'\0')
        return p

    def c_sqlite3_open_v2(self):
        import sqlite3
        path = self.cstr(self.x(0)).decode()
        conn = sqlite3.connect(path, isolation_level=None)
        h = self.sq_new({'conn': conn, 'last': 0, 'changes': 0})
        self.wr(self.x(1), struct.pack('<Q', h))
        return 0

    def c_sqlite3_close_v2(self):
        self.sqh.pop(self.x(0), None)
        return 0

    def c_sqlite3_busy_timeout(self):
        return 0

    def c_sqlite3_errmsg(self):
        return self.sq_text(self.sqerr)

    def c_sqlite3_exec(self):
        db = self.sqh[self.x(0)]
        db['conn'].executescript(self.cstr(self.x(1)).decode())
        return 0

    def c_sqlite3_prepare_v2(self):
        import sqlite3, re
        db = self.sqh[self.x(0)]
        sql = self.cstr(self.x(1))
        text = sql.decode()
        cut = len(text)
        for i, ch in enumerate(text):
            if ch == ';' and sqlite3.complete_statement(text[:i + 1]):
                cut = i + 1
                break
        stmt, rest = text[:cut], text[cut:]
        if self.x(4):
            self.wr(self.x(4), struct.pack('<Q', self.x(1) + len(stmt.encode())))
        if not stmt.strip().strip(';').strip():
            self.wr(self.x(3), struct.pack('<Q', 0))
            return 0
        names = []
        for m in re.finditer(r"[:@$]\w+|\?", stmt):
            if m.group(0) == '?' or m.group(0) not in names:
                names.append(m.group(0))
        st = self.sq_new({'db': db, 'sql': stmt, 'names': names, 'bind': {}, 'rows': None, 'row': None})
        self.wr(self.x(3), struct.pack('<Q', st))
        return 0

    def c_sqlite3_bind_parameter_count(self):
        return len(self.sqh[self.x(0)]['names'])

    def c_sqlite3_bind_parameter_name(self):
        n = self.sqh[self.x(0)]['names'][self.x(1) - 1]
        return 0 if n == '?' else self.sq_text(n.encode())

    def bindv(self, v):
        self.sqh[self.x(0)]['bind'][self.x(1)] = v
        return 0

    def c_sqlite3_bind_int64(self):
        v = self.x(2)
        return self.bindv(v - (1 << 64) if v >> 63 else v)

    def c_sqlite3_bind_double(self):
        return self.bindv(self.d0())

    def c_sqlite3_bind_text(self):
        return self.bindv(self.cstr(self.x(2)).decode())

    def c_sqlite3_bind_null(self):
        return self.bindv(None)

    def c_sqlite3_step(self):
        import sqlite3
        st = self.sqh[self.x(0)]
        db = st['db']
        if st['rows'] is None:
            args = []
            names = st['names']
            for i in range(1, len(names) + 1):
                args.append(st['bind'].get(i))
            try:
                if names and names[0] != '?':
                    cur = db['conn'].execute(st['sql'], {n[1:]: st['bind'].get(i + 1) for i, n in enumerate(names)})
                else:
                    cur = db['conn'].execute(st['sql'], args)
            except sqlite3.Error as e:
                self.sqerr = str(e).encode()
                return 1
            st['cur'] = cur
            st['rows'] = iter(cur.fetchall())
            db['changes'] = max(cur.rowcount, 0)
            if cur.lastrowid:
                db['last'] = cur.lastrowid
        try:
            st['row'] = next(st['rows'])
            return 100
        except StopIteration:
            return 101

    def c_sqlite3_column_count(self):
        d = self.sqh[self.x(0)]['cur'].description
        return len(d) if d else 0

    def c_sqlite3_column_name(self):
        return self.sq_text(self.sqh[self.x(0)]['cur'].description[self.x(1)][0].encode())

    def c_sqlite3_column_type(self):
        v = self.sqh[self.x(0)]['row'][self.x(1)]
        return {int: 1, float: 2, str: 3, bytes: 4, type(None): 5}[type(v)]

    def c_sqlite3_column_int64(self):
        return int(self.sqh[self.x(0)]['row'][self.x(1)]) & 0xffffffffffffffff

    def c_sqlite3_column_double(self):
        self.setd0(float(self.sqh[self.x(0)]['row'][self.x(1)]))

    def c_sqlite3_column_text(self):
        v = self.sqh[self.x(0)]['row'][self.x(1)]
        return self.sq_text(str(v).encode())

    def c_sqlite3_finalize(self):
        self.sqh.pop(self.x(0), None)
        return 0

    def c_sqlite3_changes(self):
        return self.sqh[self.x(0)]['changes']

    def c_sqlite3_last_insert_rowid(self):
        return self.sqh[self.x(0)]['last']

    def c_sqlite3_libversion(self):
        import sqlite3
        return self.sq_text(sqlite3.sqlite_version.encode())

    def c_free(self):
        return 0

    def c_memcpy(self):
        d, s, n = self.x(0), self.x(1), self.x(2)
        self.wr(d, self.rd(s, n))
        return d
    c_memmove = c_memcpy

    def c_memset(self):
        d, v, n = self.x(0), self.x(1) & 255, self.x(2)
        self.wr(d, bytes([v]) * n)
        return d

    def c_memcmp(self):
        a, b = self.rd(self.x(0), self.x(2)), self.rd(self.x(1), self.x(2))
        return (a > b) - (a < b)

    def c_strlen(self):
        return len(self.cstr(self.x(0)))

    def c_strcmp(self):
        a, b = self.cstr(self.x(0)), self.cstr(self.x(1))
        return ((a > b) - (a < b)) & 0xffffffffffffffff

    def c_strncmp(self):
        n = self.x(2)
        a, b = self.cstr(self.x(0))[:n], self.cstr(self.x(1))[:n]
        return ((a > b) - (a < b)) & 0xffffffffffffffff

    def c_strchr(self):
        s = self.cstr(self.x(0))
        k = self.x(1) & 255
        i = (s + b'\0').find(bytes([k]))
        return 0 if i < 0 else self.x(0) + i

    def c_strstr(self):
        i = self.cstr(self.x(0)).find(self.cstr(self.x(1)))
        return 0 if i < 0 else self.x(0) + i

    def c_strcspn(self):
        s, rej = self.cstr(self.x(0)), self.cstr(self.x(1))
        for i, ch in enumerate(s):
            if ch in rej:
                return i
        return len(s)

    def c_strtod(self):
        s = self.cstr(self.x(0))
        import re
        m = re.match(rb'\s*[-+]?(\d+\.?\d*([eE][-+]?\d+)?|\.\d+([eE][-+]?\d+)?|inf(inity)?|nan)', s, re.I)
        if not m:
            if self.x(1):
                self.wr(self.x(1), struct.pack('<Q', self.x(0)))
            self.setd0(0.0)
            return 0
        if self.x(1):
            self.wr(self.x(1), struct.pack('<Q', self.x(0) + m.end()))
        self.setd0(float(m.group(0)))
        return 0

    def c_strtoi64(self):
        s = self.cstr(self.x(0))
        base = self.x(2) & 0xffffffff
        import re
        m = re.match(rb'\s*[-+]?[0-9a-zA-Z]+', s)
        txt = m.group(0).strip() if m else b''
        try:
            v = int(txt, base or 10)
        except ValueError:
            v = 0
        if self.x(1):
            self.wr(self.x(1), struct.pack('<Q', self.x(0) + (m.end() if m else 0)))
        return v & 0xffffffffffffffff

    def c_write(self):
        fd, buf, n = self.x(0) & 0xffffffff, self.x(1), self.x(2) & 0xffffffff
        if fd in (1, 2):
            self.out += self.rd(buf, n)
        return n

    def c_putchar(self):
        self.out.append(self.x(0) & 255)
        return self.x(0) & 255

    def c_printf(self):
        text = self.fmt(self.cstr(self.x(0)), self.vararg_reader(1))
        self.out += text
        return len(text)

    def c_snprintf(self):
        buf, size = self.x(0), self.x(1)
        text = self.fmt(self.cstr(self.x(2)), self.vararg_reader(3))
        if size:
            self.wr(buf, text[:size - 1] + b'\0')
        return len(text)

    def c_errno(self):
        return DATA_BASE + 0xa000


    # ---- files and process environment (mapped onto the host file system)
    def c_getenv(self):
        import os
        v = os.environ.get(self.cstr(self.x(0)).decode())
        if v is None:
            return 0
        p = self.alloc(len(v) + 1)
        self.wr(p, v.encode() + b'\0')
        return p

    def c_GetModuleFileNameA(self):
        import os
        path = os.path.abspath(self.image).encode()
        self.wr(self.x(1), path + b'\0')
        return len(path)

    def c_GetFileAttributesA(self):
        import os
        p = self.cstr(self.x(0)).decode()
        if os.path.isdir(p):
            return 0x10
        if os.path.exists(p):
            return 0x80
        return 0xffffffff

    def c_access(self):
        import os
        return 0 if os.path.exists(self.cstr(self.x(0)).decode()) else 0xffffffffffffffff

    def c_getcwd(self):
        import os
        b = os.getcwd().encode() + b'\0'
        self.wr(self.x(0), b)
        return self.x(0)

    def c_mkdir(self):
        import os
        try:
            os.mkdir(self.cstr(self.x(0)).decode())
            return 0
        except OSError:
            return 0xffffffffffffffff

    def c_rmdir(self):
        import os
        try:
            os.rmdir(self.cstr(self.x(0)).decode())
            return 0
        except OSError:
            return 0xffffffffffffffff

    def c_unlink(self):
        import os
        try:
            os.unlink(self.cstr(self.x(0)).decode())
            return 0
        except OSError:
            return 0xffffffffffffffff

    def c_fullpath(self):
        import os
        full = os.path.realpath(self.cstr(self.x(1)).decode()).encode()
        buf = self.x(0) or self.alloc(len(full) + 1)
        self.wr(buf, full + b'\0')
        return buf

    def c_getpid(self):
        return 4242

    def c_MoveFileExA(self):
        import os
        try:
            os.replace(self.cstr(self.x(0)).decode(), self.cstr(self.x(1)).decode())
            return 1
        except OSError:
            return 0

    def c_Sleep(self):
        self.yield_now()

    def c_AcquireSRWLockExclusive(self):
        a = self.x(0)
        owner = self.locks.get(a)
        if owner is None:
            self.locks[a] = self.cur
            return 0
        if owner == self.cur:
            raise Done(('deadlock: lock taken twice by one thread', 1))
        self.switch_away('lock', a, 0)

    def c_ReleaseSRWLockExclusive(self):
        self.release_lock(self.x(0))
        return 0

    def c_InitializeSRWLock(self):
        self.locks[self.x(0)] = None
        return 0

    def c_InitializeConditionVariable(self):
        return 0

    def c_GetActiveProcessorCount(self):
        return 2

    def c_SwitchToThread(self):
        self.yield_now()

    def c_fopen(self):
        path, mode = self.cstr(self.x(0)).decode(), self.cstr(self.x(1)).decode()
        try:
            f = open(path, mode.replace('t', '') if 'b' in mode else mode + 'b')
        except OSError:
            return 0
        self.next_file += 1
        self.files[self.next_file] = f
        return self.next_file

    def c_fclose(self):
        f = self.files.pop(self.x(0), None)
        if f:
            f.close()
        return 0

    def c_fread(self):
        f = self.files[self.x(3)]
        size, count = self.x(1), self.x(2)
        data = f.read(size * count)
        self.wr(self.x(0), data)
        return len(data) // size if size else 0

    def c_fwrite(self):
        f = self.files.get(self.x(3))
        size, count = self.x(1), self.x(2)
        data = self.rd(self.x(0), size * count)
        if f:
            f.write(data)
        else:
            self.out += data
        return count

    def c_fseek(self):
        off = self.x(1)
        if off >> 63:
            off -= 1 << 64
        self.files[self.x(0)].seek(off, self.x(2) & 3)
        return 0

    def c_ftell(self):
        return self.files[self.x(0)].tell()

    def c_rewind(self):
        self.files[self.x(0)].seek(0)
        return 0

    def c_getchar(self):
        c = sys.stdin.buffer.read(1)
        return c[0] if c else 0xffffffffffffffff

    def c_fmod(self):
        import math
        self.setd0(math.fmod(self.d0(), self.d1()))

    def d1(self):
        v = self.uc.reg_read(UC_ARM64_REG_D1)
        return struct.unpack('<d', struct.pack('<Q', v & 0xffffffffffffffff))[0]


    def c_FindFirstFileA(self):
        import os
        pat = self.cstr(self.x(0)).decode()
        d = pat[:-2] if pat.endswith('/*') or pat.endswith('\\*') else pat
        try:
            names = ['.', '..'] + sorted(os.listdir(d))
        except OSError:
            return 0xffffffffffffffff
        self.next_file += 1
        self.finds = getattr(self, 'finds', {})
        self.finds[self.next_file] = [names, 0]
        self.put_find(self.next_file, self.x(1))
        return self.next_file

    def put_find(self, h, buf):
        names, i = self.finds[h]
        self.wr(buf, b'\0' * 336)
        self.wr(buf + 44, names[i].encode() + b'\0')

    def c_FindNextFileA(self):
        h = self.x(0)
        names, i = self.finds[h]
        if i + 1 >= len(names):
            return 0
        self.finds[h][1] = i + 1
        self.put_find(h, self.x(1))
        return 1

    def c_FindClose(self):
        self.finds.pop(self.x(0), None)
        return 1

    def c_fflush(self):
        return 0

    def c_exit(self):
        raise Done(('exit', self.x(0) & 0xffffffff))

    def c_abort(self):
        raise Done(('abort', 3))

    def math1(fn):
        def h(self):
            import math
            self.setd0(getattr(math, fn)(self.d0()))
        return h
    def c_round(self):
        import math
        v = self.d0()
        self.setd0(math.copysign(math.floor(abs(v) + 0.5), v) if math.isfinite(v) else v)

    def c_trunc(self):
        import math
        v = self.d0()
        self.setd0(float(math.trunc(v)) if math.isfinite(v) else v)
    c_sqrt = math1('sqrt')
    c_floor = math1('floor')
    c_ceil = math1('ceil')
    c_sin = math1('sin')
    c_cos = math1('cos')
    c_exp = math1('exp')
    c_log = math1('log')
    del math1


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    e = Emu(sys.argv[1], sys.argv[2:])
    code = e.run()
    sys.stdout.write(e.out.decode('utf-8', 'replace'))
    if code[0] not in ('exit', 'return'):
        sys.stdout.write('\n[emulator] %s\n' % (code[0],))
    return code[1]


if __name__ == '__main__':
    sys.exit(main())
