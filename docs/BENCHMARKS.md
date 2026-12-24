# Benchmarks

Every figure below was produced by one command on one machine, and the command is
the one printed here. Nothing is estimated, extrapolated or copied from a vendor
page; a number that is not in this file has not been measured.

```
python -m tools.bench_latency
```

## What was measured, on what

- Machine: Apple M5, arm64, 10 logical cores
- Platform: macOS-27.2.1-arm64-arm-64bit
- Compiler: AppleClang 21.0.0.21000401, build type `Release`
- Flags: `-O3 -DNDEBUG -std=c++20 -fPIC -Wall -Wextra -Wpedantic`
- Python 3.12.14, NumPy 2.5.3, revision `57ef4f6fba63`
- Measured at 2026-12-06T08:31:00+00:00

## Ten thousand European options

One call prices a book of 10,000 records with mixed strikes, maturities and
volatilities. The C++ lanes pass the NumPy arrays through without copying; the
Python lane loops over records and the NumPy lane evaluates the same formulas
vectorised, so the comparison is kernel against kernel, not binding against
binding.

| lane | best ms | median ms | speedup vs Python | M options/s | P50 | P95 | P99 |
|---|---:|---:|---:|---:|---:|---:|---:|
| python | 6.484 | 6.580 |   1.0x | 1.54 | 6580.3 | 6717.8 | 6720.6 |
| numpy | 0.222 | 0.226 |  29.1x | 44.94 | 225.8 | 235.9 | 247.1 |
| c++ single | 0.278 | 0.281 |  23.3x | 35.94 | 281.0 | 293.2 | 307.4 |
| c++ all cores | 0.084 | 0.090 |  77.0x | 118.69 | 90.4 | 95.4 | 97.2 |

`best` is the fastest of the repeats and is the column the speedup and throughput use:
this machine is shared, and a minimum is the closest estimate of the kernel's own cost.
The P50/P95/P99 columns are per-call latencies across the repeats, not per-record times:
a batch kernel does not expose a per-record latency, and inventing one by dividing the
median by the batch size would describe a queue that does not exist.

## One million Monte Carlo paths

Terminal GBM levels, 1,000,000 paths, seed 42. The
single-threaded and parallel lanes produce bitwise identical arrays; the parallel
lane is therefore a pure schedule change, and the ratio is the speedup a service
would see.

| lane | best ms | median ms | speedup vs single | M paths/s |
|---|---:|---:|---:|---:|
| c++ single | 17.90 | 18.06 | 1.0x | 55.88 |
| c++ all cores | 3.43 | 3.59 | 5.2x | 291.95 |

## Reproducing

The JSON beside this document carries the same readings plus the environment they
were taken in. A different machine will produce different numbers, and comparing
two runs without checking the compiler and flags column is not a comparison.


---

📡 free trading signals — daily picks → [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
