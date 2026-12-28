// Runs __DRAGON_FILE__ in a web page or in Node. Written by the Dragon compiler.
//
//   import { run } from "./__DRAGON_STEM__.js";          a program
//   await run({ print: text => ..., args: ["a"] });
//
//   import { load } from "./__DRAGON_STEM__.js";         a library
//   const lib = await load();
//   lib.add(1, 2);
//
// Options: args, env, print, printError, input (a text or a function giving lines),
// files (an object of path: text or bytes), imports (what js.call can reach), source.

const FILE = "__DRAGON_FILE__";
const EXPORTS = __DRAGON_EXPORTS__;
const encoder = new TextEncoder(), decoder = new TextDecoder();
const node = typeof process !== "undefined" && process.versions?.node ? process : null;
const OK = 0, BADF = 8, EXIST = 20, INVAL = 28, ISDIR = 31, NOENT = 44, NOTDIR = 54, NOTEMPTY = 55;

export class DragonExit extends Error {
  constructor(code, text) {
    super(text || "the program ended with status " + code);
    this.code = code;
  }
}

// Files in memory, for a web page.
class Memory {
  constructor(files) {
    this.all = new Map([["", null]]);
    for (const [path, data] of Object.entries(files || {})) {
      const parts = path.split("/").filter(Boolean);
      for (let i = 1; i < parts.length; i++) this.all.set(parts.slice(0, i).join("/"), null);
      this.all.set(parts.join("/"), { data: typeof data === "string" ? encoder.encode(data) : new Uint8Array(data) });
    }
  }
  parent(path) { return path.split("/").slice(0, -1).join("/"); }
  kind(path) { const f = this.all.get(path); return f === undefined ? 0 : f ? 4 : 3; }
  size(path) { return this.all.get(path).data.length; }
  open(path, make, cut) {
    if (!this.all.has(path)) {
      if (!make || this.kind(this.parent(path)) !== 3) return null;
      this.all.set(path, { data: new Uint8Array(0) });
    }
    const f = this.all.get(path);
    if (cut) f.data = new Uint8Array(0);
    return f;
  }
  read(f, at, size) { return f.data.subarray(at, at + size); }
  write(f, at, bytes) {
    if (at + bytes.length > f.data.length) {
      const more = new Uint8Array(at + bytes.length);
      more.set(f.data); f.data = more;
    }
    f.data.set(bytes, at);
  }
  end(f) { return f.data.length; }
  close() {}
  list(path) {
    const names = [];
    for (const [p] of this.all) if (p && this.parent(p) === path) names.push([p.split("/").pop(), this.kind(p)]);
    return names;
  }
  mkdir(path) {
    if (this.all.has(path)) return EXIST;
    if (this.kind(this.parent(path)) !== 3) return NOENT;
    this.all.set(path, null); return OK;
  }
  rmdir(path) {
    if (this.kind(path) !== 3) return NOENT;
    if (this.list(path).length) return NOTEMPTY;
    this.all.delete(path); return OK;
  }
  unlink(path) { if (this.kind(path) !== 4) return NOENT; this.all.delete(path); return OK; }
  rename(from, to) {
    if (!this.all.has(from)) return NOENT;
    for (const [p, f] of [...this.all]) {
      if (p === from || p.startsWith(from + "/")) { this.all.delete(p); this.all.set(to + p.slice(from.length), f); }
    }
    return OK;
  }
}

// The files of this computer, for Node.
class Disk {
  constructor(fs) { this.fs = fs; }
  real(path) { return "/" + path; }
  kind(path) {
    try { return this.fs.statSync(this.real(path)).isDirectory() ? 3 : 4; } catch { return 0; }
  }
  size(path) { return this.fs.statSync(this.real(path)).size; }
  open(path, make, cut) {
    try {
      const flags = make ? (cut ? "w+" : this.kind(path) ? "r+" : "w+") : "r";
      return { fd: this.fs.openSync(this.real(path), flags) };
    } catch { return null; }
  }
  read(f, at, size) {
    const out = new Uint8Array(size);
    return out.subarray(0, this.fs.readSync(f.fd, out, 0, size, at));
  }
  write(f, at, bytes) { this.fs.writeSync(f.fd, bytes, 0, bytes.length, at); }
  end(f) { return this.fs.fstatSync(f.fd).size; }
  close(f) { this.fs.closeSync(f.fd); }
  list(path) { return this.fs.readdirSync(this.real(path), { withFileTypes: true }).map(e => [e.name, e.isDirectory() ? 3 : 4]); }
  attempt(work) {
    try { work(); return OK; } catch (e) { return { EEXIST: EXIST, ENOTEMPTY: NOTEMPTY, ENOTDIR: NOTDIR }[e.code] || NOENT; }
  }
  mkdir(path) { return this.attempt(() => this.fs.mkdirSync(this.real(path))); }
  rmdir(path) { return this.attempt(() => this.fs.rmdirSync(this.real(path))); }
  unlink(path) { return this.attempt(() => this.fs.unlinkSync(this.real(path))); }
  rename(from, to) { return this.attempt(() => this.fs.renameSync(this.real(from), this.real(to))); }
}

class Host {
  constructor(options, fs) {
    this.options = options;
    this.files = fs && !options.files ? new Disk(fs) : new Memory(options.files);
    this.fs = fs;
    this.args = [FILE, ...(options.args || [])];
    // Relative paths start where Node was started.
    this.start = this.files instanceof Disk ? node.cwd() : "/";
    this.env = Object.entries(options.env || (node ? node.env : {})).map(([k, v]) => k + "=" + v);
    this.env.push("DRAGON_START=" + this.start);
    this.open = new Map([[3, { dir: "" }]]);
    this.lines = ["", ""];
    this.lastError = "";
    this.typed = null;
    this.answer = null;
  }
  get bytes() {
    if (this.view8?.buffer !== this.memory.buffer) this.view8 = new Uint8Array(this.memory.buffer);
    return this.view8;
  }
  get view() {
    if (this.viewAll?.buffer !== this.memory.buffer) this.viewAll = new DataView(this.memory.buffer);
    return this.viewAll;
  }
  text(p, n) { return decoder.decode(this.bytes.slice(p, p + n)); }
  // Text goes out in whole lines, except in Node.
  put(which, bytes) {
    const own = which === 2 ? this.options.printError : this.options.print;
    if (which === 2) this.lastError += decoder.decode(bytes);
    if (which === 2 && this.library) return;
    if (!own && this.fs) { this.fs.writeSync(which, bytes); return; }
    const decoders = this.decoders ||= [new TextDecoder(), new TextDecoder()];
    const all = (this.lines[which - 1] + decoders[which - 1].decode(bytes, { stream: true })).split("\n");
    this.lines[which - 1] = all.pop();
    const say = own || (which === 2 ? console.error : console.log);
    for (const line of all) say(line);
  }
  flush() {
    for (const which of [1, 2]) if (this.lines[which - 1]) {
      const say = which === 2 ? this.options.printError || console.error : this.options.print || console.log;
      say(this.lines[which - 1]); this.lines[which - 1] = "";
    }
  }
  take(size) {
    const input = this.options.input;
    if (input === undefined && this.fs) {
      const out = new Uint8Array(size);
      for (;;) {
        try { return out.subarray(0, this.fs.readSync(0, out, 0, size, null)); }
        catch (e) { if (e.code === "EOF") return out.subarray(0, 0); if (e.code !== "EAGAIN") throw e; }
      }
    }
    if (!this.typed || !this.typed.length) {
      if (typeof input === "string") { this.typed = this.typed ? new Uint8Array(0) : encoder.encode(input); }
      else {
        const line = typeof input === "function" ? input() : typeof prompt === "function" ? prompt("") : null;
        this.typed = line == null ? new Uint8Array(0) : encoder.encode(line + "\n");
      }
    }
    const some = this.typed.subarray(0, size);
    this.typed = this.typed.subarray(some.length);
    return some;
  }
  path(fd, p, n) {
    const parts = [];
    for (const part of (this.open.get(fd).dir + "/" + this.text(p, n)).split("/")) {
      if (part === "..") parts.pop(); else if (part && part !== ".") parts.push(part);
    }
    return parts.join("/");
  }
  strings(list, at, text) {
    for (const s of list) {
      const b = encoder.encode(s + "\0");
      this.view.setUint32(at, text, true); this.bytes.set(b, text);
      at += 4; text += b.length;
    }
    return OK;
  }
  sizes(list, count, size) {
    this.view.setUint32(count, list.length, true);
    this.view.setUint32(size, list.reduce((n, s) => n + encoder.encode(s).length + 1, 0), true);
    return OK;
  }
  // Every piece of memory a call names.
  *pieces(list, count) {
    for (let i = 0; i < count; i++) yield [this.view.getUint32(list + i * 8, true), this.view.getUint32(list + i * 8 + 4, true)];
  }
  reach(name) {
    let owner = null, at = { ...(this.options.imports || {}) };
    const parts = name.split(".");
    at = parts[0] in at ? at : globalThis;
    for (const part of parts) { owner = at; at = at?.[part]; }
    return [owner, at, parts[parts.length - 1]];
  }
  imports() {
    const h = this;
    return {
      dragon: {
        js_call(np, nn, ap, an) {
          let result, name = h.text(np, nn);
          const args = JSON.parse(h.text(ap, an));
          try {
            const set = name.startsWith("="), [owner, what, last] = h.reach(set ? name.slice(1) : name);
            if (set) { owner[last] = args[0]; result = null; }
            else if (typeof what === "function") result = what.apply(owner, args);
            else if (args.length) throw new Error(name + " is not a function");
            else result = what;
            h.answer = encoder.encode(JSON.stringify(result) ?? "null");
            return h.answer.length;
          } catch (e) {
            h.answer = encoder.encode(String(e?.message ?? e));
            return -h.answer.length - 1;
          }
        },
        js_answer(p, n) { h.bytes.set(h.answer.subarray(0, n), p); },
      },
      wasi_snapshot_preview1: {
        args_sizes_get: (n, s) => h.sizes(h.args, n, s),
        args_get: (at, text) => h.strings(h.args, at, text),
        environ_sizes_get: (n, s) => h.sizes(h.env, n, s),
        environ_get: (at, text) => h.strings(h.env, at, text),
        clock_time_get(which, precision, out) {
          const ms = which === 0 ? Date.now() : performance.now();
          h.view.setBigUint64(out, BigInt(Math.round(ms * 1e6)), true);
          return OK;
        },
        random_get(p, n) { crypto.getRandomValues(h.bytes.subarray(p, p + n)); return OK; },
        poll_oneoff(list, out, count, done) {
          const ms = Number(h.view.getBigUint64(list + 24, true)) / 1e6;
          try { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); }
          catch { const end = performance.now() + ms; while (performance.now() < end); }
          h.view.setUint32(done, 1, true);
          return OK;
        },
        proc_exit(code) { h.flush(); throw new DragonExit(code, h.lastError.trim()); },
        fd_write(fd, list, count, done) {
          const f = h.open.get(fd);
          if (fd > 2 && !f?.file) return BADF;
          let n = 0;
          for (const [p, size] of h.pieces(list, count)) {
            const bytes = h.bytes.slice(p, p + size);
            if (fd <= 2) h.put(fd, bytes);
            else {
              if (f.append) f.at = h.files.end(f.file);
              h.files.write(f.file, f.at, bytes); f.at += size;
            }
            n += size;
          }
          h.view.setUint32(done, n, true);
          return OK;
        },
        fd_read(fd, list, count, done) {
          const f = h.open.get(fd);
          if (fd > 2 && !f?.file) return BADF;
          let n = 0;
          for (const [p, size] of h.pieces(list, count)) {
            const bytes = fd === 0 ? h.take(size) : h.files.read(f.file, f.at, size);
            h.bytes.set(bytes, p);
            if (fd !== 0) f.at += bytes.length;
            n += bytes.length;
            if (bytes.length < size) break;
          }
          h.view.setUint32(done, n, true);
          return OK;
        },
        fd_seek(fd, by, from, out) {
          const f = h.open.get(fd);
          if (!f?.file) return BADF;
          const at = Number(by) + (from === 0 ? 0 : from === 1 ? f.at : h.files.end(f.file));
          if (at < 0) return INVAL;
          f.at = at;
          h.view.setBigUint64(out, BigInt(at), true);
          return OK;
        },
        fd_close(fd) {
          const f = h.open.get(fd);
          if (!f || fd === 3) return BADF;
          if (f.file) h.files.close(f.file);
          h.open.delete(fd);
          return OK;
        },
        fd_prestat_get(fd, out) {
          if (fd !== 3) return BADF;
          h.view.setUint32(out, 0, true); h.view.setUint32(out + 4, 1, true);
          return OK;
        },
        fd_prestat_dir_name(fd, p) { h.bytes[p] = 47; return OK; },
        fd_readdir(fd, p, size, cookie, out) {
          const f = h.open.get(fd);
          if (!f || f.dir === undefined) return BADF;
          f.names ||= h.files.list(f.dir);
          const all = new Uint8Array(size);
          let n = 0;
          for (let i = Number(cookie); i < f.names.length && n < size; i++) {
            const name = encoder.encode(f.names[i][0]), one = new Uint8Array(24 + name.length), v = new DataView(one.buffer);
            v.setBigUint64(0, BigInt(i + 1), true); v.setUint32(16, name.length, true); one[20] = f.names[i][1]; one.set(name, 24);
            all.set(one.subarray(0, size - n), n); n = Math.min(size, n + one.length);
          }
          h.bytes.set(all.subarray(0, n), p); h.view.setUint32(out, n, true);
          return OK;
        },
        path_open(dir, look, p, n, how, rights, more, flags, out) {
          const path = h.path(dir, p, n), kind = h.files.kind(path);
          let entry;
          if (how & 2) { if (kind !== 3) return kind ? NOTDIR : NOENT; entry = { dir: path }; }
          else {
            if (kind === 3) return ISDIR;
            const file = h.files.open(path, (how & 1) !== 0, (how & 8) !== 0);
            if (!file) return NOENT;
            entry = { file, at: 0, append: (flags & 1) !== 0 };
          }
          let fd = 4;
          while (h.open.has(fd)) fd++;
          h.open.set(fd, entry); h.view.setUint32(out, fd, true);
          return OK;
        },
        path_filestat_get(dir, look, p, n, out) {
          const path = h.path(dir, p, n), kind = h.files.kind(path);
          if (!kind) return NOENT;
          h.bytes.fill(0, out, out + 64); h.bytes[out + 16] = kind;
          if (kind === 4) h.view.setBigUint64(out + 32, BigInt(h.files.size(path)), true);
          return OK;
        },
        path_create_directory: (dir, p, n) => h.files.mkdir(h.path(dir, p, n)),
        path_remove_directory: (dir, p, n) => h.files.rmdir(h.path(dir, p, n)),
        path_unlink_file: (dir, p, n) => h.files.unlink(h.path(dir, p, n)),
        path_rename: (a, p, n, b, q, m) => h.files.rename(h.path(a, p, n), h.path(b, q, m)),
      },
    };
  }
}

async function start(options) {
  const fs = node ? await import("node:fs") : null;
  const host = new Host(options, fs);
  let source = options.source ?? new URL(FILE, import.meta.url);
  if (fs && source instanceof URL && source.protocol === "file:") source = fs.readFileSync(source);
  if (source instanceof URL || typeof source === "string") {
    const answer = await fetch(source);
    if (!answer.ok) throw new Error("cannot load " + source + ": " + answer.status);
    source = await answer.arrayBuffer();
  }
  const module = source instanceof WebAssembly.Module ? source : await WebAssembly.compile(source);
  const made = await WebAssembly.instantiate(module, host.imports());
  host.memory = made.exports.memory;
  return [host, made.exports];
}

// Run a program to its end. Gives its exit status.
export async function run(options = {}) {
  const [host, exports] = await start(options);
  try { exports._start(); host.flush(); } catch (e) {
    if (e instanceof DragonExit) return e.code;
    throw e;
  }
  return 0;
}

// Load a library. Gives an object with its functions.
export async function load(options = {}) {
  const [host, exports] = await start(options);
  host.library = true;
  const put = text => {
    const b = encoder.encode(text), p = Number(exports.dgn_alloc(BigInt(b.length + 1)));
    host.bytes.set(b, p);
    return p;
  };
  const get = p => { let end = p; while (host.bytes[end]) end++; return host.text(p, end - p); };
  const free = p => exports.dgn_free(BigInt(p));
  const whole = n => (n >= -9007199254740991n && n <= 9007199254740991n ? Number(n) : n);
  const row = list => {
    const p = Number(exports.dgn_alloc(24n)), items = Number(exports.dgn_alloc(BigInt(list.length * 8 + 8)));
    const all = list.map(s => put(String(s)));
    all.forEach((q, i) => host.view.setBigInt64(items + i * 8, BigInt(q), true));
    host.view.setBigInt64(p, BigInt(items), true); host.view.setBigInt64(p + 8, BigInt(list.length), true);
    host.view.setBigInt64(p + 16, BigInt(list.length), true);
    return p;
  };
  const names = p => {
    const out = [], n = Number(host.view.getBigInt64(p + 8, true)), items = Number(host.view.getBigInt64(p, true));
    for (let i = 0; i < n; i++) out.push(get(Number(host.view.getBigInt64(items + i * 8, true))));
    return out;
  };
  const lib = { exports, memory: host.memory };
  const guarded = work => {
    const stack = exports.dgn_stack.value;
    host.lastError = "";
    try { return work(); } catch (e) {
      exports.dgn_stack.value = stack;
      if (e instanceof DragonExit && e.code) throw new Error(e.message.replace(/^Dragon error: /, ""));
      throw e;
    }
  };
  guarded(() => exports._initialize());
  for (const [name, [takes, gives]] of Object.entries(EXPORTS)) {
    lib[name] = (...args) => guarded(() => {
      const kept = [];
      const given = [...takes].map((kind, i) => {
        const v = args[i];
        if (kind === "I") return BigInt(typeof v === "number" ? Math.trunc(v) : v ?? 0);
        if (kind === "F") return Number(v);
        if (kind === "B") return v ? 1 : 0;
        const p = kind === "S" ? put(String(v)) : row(v);
        kept.push([kind, p]);
        return p;
      });
      const result = exports[name](...given);
      for (const [kind, p] of kept) kind === "S" ? free(p) : exports.dgn_free_strlist(BigInt(p));
      if (gives === "I") return whole(result);
      if (gives === "B") return result !== 0;
      if (gives === "S") { const text = get(result); free(result); return text; }
      if (gives === "L") { const list = names(result); exports.dgn_free_strlist(BigInt(result)); return list; }
      return result;
    });
  }
  return lib;
}

// `node __DRAGON_STEM__.js args...`
if (node && node.argv[1] && Object.keys(EXPORTS).length === 0) {
  const [{ pathToFileURL }, { realpathSync }] = await Promise.all([import("node:url"), import("node:fs")]);
  if (pathToFileURL(realpathSync(node.argv[1])).href === import.meta.url) node.exitCode = await run({ args: node.argv.slice(2) });
}
