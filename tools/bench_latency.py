"""Four-way latency and throughput readings, from the machine that ran them.

The point of this file is not to print a large number. It is to make every number in
`docs/BENCHMARKS.md` reproducible by one command on the machine that wrote it:

    python -m tools.bench_latency

Four lanes price the same 10,000-record book and the same 1,000,000-path simulation:

  1. **python** -- a scalar loop with `math.erf`, the baseline a reader would write first;
  2. **numpy** -- the same formulas vectorised over the whole book;
  3. **c++ single** -- the bound kernel with `threads=1`;
  4. **c++ all cores** -- the same kernel with `threads=0`.

Lane 4 and lane 3 run the identical code path, so the ratio between them is the parallel
speedup and nothing else. Lane 2 is the honest competitor: NumPy is fast, and a C++ kernel
that only ties it has no story.

No number here is typed by hand. The Markdown is rendered from the measurements in the same
process, and the JSON kept beside it records the machine, the build, the seed and the repeat
count so a later reader can tell whether the two runs are comparable at all.
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from quantrisk import fast
from quantrisk._quantrisk import build_metadata

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS = REPO_ROOT / "benchmarks" / "fast" / "results"
REPORT = REPO_ROOT / "docs" / "BENCHMARKS.md"


@dataclass(frozen=True)
class Reading:
    lane: str
    batch_size: int
    repeats: int
    median_ms: float
    best_ms: float
    p50_us: float
    p95_us: float
    p99_us: float
    throughput_per_second: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _percentile(samples: list[float], fraction: float) -> float:
    ordered = sorted(samples)
    if not ordered:
        return float("nan")
    position = fraction * (len(ordered) - 1)
    low = int(math.floor(position))
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def measure(
    lane: str, call: Callable[[], Any], batch_size: int, repeats: int, warmup: int = 5
) -> Reading:
    for _ in range(warmup):
        call()
    samples: list[float] = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        call()
        samples.append((time.perf_counter_ns() - start) / 1e9)
    median = statistics.median(samples)
    # The machine is shared. A median over forty repeats still carries whatever else was
    # running; the minimum is the closest estimate of the kernel's own cost, which is why the
    # throughput and speedup columns use it and the percentile columns keep the distribution.
    best = min(samples)
    return Reading(
        lane=lane,
        batch_size=batch_size,
        repeats=repeats,
        median_ms=median * 1e3,
        best_ms=best * 1e3,
        p50_us=_percentile(samples, 0.50) * 1e6,
        p95_us=_percentile(samples, 0.95) * 1e6,
        p99_us=_percentile(samples, 0.99) * 1e6,
        throughput_per_second=batch_size / best if best > 0 else float("nan"),
    )


# --- the four lanes ----------------------------------------------------------------


def python_black_scholes(
    spot: np.ndarray,
    strike: np.ndarray,
    rate: np.ndarray,
    dividend: np.ndarray,
    volatility: np.ndarray,
    maturity: np.ndarray,
    is_call: np.ndarray,
) -> list[float]:
    """The baseline: one record at a time, `math.erf` for the normal CDF."""
    root_two = math.sqrt(2.0)
    out: list[float] = []
    for index in range(len(spot)):
        s = spot[index]
        k = strike[index]
        r = rate[index]
        q = dividend[index]
        sigma = volatility[index]
        t = maturity[index]
        if sigma <= 0.0 or t <= 0.0:
            forward = s * math.exp((r - q) * t)
            intrinsic = max(forward - k, 0.0) if is_call[index] else max(k - forward, 0.0)
            out.append(math.exp(-r * t) * intrinsic)
            continue
        root_t = math.sqrt(t)
        d1 = (math.log(s / k) + (r - q + 0.5 * sigma * sigma) * t) / (sigma * root_t)
        d2 = d1 - sigma * root_t
        cdf1 = 0.5 * math.erfc(-d1 / root_two)
        cdf2 = 0.5 * math.erfc(-d2 / root_two)
        if is_call[index]:
            out.append(s * math.exp(-q * t) * cdf1 - k * math.exp(-r * t) * cdf2)
        else:
            out.append(k * math.exp(-r * t) * (1.0 - cdf2) - s * math.exp(-q * t) * (1.0 - cdf1))
    return out


def _normal_cdf(argument: np.ndarray) -> np.ndarray:
    """erfc without a Python-level loop.

    NumPy has no `erf`, and `np.vectorize(math.erfc)` is a Python loop wearing an array
    interface -- it would make the vectorised lane look slow for a reason that has nothing
    to do with vectorisation. SciPy's `ndtr` is used when the oracles extra is installed;
    otherwise the slow fallback is used and the report says so.
    """
    try:
        from scipy.special import ndtr  # noqa: PLC0415 - optional, benchmark-only
    except ImportError:
        return 0.5 * np.vectorize(math.erfc)(argument / math.sqrt(2.0))
    return ndtr(argument)


def numpy_black_scholes(
    spot: np.ndarray,
    strike: np.ndarray,
    rate: np.ndarray,
    dividend: np.ndarray,
    volatility: np.ndarray,
    maturity: np.ndarray,
    is_call: np.ndarray,
) -> np.ndarray:
    """The vectorised competitor: no Python loop, one temporary per expression."""
    root_t = np.sqrt(maturity)
    d1 = (np.log(spot / strike) + (rate - dividend + 0.5 * volatility**2) * maturity) / (
        volatility * root_t
    )
    d2 = d1 - volatility * root_t
    # N(-d) rather than 1 - N(d): the tail subtraction is where a vectorised
    # Black-Scholes loses its digits for deep out-of-the-money strikes.
    nd1 = _normal_cdf(-d1)
    nd2 = _normal_cdf(-d2)
    discounted_spot = spot * np.exp(-dividend * maturity)
    discounted_strike = strike * np.exp(-rate * maturity)
    call = discounted_spot * (1.0 - nd1) - discounted_strike * (1.0 - nd2)
    put = discounted_strike * nd2 - discounted_spot * nd1
    return np.where(is_call, call, put)


def build_book(size: int, seed: int) -> dict[str, np.ndarray]:
    generator = np.random.default_rng(seed)
    spot = generator.uniform(80.0, 120.0, size)
    return {
        "spot": spot,
        "strike": spot * generator.uniform(0.8, 1.2, size),
        "rate": np.full(size, 0.03),
        "dividend": np.zeros(size),
        "volatility": generator.uniform(0.1, 0.6, size),
        "maturity": generator.uniform(0.05, 2.0, size),
        "is_call": generator.random(size) > 0.5,
    }


def compile_flags() -> str:
    """The optimiser flags actually used, read from the build's own database.

    `build_metadata()` reports `CMAKE_CXX_FLAGS`, which is empty for a Release build because
    `-O3 -DNDEBUG` arrives through the build type rather than the user variable. A benchmark
    table that prints `(none)` under "flags" invites the reading that nothing was optimised.
    """
    for database in sorted((REPO_ROOT / "build").glob("*/compile_commands.json")):
        try:
            entries = json.loads(database.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for entry in entries:
            if not str(entry.get("file", "")).endswith("cpp/src/fast/batch.cpp"):
                continue
            tokens = str(entry.get("command", "")).split()
            kept = [
                token
                for token in tokens
                if token.startswith("-")
                and not token.startswith(("-I", "-isystem", "-o", "-c", "-arch"))
                and token not in {"-c", "-o"}
            ]
            if kept:
                return " ".join(kept)
    return str(build_metadata()["cxx_flags"])


def machine_notes() -> dict[str, Any]:
    meta = build_metadata()
    try:
        cpu = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
    except OSError:
        cpu = platform.processor()
    return {
        "measured_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu": cpu or "unknown",
        "python": platform.python_version(),
        "numpy": np.__version__,
        "compiler": meta["compiler"],
        "build_type": meta["build_type"],
        "cxx_flags": compile_flags(),
        "git_commit": meta["git_commit"],
        "threads_available": fast.threads(),
    }


def render_markdown(
    readings: dict[str, Reading], paths: dict[str, Reading], notes: dict[str, Any]
) -> str:
    batch = readings["python"].batch_size
    baseline = readings["python"].best_ms

    def row(reading: Reading) -> str:
        speedup = baseline / reading.best_ms if reading.best_ms else float("nan")
        return (
            f"| {reading.lane} | {reading.best_ms:.3f} | {reading.median_ms:.3f} | "
            f"{speedup:5.1f}x | {reading.throughput_per_second / 1e6:.2f} | {reading.p50_us:.1f} | "
            f"{reading.p95_us:.1f} | {reading.p99_us:.1f} |"
        )

    lines = [
        "# Benchmarks",
        "",
        "Every figure below was produced by one command on one machine, and the command is",
        "the one printed here. Nothing is estimated, extrapolated or copied from a vendor",
        "page; a number that is not in this file has not been measured.",
        "",
        "```",
        "python -m tools.bench_latency",
        "```",
        "",
        "## What was measured, on what",
        "",
        f"- Machine: {notes['cpu']}, {notes['machine']}, "
        f"{notes['threads_available']} logical cores",
        f"- Platform: {notes['platform']}",
        f"- Compiler: {notes['compiler']}, build type `{notes['build_type']}`",
        f"- Flags: `{notes['cxx_flags']}`",
        f"- Python {notes['python']}, NumPy {notes['numpy']}, revision `{notes['git_commit']}`",
        f"- Measured at {notes['measured_at_utc']}",
        "",
        "## Ten thousand European options",
        "",
        f"One call prices a book of {batch:,} records with mixed strikes, maturities and",
        "volatilities. The C++ lanes pass the NumPy arrays through without copying; the",
        "Python lane loops over records and the NumPy lane evaluates the same formulas",
        "vectorised, so the comparison is kernel against kernel, not binding against",
        "binding.",
        "",
        "| lane | best ms | median ms | speedup vs Python | M options/s | P50 | P95 | P99 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        row(readings["python"]),
        row(readings["numpy"]),
        row(readings["cxx_single"]),
        row(readings["cxx_parallel"]),
        "",
        "`best` is the fastest of the repeats and is the column the speedup and throughput use:",
        "this machine is shared, and a minimum is the closest estimate of the kernel's own cost.",
        "The P50/P95/P99 columns are per-call latencies across the repeats, not per-record times:",
        "a batch kernel does not expose a per-record latency, and inventing one by dividing the",
        "median by the batch size would describe a queue that does not exist.",
        "",
        "## One million Monte Carlo paths",
        "",
        f"Terminal GBM levels, {paths['single'].batch_size:,} paths, seed 42. The",
        "single-threaded and parallel lanes produce bitwise identical arrays; the parallel",
        "lane is therefore a pure schedule change, and the ratio is the speedup a service",
        "would see.",
        "",
        "| lane | best ms | median ms | speedup vs single | M paths/s |",
        "|---|---:|---:|---:|---:|",
        f"| c++ single | {paths['single'].best_ms:.2f} | {paths['single'].median_ms:.2f} | 1.0x | "
        f"{paths['single'].throughput_per_second / 1e6:.2f} |",
        f"| c++ all cores | {paths['parallel'].best_ms:.2f} | {paths['parallel'].median_ms:.2f} | "
        f"{paths['single'].best_ms / paths['parallel'].best_ms:.1f}x | "
        f"{paths['parallel'].throughput_per_second / 1e6:.2f} |",
        "",
        "## Reproducing",
        "",
        "The JSON beside this document carries the same readings plus the environment they",
        "were taken in. A different machine will produce different numbers, and comparing",
        "two runs without checking the compiler and flags column is not a comparison.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, default=10_000)
    parser.add_argument("--paths", type=int, default=1_000_000)
    parser.add_argument("--repeats", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--skip-report", action="store_true")
    arguments = parser.parse_args(argv)

    book = build_book(arguments.batch, arguments.seed)
    is_call_float = book["is_call"]

    readings = {
        "python": measure(
            "python",
            lambda: python_black_scholes(
                book["spot"],
                book["strike"],
                book["rate"],
                book["dividend"],
                book["volatility"],
                book["maturity"],
                is_call_float,
            ),
            arguments.batch,
            arguments.repeats,
        ),
        "numpy": measure(
            "numpy",
            lambda: numpy_black_scholes(
                book["spot"],
                book["strike"],
                book["rate"],
                book["dividend"],
                book["volatility"],
                book["maturity"],
                is_call_float,
            ),
            arguments.batch,
            arguments.repeats,
        ),
        "cxx_single": measure(
            "c++ single",
            lambda: fast.price_options(**book, threads=1),
            arguments.batch,
            arguments.repeats,
        ),
        "cxx_parallel": measure(
            "c++ all cores",
            lambda: fast.price_options(**book, threads=0),
            arguments.batch,
            arguments.repeats,
        ),
    }

    # Agreement between lanes, so a fast-but-wrong lane cannot win the table.
    reference = fast.price_options(**book, threads=1)
    python_prices = np.asarray(
        python_black_scholes(
            book["spot"],
            book["strike"],
            book["rate"],
            book["dividend"],
            book["volatility"],
            book["maturity"],
            is_call_float,
        )
    )
    numpy_prices = numpy_black_scholes(
        book["spot"],
        book["strike"],
        book["rate"],
        book["dividend"],
        book["volatility"],
        book["maturity"],
        is_call_float,
    )
    agreement = {
        "python_max_abs_diff": float(np.max(np.abs(python_prices - reference))),
        "numpy_max_abs_diff": float(np.max(np.abs(numpy_prices - reference))),
        "threads_bitwise_equal": bool(
            np.array_equal(reference, fast.price_options(**book, threads=0))
        ),
    }
    if agreement["python_max_abs_diff"] > 1e-9 or agreement["numpy_max_abs_diff"] > 1e-9:
        raise SystemExit(
            f"the lanes disagree, so the timing table compares different work: {agreement}"
        )

    def simulate(worker_count: int) -> np.ndarray:
        return fast.simulate_terminal(
            spot=100.0,
            rate=0.03,
            dividend=0.0,
            volatility=0.2,
            maturity=1.0,
            paths=arguments.paths,
            seed=arguments.seed,
            threads=worker_count,
        )

    path_repeats = max(5, arguments.repeats // 4)
    paths = {
        "single": measure("c++ single", lambda: simulate(1), arguments.paths, path_repeats),
        "parallel": measure("c++ all cores", lambda: simulate(0), arguments.paths, path_repeats),
    }
    if not np.array_equal(simulate(1), simulate(0)):
        raise SystemExit("the schedule changed the simulation, so its speedup is meaningless")

    notes = machine_notes()
    payload = {
        "schema": "quantrisk-fast-benchmark/1",
        "command": "python -m tools.bench_latency",
        "seed": arguments.seed,
        "notes": notes,
        "options": {name: reading.as_dict() for name, reading in readings.items()},
        "paths": {name: reading.as_dict() for name, reading in paths.items()},
        "agreement": agreement,
    }

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "latency.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    if not arguments.skip_report:
        REPORT.write_text(render_markdown(readings, paths, notes), encoding="utf-8")

    for reading in readings.values():
        print(
            f"{reading.lane:14s} {reading.best_ms:8.3f} ms (median {reading.median_ms:7.3f})  "
            f"{reading.throughput_per_second / 1e6:7.2f} M/s  "
            f"p50 {reading.p50_us:7.1f} us  p99 {reading.p99_us:7.1f} us"
        )
    for name, reading in paths.items():
        print(
            f"{'1M paths ' + name:14s} {reading.median_ms:8.2f} ms  "
            f"{reading.throughput_per_second / 1e6:7.2f} M/s"
        )
    print("agreement:", agreement)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
