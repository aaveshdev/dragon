<p align="center">
  <img src="assets/mascot.svg" width="410" height="285" style="object-fit: cover; object-position: top;" alt="Machine answers to me, for I am Dragon.">
</p>

<h1 align="left"  ><img src="assets/logo.svg" height="44" alt="" style="vertical-align: middle;"> Dragon</h1>

Dragon is a general-purpose programming language with a readable syntax. It supports imperative, object-oriented and
functional styles, and its compiler writes machine code directly for Linux, Windows, macOS, Android, iOS, WebAssembly,
microcontrollers and machines without an operating system.

This repository holds the compiler, the standard library, and a UI framework for Android, iOS, Windows and Linux apps. The
compiler is written in Dragon and builds itself. It needs no C compiler, assembler or linker. [Vaelis](#programs-without-an-operating-system)
is an operating system written in Dragon, and lives in its own project.

Website and docs: [dragon-lang.org](https://www.dragon-lang.org/).

## Features

- **Readable syntax** that is quick to pick up.
- **Dynamic typing** with first-class functions, closures and classes (`func`, `class`, `extends`, `this`, `super`).
- **Optional types**: `int`, `float`, `list[float]`, and classes with declared fields. They are checked while the program
  runs and make it faster.
- **Familiar control flow**: `if` / `elif` / `else`, `while`, `for ... in`, `for (;;)`, `switch` / `case`,
  `try` / `catch` / `finally` / `raise`.
- **Async/await and threads**: `async` / `await`, and a `thread` module for concurrent work.
- **Machine code for every target** from one computer, without a toolchain for each of them.
- **Libraries** (`.so`, `.dll`, `.a`) with a C header, for use from other languages.
- **WebAssembly** programs and libraries, with a loader for web pages and Node.
- **Graphics card**: `gpu.map` and `gpu.sum` run a function there when built with `--gpu`.
- **Apps** for Android, iOS, Windows and Linux from one project, with a preview in the browser.
- **Package manager** with a lock file.
- **Interactive shell**: `dragon --repl`.

## Example

```dragon
import "thread"
import "math"

class Animal {
    func init(name) { this.name = name }
    func speak() { showln(this.name, "speaks") }
}

class Dog extends Animal {
    func speak() {
        super.speak()
        showln("Woof")
    }
}

func distance(x: float, y: float) -> float {
    return math.sqrt(x * x + y * y)
}

func worker(id: int) -> int {
    sleep(0.1)
    return id * id
}

var pet = Dog("Rex")
pet.speak()
showln(distance(3, 4))

var jobs = []
for i in math.range(5) { jobs.push(thread.spawn(worker, [i])) }
for job in jobs { showln(await job) }

try { raise "something went wrong" } catch (e) { showln("caught:", e) }
```

## Installing

On Linux and macOS:

```bash
curl -fsSL https://dragon-lang.org/install | bash
```

It goes to `~/.dragon`. On Windows, unpack the archive and add its folder to `PATH`; keep the `app` folder next to
`dragon.exe`. Archives are on [dragon-lang.org](https://dragon-lang.org/downloads) and under
[Releases](https://github.com/aaveshdev/dragon/releases) for x86-64 and ARM64. Linux needs glibc.

## Running

```bash
dragon <file.dgn> [args...]        # Compile a script and run it
dragon --repl                      # Interactive shell
dragon run [dir]                   # Build and start the project in a folder
dragon -v | --version              # Version and build details
dragon help [command]
```

The compiler is one file, `dragon` or `dragon.exe`. Put its folder on your `PATH`. Arguments after the script reach it as
`argv`.

## Compiling

```bash
dragon -c input.dgn -o output                          # Program for this computer
dragon -c input.dgn -o output.exe --target windows-x64 # For another system
dragon -c input.dgn -o output.exe --window             # Without a console window on Windows
dragon --lib input.dgn -o output                       # Shared library and C header
dragon -c input.dgn -o output --gpu                    # Use the graphics card for gpu.map and gpu.sum
```

| Target | Result |
| --- | --- |
| `linux-x64`, `linux-arm64`, `linux-arm32` | programs and libraries |
| `windows-x64`, `windows-arm64` | programs and libraries |
| `macos-arm64`, `macos-x64` | libraries; programs are linked on a Mac with Apple's command line tools |
| `android-arm64`, `android-arm32`, `android-x64`, `android-all` | libraries and apps |
| `ios-arm64`, `ios-arm64-sim`, `ios-x86_64-sim`, `ios-all` | libraries and apps, `--xcframework` |
| `wasm32`, `wasm32-wasi` | WebAssembly programs and libraries |
| `avr-uno`, `avr-nano`, `avr-mega` | Intel HEX, from Dragon or C |
| `rp2040-ram`, `stm32f103-ram`, `cortex-m-ram`, `rv32-ram`, `esp32c3-ram`, `esp32-ram`, `esp8266-image` | small whole-number programs |

Several targets can be given at once, separated by commas.

## Types

Types are optional, and a program can use them only where they help.

```dragon
class Ball {
    x: float
    v: float = 2
    hits: int
    func move(dt: float) { this.x = this.x + this.v * dt }
}

func dot(a: list[float], b: list[float]) -> float {
    var sum: float = 0
    for (var i: int = 0; i < len(a); i++) { sum = sum + a[i] * b[i] }
    return sum
}
```

- `int` has 64 bits and wraps around. `float` is a 64-bit decimal. A whole number becomes a `float` where one is asked for,
  and anything else is an error that `try` can catch.
- `/` can give a decimal. `floor_int(a / b)` gives a whole number.
- `list[float]` keeps its numbers side by side in memory.
- Declared fields have fixed places, and a class name can be used as a type, also in `list[Ball]`.
- `str`, `bool`, `list`, `map` and `number` are accepted and not checked.

Declare the variables of inner loops, the fields of classes with many objects, and the functions called from loops.

## Benchmarks

Eighteen small programs with declared types, against the same programs in other languages. Seconds, lower is better, the best
of 10 to 18 runs.

| Program | Dragon | C | Rust | Blood | Go | Node | Python |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| fib: recursive calls, fib(35) | 0.020 | 0.015 | 0.020 | 0.033 | 0.039 | 0.093 | 0.98 |
| divide: 100 million divisions by 7 | 0.257 | 0.255 | 0.248 | 0.233 | 0.262 | 1.551 | 8.77 |
| divide_by: the same, the 7 is read when the program starts | 0.445 | 0.549 | 0.439 | 0.441 | 0.533 | 1.546 | 9.04 |
| spring: 100 million decimal steps | 0.315 | 0.314 | 0.315 | 0.315 | 0.317 | 0.338 | 3.28 |
| sieve: primes below 10 million, whole numbers | 0.215 | 0.174 | 0.169 | 0.158 | 0.167 | 0.125 | 1.73 |
| sieve_float: the same with decimals | 0.180 | 0.156 | 0.163 | 0.149 | 0.155 | 0.235 | 1.67 |
| balls: 100 million method calls on objects | 0.112 | 0.116 | 0.109 | 0.114 | 0.132 | 0.209 | 6.45 |
| words: 3 million updates of a map | 0.072 | 0.216 | 0.159 | 0.100 | 0.134 | 0.145 | 0.56 |
| objects: make 1 million objects | 0.024 | 0.020 | 0.033 | 0.037 | 0.129 | 0.189 | 0.30 |
| texts: make 1 million texts | 0.024 | 0.056 | 0.065 | 0.026 | 0.133 | 0.156 | 0.09 |
| add_lists: `a[i] = b[i] + c[i] * k`, 300 million times | 0.037 | 0.050 | 0.041 | 0.030 | 0.103 | 0.265 | 8.07 |
| total: add up 300 million whole numbers from a list | 0.026 | 0.080 | 0.017 | 0.080 | 0.080 | 0.265 | 5.03 |
| shell: sort 1 million whole numbers (Shell sort) | 0.173 | 0.152 | 0.147 | 0.138 | 0.156 | 0.272 | 8.43 |
| knap: knapsack with 400 things, a table of 200,000 | 0.023 | 0.029 | 0.046 | 0.034 | 0.055 | 0.176 | 4.99 |
| matmul: multiply two 400x400 tables of whole numbers | 0.017 | 0.035 | 0.034 | 0.044 | 0.087 | 0.153 | 4.18 |
| gcds: 20 million greatest common divisors | 0.113 | 0.186 | 0.112 | 0.113 | 0.189 | 0.105 | 2.34 |
| vecs: 100 million short-lived vectors | 0.048 | 0.040 | 0.048 | 0.049 | 0.049 | 0.643 | - |
| mix: 300 million steps of one formula | 0.001 | 0.313 | 0.067 | 0.034 | 0.314 | 0.420 | 13.31 |

Leaving out `mix`, Dragon takes 0.80 times as long as C, 0.86 times as long as Rust, 0.85 times as long as Blood and
0.56 times as long as Go (geometric mean). For `mix` the compiler recognises the formula and works out the result without
running the loop, so it says nothing about ordinary loops. For `knap` and `matmul` it does several steps at once with AVX2 where
the others, built like this, do one; the same can be written by hand in C and Rust. Dragon is behind in both sieves and `shell`, and behind Rust in `total`.
Differences below 5% are noise.

Thirteen everyday programs (`tests/speed/everyday.dgn` and `everyday.rs`), seconds and MB:

| Program | Dragon | Rust |
| --- | ---: | ---: |
| trees: make and count trees of objects | 0.029 / 44.9 | 0.040 / 19.1 |
| nbody: five planets, a million steps | 0.051 / 1.7 | 0.035 / 2.1 |
| mandel: Mandelbrot set | 0.084 / 2.2 | 0.068 / 2.1 |
| fannkuch: turning over cards | 0.021 / 1.6 | 0.014 / 2.1 |
| queens: 11 queens | 0.002 / 1.8 | 0.002 / 2.1 |
| intmap: 5 million updates of a map with numbers | 0.218 / 16.7 | 0.100 / 10.6 |
| split: take a line apart 500,000 times | 0.081 / 2.0 | 0.110 / 2.1 |
| build: a text of 3 million pieces | 0.040 / 28.3 | 0.023 / 14.3 |
| sorting: `sort()` of a million numbers | 0.031 / 17.0 | 0.027 / 17.4 |
| collatz: the 3n+1 problem below a million | 0.145 / 1.6 | 0.146 / 2.1 |
| floyd: shortest ways between 400 places | 0.017 / 2.8 | 0.024 / 3.3 |
| insertion: insertion sort of 20,000 numbers | 0.080 / 1.8 | 0.055 / 2.3 |
| matf: multiply two 400x400 tables of decimals | 0.013 / 5.2 | 0.035 / 5.9 |

Here Dragon and Rust are about even: Dragon takes 1.09 times as long and 1.04 times the memory (geometric mean), with large differences both ways.

Three larger tests, from a [comparison of Blood and Rust](https://fatihinci.com/blog/is-blood-faster-than-rust/) that also gives Rust
a faster allocator, mimalloc. Milliseconds and MB, the median of 20 or 30 runs on one core:

| Test | Dragon | Blood | Rust | Rust, mimalloc |
| --- | ---: | ---: | ---: | ---: |
| json: read an 80 MB file, add up fields, write it again | 377 / 320 | 266 / 216 | 396 / 354 | 315 / 301 |
| trees: make and drop 68 million small objects | 1025 / 51 | 470 / 18 | 1072 / 34 | 520 / 21 |
| math: spectral norm, 2500 | 265 / 2 | 263 / 2 | 263 / 2 | 264 / 4 |

Dragon reads JSON into maps, the others into structs made for the file. Here Blood is 0.0.30, and Blood and Rust are built for
processors with AVX2. The Dragon programs are in `tests/speed/large`.

Most memory in use, in MB:

| Program | Dragon | C | Rust | Blood | Go | Node | Python |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| balls | 1.6 | 1.7 | 2.1 | 1.8 | 2.1 | 42.3 | 11.8 |
| sieve | 77.9 | 77.6 | 78.4 | 78.1 | 78.7 | 77.7 | 88.1 |
| words | 2.1 | 1.7 | 2.2 | 1.9 | 7.1 | 42.4 | 11.9 |
| objects | 40.8 | 39.3 | 40.4 | 40.8 | 46.9 | 175.0 | 111.1 |
| texts | 24.9 | 39.8 | 55.5 | 24.7 | 76.4 | 123.3 | 65.1 |
| shell | 9.4 | 9.0 | 9.7 | 9.4 | 9.9 | 59.8 | 49.9 |

Size of the program with all benchmarks, without debug information:

| Dragon | C | Rust | Blood | Go |
| ---: | ---: | ---: | ---: | ---: |
| 93 KB | 18 KB | 382 KB | 170 KB | 1.4 MB |

Measured on one Linux x86-64 machine, a virtual Intel Xeon at 2.3 GHz with two cores, on 1 January 2027: Dragon 1.9.1,
GCC 13.3 `-O2`, Rust 1.97 `-O`, Blood 0.0.28 `blood build`, Go 1.24, Node 22 and Python 3.13. Node had 4 runs, Python one, and
none for `vecs`. Times include starting the program. The languages do not do exactly the same work: Blood stops when a whole number overflows and
builds for processors with AVX2, Dragon looks for AVX2 when the program runs, C and Rust are built for any x86-64 processor.
C has no map of its own, so `words` uses a small one written for the test. Blood is an early pre-alpha, so its numbers may
change soon. Other machines will give other numbers.

The programs are in `tests/speed`. `python3 tests/speed.py` measures Dragon on your machine, and Rust next to it when `rustc` is
installed.

## Standard library

Available through `import`:

- `math`: numeric and math functions
- `json`, `base64`, `xml`, `zip`: reading and writing data, reading archives. JSON keeps the order of its keys
- `file` / `path`: files and folders
- `os`: environment and system information
- `time`: dates and clocks
- `net`: HTTP client and server, sockets, WebSocket
- `crypto`, `uuid`: SHA-2, MD5, HMAC, PBKDF2, AES-GCM, random identifiers
- `sqlite`: databases
- `pdf` / `font`: PDF files and text layout
- `thread`: threads, locks and shared data
- `ffi` / `struct` / `mem`: calling C libraries
- `gpu`: work on the graphics card
- `js`: the web page around a WebAssembly program

On Linux, `net` uses libcurl, `crypto` libcrypto, `xml` libxml2 and `sqlite` libsqlite3.

## WebAssembly

```bash
dragon -c game.dgn --target wasm32 -o game             # game.wasm and game.js
node game.js                                           # Run it in Node 22 or newer
dragon --lib words.dgn --target wasm32 -o words        # words.wasm, words.js and words.d.ts
dragon -c tool.dgn --target wasm32-wasi -o tool        # For wasmtime and similar hosts
```

```js
import { load } from "./words.js";
const words = await load();
words.count("three small words");
```

The `js` module reaches the page: `js.set("document.title", "Hello")`, `js.get("window.innerWidth")` and
`js.call("console.log", "text")`. The modules `thread`, `net`, `ffi` and `sqlite` are not available on WebAssembly.
`examples/wasm` has a small page.

## Graphics card

```dragon
import "gpu"

func height(i: int, width: int, waves: list[float]) -> float {
    var x: float = i % width
    return waves[i % len(waves)] * x * 0.5
}
var picture = gpu.map(height, 1000000, 1000, [0.5, 1.25, 2.0])
```

Built with `--gpu`, the function runs on the card through the OpenCL driver of NVIDIA, AMD or Intel. Without a usable card,
the same program does the work on the processor. The function needs declared parameters and a declared result, and can use
loops, conditions, arithmetic and `math`. `--gpu-single` calculates with 32-bit decimals, which many cards do much faster.
`DRAGON_GPU_LOG=1` in the environment shows where the work ran.

## App development

Apps are written with a class-based widget framework (`import "dragon/ui" as *`: `App`, `Screen`, `Col`, `Button`, `Component`
and so on) and compiled to a native library, so no interpreter or source ships with the app.

```bash
dragon create myapp [--package com.example.myapp] [--platforms android,linux]
dragon preview myapp                                   # In the browser, reloads on changes
dragon build myapp --platform linux|windows|android|ios
dragon run --platform android myapp --watch            # Install, start, and repeat after every change
```

| Platform | Renderer | To build a package | Status |
| --- | --- | --- | --- |
| Android | Jetpack Compose | Android SDK | runs on phones |
| iOS | SwiftUI | a Mac with Xcode | runs on an iPhone |
| Windows | WPF | .NET 8 SDK | runs on Windows |
| Linux | GTK 3, or the browser | nothing or GTK 3 | runs on Ubuntu 24.04 |

The framework also has file, picture and date pickers, the camera, saved settings (`Prefs`), secure storage, notifications,
location and permissions. Samples are in `examples/`: `counter`, `components`, `controls`, `selection`, `map`, `scanner` and `new_widgets`. [Dragon Studio](https://github.com/aaveshdev/DragonStudio) is an Android IDE written in
Dragon. `dragon migrate` renames code from before the 2.0 vocabulary.

## Packages

```bash
dragon search
dragon add dragon_game
dragon install                     # After cloning a project
```

Packages come from [aaveshdev/dragon-packages](https://github.com/aaveshdev/dragon-packages). They cover games, audio, web
views, scanning, SQLite, MySQL, PostgreSQL, servers and more, and may carry Kotlin, Swift or C# plugins.

They are downloaded with `curl`, which Windows and macOS include, or with `wget`. Every download is checked against the hash in
the registry and in `dragon.lock`. Git is needed only for a registry that is not on public GitHub, set with `DRAGON_REGISTRY`,
and as a fallback when there is neither `curl` nor `wget`.

## Programs without an operating system

```bash
dragon --baremetal x86_64 kernel.dgn -o kernel.elf --qemu
```

`x86_64`, `aarch64`, `riscv64`, `x86_64-uefi` and `aarch64-uefi` are available. The first three accept the whole language except
the `thread` and `net` modules and async functions. `--qemu` starts the image.

| Module | What it does |
| --- | --- |
| `hw` | memory access, ports, clocks, heap figures, `halt` |
| `task` | tasks that take turns, sleep, wait and share data under a lock |
| `blob` | files put into the image with `--embed FILE` |

`--kernel FILE` or `--kernel FOLDER` adds modules of your own or replaces parts of the runtime. That is how Vaelis is built, from
Dragon alone.

## Microcontrollers

```bash
dragon -c blink.dgn --target avr-uno -o blink.hex
dragon -c blink.c --target avr-uno -o blink.hex        # C, without avr-gcc
```

AVR boards have the widest support, with headers and drivers for common modules in `avr-include/`. The other boards take
small whole-number programs. This output has been run in simulators, not on boards.

## Building the compiler

Dragon is written in Dragon, so it takes a Dragon to build it. Python 3 runs the scripts.

```bash
git clone https://github.com/aaveshdev/dragon.git
cd dragon
python3 tools/rebuild.py --test    # Build until two results are identical, write ./dragon, test
python3 tests/check.py             # Every test, skipping what is not installed
python3 tools/release.py           # The above, the other compilers, and the archives in release/
```

The first time, `rebuild.py` downloads the release it is built with. After that it uses `./dragon`, and keeps the one before as
`dragon.old`. On Linux x86-64 the compiler builds itself in about 20 seconds.

## Project structure

```
frontend/       lexer, parser, checks, imports, and the C front end for AVR
machine/        code generators, file formats, runtime, command line
app/            UI framework, platform hosts, packages, browser preview
avr-include/    headers and drivers for AVR
examples/       sample programs and apps
tests/          test suites and reference programs
tools/          build and release scripts
assets/         logo and mascot
```

## Limits

- `thread` and `net` need an operating system, so they are missing on WebAssembly and bare metal.
- Libraries built with `--lib` pass numbers, text, truth values and lists of text to other languages, not maps or objects.
- The C++ accepted for microcontrollers is a small part of the language.

## License

MIT. See [LICENSE](LICENSE). Parts with other licences are listed in [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt).
