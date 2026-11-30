"""Profile a repeatable local Python workload with PyGDO's Yappi dependency."""

import argparse
from pathlib import Path
import runpy
import sys
from time import perf_counter

import yappi


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clock", choices=("cpu", "wall"), default="cpu")
    parser.add_argument("--sort", choices=("ttot", "tsub", "ncall"), default="ttot")
    parser.add_argument("--top", type=int, default=15, metavar="N")
    parser.add_argument("--out", type=Path, help="write all function stats in pstats format")
    parser.add_argument("script", type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    if options.top < 1 or not options.script.is_file():
        parser.error("use a positive --top and an existing script file")

    script = options.script.resolve()
    sys.argv = [str(script), *options.args]
    sys.path[:1] = [str(script.parent), str(Path(__file__).resolve().parents[1])]
    yappi.set_clock_type(options.clock)
    start = perf_counter()
    yappi.start()
    try:
        runpy.run_path(str(script), run_name="__main__")
    finally:
        yappi.stop()
        elapsed = perf_counter() - start
        stats = yappi.get_func_stats().sort(options.sort, "desc")
        print(f"Elapsed: {elapsed:.6f} s | Yappi clock: {options.clock}", file=sys.stderr)
        print("   calls    self (s)   total (s)  function", file=sys.stderr)
        for stat in list(stats)[:options.top]:
            print(f"{stat.ncall:8d}  {stat.tsub:10.6f}  {stat.ttot:10.6f}  {stat.full_name}",
                  file=sys.stderr)
        if options.out:
            stats.save(str(options.out), type="pstat")


if __name__ == "__main__":
    main()
