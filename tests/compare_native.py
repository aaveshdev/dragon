"""Interleaved CPU time / peak RSS comparison of compiled speed.dgn binaries.

Build the same speed.dgn with the original and revised compiler, each with
its own DRAGON_HOME. Then run:
  python3 tests/compare_native.py OLD_BINARY NEW_BINARY --runs 5
Optionally pass --rust to build the shipped Rust comparison with rustc -O.
Linux only. RSS is sampled from /proc; short-lived processes may escape
sampling, so those are reported with the wait4 peak instead.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import tempfile
import time

NAMES = "fib mix divide spring sieve sieve_float balls words objects texts".split()

def once(exe, bench):
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen([str(exe)], env=dict(os.environ, BENCH=bench), stdout=out)
        peak = 0
        status = Path(f"/proc/{p.pid}/status")
        while True:
            pid, code, usage = os.wait4(p.pid, os.WNOHANG)
            if pid:
                break
            try:
                m = re.search(r"VmHWM:\s+(\d+)", status.read_text())
                if m:
                    peak = max(peak, int(m[1]))
            except (FileNotFoundError, ProcessLookupError):
                pass
            time.sleep(.001)
        p.returncode = os.waitstatus_to_exitcode(code)
        if p.returncode:
            raise RuntimeError(f"{exe} {bench}: exit {p.returncode}")
        out.seek(0)
        return usage.ru_utime+usage.ru_stime, (peak or usage.ru_maxrss)/1024, out.read().decode().strip()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--rust", action="store_true")
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument("--graph", action="store_true", help="compare binaries built from gc_graph.dgn instead")
    scenario.add_argument("--null-list", action="store_true", help="compare binaries built from null_list.dgn instead")
    scenario.add_argument("--collections", action="store_true", help="compare binaries built from collections.dgn instead")
    scenario.add_argument("--locality", action="store_true", help="compare binaries built from locality.dgn instead")
    scenario.add_argument("--short-lived", action="store_true", help="compare short_lived.dgn binaries")
    parser.add_argument("--json", type=Path)
    scenario.add_argument("--bench", choices=NAMES, help="select one original speed.dgn workload")
    a = parser.parse_args()
    if a.rust and (a.graph or a.null_list or a.collections or a.short_lived):
        parser.error("there is no Rust reference for these additional Dragon-specific workloads")
    if a.runs < 3:
        parser.error("at least 3 runs")
    with tempfile.TemporaryDirectory() as folder:
        programs = {"old":a.old.resolve(), "new":a.new.resolve()}
        if a.rust:
            rustc = shutil.which("rustc")
            if not rustc:
                parser.error("rustc is not installed")
            rust = Path(folder)/"rust"
            subprocess.run([rustc,"-O",Path(__file__).parent/("speed/locality.rs" if a.locality else "speed/speed.rs"),"-o",rust],check=True)
            programs["rust"] = rust
        result = {}
        for bench in (["short_lived"] if a.short_lived else ["gc_graph"] if a.graph else ["null_list"] if a.null_list else ["packed_zero","packed_nonzero","copies"] if a.collections else ["ascii_index","unicode_find"] if a.locality else [a.bench] if a.bench else NAMES):
            vals = {k:[] for k in programs}
            for i in range(a.runs):
                order = list(programs)
                if i % 2:
                    order.reverse()
                for k in order:
                    vals[k].append(once(programs[k],bench))
            outputs = {v[2] for runs in vals.values() for v in runs}
            if len(outputs)>1:
                try:
                    numbers=[float(v) for v in outputs]
                    equal=bench=="spring" and max(numbers)-min(numbers)<1e-9
                except ValueError:
                    equal=False
                if not equal:
                    raise RuntimeError(f"{bench}: different outputs {outputs}")
            result[bench] = {k:{"cpu_s":statistics.median(v[0] for v in runs),
                                "peak_mib":statistics.median(v[1] for v in runs),
                                "samples":runs} for k,runs in vals.items()}
            print(bench, " ".join(f"{k}: {d['cpu_s']:.4f}s / {d['peak_mib']:.2f} MiB" for k,d in result[bench].items()),flush=True)
        if a.json:
            a.json.write_text(json.dumps(result,indent=2)+"\n")

if __name__=="__main__":
    main()
