# Profiling PyGDO

Install the development requirements (`pip install -r requirements-dev.txt`)
to enable Yappi profiling. Normal Core installations do not require Yappi.

Use a local script to find out **where one operation spends time**, a web worker to examine a running request path, or the test runner to see which functions dominate a test run. Run examples from the repository root using the Python environment in which PyGDO and its requirements are installed.

## Repeat a PyGDO message as a named user

The default configuration is `protected/config.toml` (live). For methods with side effects or for guest creation on a test database, select `--config=protected/config_test.toml`; paths are relative to the checkout root. Use an existing `NAME{web}` in the selected database, or pass `ghost`, `None`, or `''` for anonymous access without a persistent session. All three aliases are logged as `ghost`. Pass `guest` to create one authenticated `Perf_<number>` guest and session in the selected database, reused for all iterations in that run. The log records the actual nickname and compares runs by the `guest` identity. The wrapper executes each iteration through `Message.execute()` with normal method permissions and message hooks, then captures the rendered reply without sending it through a connector. The command really executes: use disposable data for methods with side effects. Avoid credentials in arguments, which can appear in shell history and process listings. Recognized credential parameters are withheld from the log and excluded from comparisons.

```sh
./gdo_performance.sh --count=500 ghost 'shop.product.miraconnect.html'
./gdo_performance.sh --config=protected/config_test.toml ghost '.core.echo.text.Hello%20Giz.json?_lang=en'
```

The command uses the dotted syntax `module.method.[arguments.]renderer` with an optional leading `.`. `msg` is accepted as an alias for `core.echo`'s `text` parameter. The suffix only selects the renderer: `.html`, `.txt`, and `.json` all use the same message path. The runner does not start WSGI or take HTTP POST bodies. Use the existing [HTTP benchmarks](./99_BENCHMARKS.md) for web-server and HTTP timings.

The default is 500 measured messages. Initialization is outside the timer; there is no extra method invocation for warm-up. Yappi records per-function CPU statistics while the runner measures wall time for each message, including parsing, execution, rendering, and session save.

Use `--cc=1` to clear PyGDO's configured caches and then measure exactly one method execution, regardless of `--count`. Clearing runs outside the timer and Yappi; the normal cache-clear hooks run, but the asset version is not bumped. Cold-cache results are compared only with other cold-cache runs. This clears the configured Redis database and file cache too, if in use. Prefer an isolated config with its own Redis database and cache directory: other processes can still have warm local caches or repopulate a shared cache before the measurement.

Each successful run saves its Yappi function table to `<dir.logs>/performance/YYYYMMDD_HHMMSS.yappi.log`. Same-second runs get a numbered suffix rather than overwriting a report. The benchmark history record includes the report filename. Terminal output shows only the run comparison, with the measured module's commit hash on each row.

Successful batches append one JSON record to `<dir.logs>/performance/YYYYMMDD_performance.log`, including the time, user, exact command, count, module, Git commit, and total, mean, median, minimum and maximum wall time in nanoseconds. The commit identifies HEAD, not uncommitted changes. All daily files in that directory are searched for the exact command, user, resolved config, and profiler mode. The report marks the fastest run green on a terminal. Other rows show how far behind it they are (negative); a new fastest run shows the time saved over the previous best (positive). The JSON timing deltas retain their original sign convention (positive means slower). Comparisons use mean time per message, so different counts remain comparable.

## Profile one operation

Save the following as `/tmp/probe_names.py`. It exercises the actual PyGDO method on the same object repeatedly, a useful starting point for investigating the name cache.

```python
import sys
from gdo.base.Method import Method

class Probe(Method):
    pass

# This probe only uses class metadata and needs no request environment.
probe = object.__new__(Probe)
for _ in range(int(sys.argv[1])):
    probe.get_fqn()
```

```sh
python3 bin/gdo_profile.py --clock cpu --top 15 --out /tmp/names.pstats /tmp/probe_names.py 100000
python3 -m pstats /tmp/names.pstats
```

At the pstats prompt enter `sort cumulative`, then `stats 15`. The helper prints elapsed wall time and its table to stderr. Script arguments follow the script name. The optional output file contains the full profile and is overwritten on reuse. Each invocation starts a fresh process. Imports and script startup are included.

| Question | Setting or column |
| --- | --- |
| Which call paths account for the most CPU time, including callees? | Default CPU clock and `--sort ttot` |
| Which function bodies do the work themselves? | `--sort tsub` (self time) |
| Which functions run most often? | `--sort ncall` |
| Where does waiting contribute to elapsed time? | `--clock wall` |

Cumulative times overlap across callers and callees. A cached call can return without entering the Python function body. To compare implementations, use the same workload, input and interpreter on both revisions. Measure repeated calls on one instance separately from calls on freshly created instances. For small differences, time repeated runs without the profiler as well. A single profiled run cannot establish a cache speedup.

## Inspect a development web worker

Both [WSGI](../index_wsgi.py) and [ASGI](../index_asgi.py) contain profiling hooks. Enable the relevant debug option in the development installation, restart its worker, then exercise the route. Append `?__yappi=1` to a request (or `&__yappi=1` if it already has a query string). Allow the response to finish and inspect the corresponding file under the installation root.

| Debug option set to 1 | Output | Contents |
| --- | --- | --- |
| `debug.profiler` | `temp/yappi.log` | Yappi function calls, self and inclusive time |
| `debug.memory` | `temp/yappi_mem.log` | Snapshot of tracked Python allocations |
| `debug.imports` | `temp/yappi_imports.log` | Output of PyGDO's import tracker |

The query requests a dump. Collection starts during worker initialization when the corresponding option is enabled. Yappi statistics accumulate in that worker and dumps are appended to the file. Other requests in the same process can appear, and several workers can write to the same path. For a reproducible capture, use one isolated development worker and a known workload. WSGI explicitly orders its function table by call count. A frequently called function can still use very little time. If no output appears, check the running entry point for the debug hooks and verify that its process can write to `temp/`.

## Profile tests or benchmark a service

In a **dedicated test installation**, `bash gdo_test.sh` runs [gdotestall.py](../gdotestall.py), including module installation. It writes cProfile statistics to `temp/profiler.dump.txt`. Despite the suffix this is a binary pstats file. Open it with `python3 -m pstats temp/profiler.dump.txt`.

For HTTP throughput and response-time comparisons, see [Benchmarks](./99_BENCHMARKS.md) and [gdo_benchmark.sh](../gdo_benchmark.sh). Record the revision, input, concurrency, clock, and whether caches were warm so someone else can repeat the comparison.
