"""Compare range guards on/off using identical source and median CPU time.

Run on Linux/macOS: python3 tests/loop_range_benchmark.py [--runs 7]
No external compiler. DRAGON_BOUNDS=0 disables only the new range pass.
"""
import argparse
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--runs", type=int, default=7)
parser.add_argument("--output", type=Path)
parser.add_argument("--cases", nargs="+", default=["shell", "knap", "matmul", "sieve", "sieve_float", "total", "add_lists", "objects"])
args = parser.parse_args()
assert args.runs >= 3

def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime

def once(exe, bench):
    old = cpu()
    p = subprocess.run([exe], env=dict(os.environ, BENCH=bench), capture_output=True, check=True, timeout=120)
    return cpu() - old, p.stdout

with tempfile.TemporaryDirectory() as tmp:
    bins = {}
    for key, val in (("checked", "0"), ("guarded", "1")):
        path = Path(tmp) / key
        subprocess.run([root/"dragon", "-c", root/"tests/speed/speed.dgn", "-o", path], check=True, env=dict(os.environ, DRAGON_HOME=str(root), DRAGON_BOUNDS=val), timeout=120)
        bins[key] = path
    data = {}
    for name in args.cases:
        runs = {key: [] for key in bins}
        for i in range(args.runs):
            order = list(bins)[::(1 if i % 2 == 0 else -1)]
            for key in order:
                runs[key].append(once(bins[key], name))
        assert len({x[1] for a in runs.values() for x in a}) == 1, (name, runs)
        data[name] = {key: {"median_cpu_seconds": round(statistics.median(x[0] for x in a), 6), "samples_cpu_seconds": [round(x[0], 6) for x in a]} for key, a in runs.items()}
        print(name, {k:v["median_cpu_seconds"] for k,v in data[name].items()}, flush=True)
        if args.output:
            args.output.write_text(json.dumps(data, indent=2) + "\n")
