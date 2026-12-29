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
curl -fsSL https://dragon-lang.org/install.sh | bash
```

It goes to `~/.dragon`. On Windows, unpack the archive and add its folder to `PATH`; keep the `app` folder next to
`dragon.exe`. Archives are on [dragon-lang.org](https://dragon-lang.org/downloads) for x86-64 and ARM64. Linux needs glibc.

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

Ten small programs with declared types, against the same programs in other languages. Seconds, lower is better, the best of
at least five runs.

| Program | Dragon | C | Rust | Go | Node | Python |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| fib: recursive calls, fib(35) | 0.039 | 0.027 | 0.028 | 0.053 | 0.126 | 1.24 |
| divide: 100 million divisions | 0.593 | 0.619 | 0.521 | 0.619 | 1.927 | 13.17 |
| spring: 100 million decimal steps | 0.508 | 0.508 | 0.510 | 0.485 | 0.510 | 4.03 |
| sieve: primes below 10 million, whole numbers | 0.294 | 0.278 | 0.282 | 0.284 | 0.253 | 1.78 |
| sieve_float: the same with decimals | 0.324 | 0.286 | 0.290 | 0.287 | 0.331 | 1.86 |
| balls: 100 million method calls on objects | 0.261 | 0.127 | 0.127 | 0.158 | 0.265 | 9.16 |
| words: 3 million updates of a map | 0.317 | 0.308 | 0.218 | 0.176 | 0.197 | 0.62 |
| objects: make 1 million objects | 0.223 | 0.029 | 0.043 | 0.131 | 0.177 | 0.41 |
| texts: make 1 million texts | 0.083 | 0.081 | 0.100 | 0.168 | 0.160 | 0.14 |
| mix: 300 million steps of one formula | 0.002 | 0.382 | 0.115 | 0.371 | 0.523 | 20.08 |

Dragon is close to C in loops, arithmetic and text. Method calls on objects take about twice as long, and making many objects
is the weakest point. Over the first nine programs Dragon takes about 1.4 times as long as C or Rust (geometric mean). `mix` is
left out of that figure: the compiler recognises this kind of formula and works out the result without running the loop, so it
says nothing about ordinary loops.

Peak memory in MB, where it is more than a few:

| Program | Dragon | C | Rust | Go | Node | Python |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| sieve | 78 | 78 | 78 | 79 | 78 | 87 |
| objects | 108 | 40 | 40 | 48 | 174 | 110 |
| texts | 35 | 40 | 56 | 76 | 123 | 65 |

Size of the program with all ten benchmarks, without debug information:

| Dragon | C | Rust | Go |
| ---: | ---: | ---: | ---: |
| 72 KB | 14 KB | 388 KB | 1.4 MB |

Measured on one Linux x86-64 machine, a virtual Intel Xeon at 2.6 GHz with two cores, on 28 December 2026: Dragon 1.0.9,
GCC 13.3 `-O2`, Rust 1.97 `-O`, Go 1.24, Node 22 and Python 3.13. Python ran once. Times include starting the program. C has no
map of its own, so `words` uses a small one written for the test. Node's whole-number `sieve` uses 32-bit numbers. Other
machines will give other numbers: `python3 tests/speed.py` measures Dragon on yours, and Rust next to it when `rustc` is installed.

## Standard library

Available through `import`:

- `math`: numeric and math functions
- `json`, `base64`, `xml`, `zip`: reading and writing data, reading archives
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
location and permissions. Android Studio has a plugin in `tools/android-studio-plugin`. Samples are in `examples/`: `counter`,
`components`, `controls`, `selection`, `map` and `scanner`. `dragon migrate` renames code from before the 2.0 vocabulary.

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

The compiler is built with an earlier `dragon`. Python 3 runs the scripts.

```bash
git clone https://github.com/aaveshdev/dragon.git
cd dragon
python3 tools/rebuild.py --test    # Build until two results are identical, install, test
python3 tests/check.py             # Every test, skipping what is not installed
python3 tools/release.py           # The above, the other compilers, and the archives in release/
```

`rebuild.py` keeps the previous compiler as `dragon.old`.

macOS programs have to be linked on a Mac, so `release.py` alone leaves those archives out. The `Release` workflow in
`.github/workflows` builds all six, installs and runs each on its own system, and makes a draft release.

## Project structure

```
frontend/       lexer, parser, checks, imports, and the C front end for AVR
machine/        code generators, file formats, runtime, command line
app/            UI framework, platform hosts, packages, browser preview
avr-include/    headers and drivers for AVR
examples/       sample programs and apps
tests/          test suites and reference programs
tools/          build and release scripts, Android Studio plugin
assets/         logo and mascot
```

## Limits

- `thread` and `net` need an operating system, so they are missing on WebAssembly and bare metal.
- Libraries built with `--lib` pass numbers, text, truth values and lists of text to other languages, not maps or objects.
- The C++ accepted for microcontrollers is a small part of the language.

## License

MIT. See [LICENSE](LICENSE). Parts with other licences are listed in [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt).
