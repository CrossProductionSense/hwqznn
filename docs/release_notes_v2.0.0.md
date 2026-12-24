# Release notes — v2.0.0

**Date:** 2026-12-07 · **Tag:** `v2.0.0` · **Previous:** `v1.9.0`

The 2.0.0 content was pushed on 2026-12-06. The tag was re-cut on 2026-12-07 to name the
commit whose CI passed: the first cut named a commit whose macOS lane failed to compile
because that runner's libc++ has no `std::jthread`. The fix and the collection fix are
commits `94407cf` and `8777189`; nothing in the engine's results changed between them.

This release adds a streaming C++20 risk engine on top of the unchanged 1.9.0 numerical
surface. It is additive: the pricers, the lattice, the estimators, the portfolio solvers and
their evidence are the same code and the same committed numbers. Four new namespaces reach
the new layer — `quantrisk.fast`, `quantrisk.vol`, `quantrisk.riskengine` and
`quantrisk.service`.

## What shipped

**Batch kernel (`quantrisk::fast`).** A structure-of-arrays view over contiguous float64
columns, priced by the existing scalar formulas through `detail::*_prevalidated` entry
points. Validation stays at the public boundary; the batch kernel checks each record once
and never holds a second copy of a formula. Work is cut into fixed blocks of 256 options or
65,536 paths and claimed by a `std::jthread` pool; stochastic blocks are seeded from
`(seed, block)` and partial sums are reduced in block order. One thread and eight produce
bitwise identical arrays, asserted with `memcmp` rather than a tolerance.

**Heston analytics.** The characteristic-function price is a Gil-Pelaez inversion on the
little-trap branch, checked against the closed form to 1e-10. A Lewis single-integral
implementation was written first and rejected by its own test: against the Black-Scholes
characteristic function it disagreed in the third digit, which is what a wrong phase
convention looks like. The rejected route is recorded rather than quietly forgotten.

**Surface and calibration.** A real Nasdaq delayed SPY chain from 2026-12-05 is frozen with
SHA-256 provenance: 1,266 two-sided quotes across seven listed expiries (9–26 days). The
forward is implied by put-call parity with the slope held at one; the unconstrained slope
implies a negative rate at every tenor, which is delayed-quote bias and is reported as a
diagnostic rather than used. Heston is fitted by Levenberg-Marquardt to 63 out-of-the-money
quotes with theta anchored to the longest tenor's at-the-money variance.

**Risk engine.** Full revaluation of every leg for every scenario — no delta-gamma proxy
whose error nobody measures. Historical and Monte Carlo VaR/ES, three stress scenarios,
Kupiec POF and Christoffersen independence in closed form, and a distribution-free conformal
upper bound with the finite-sample rank. The three-state verdict names the test that caused
it.

**Streaming service.** FastAPI over a 500 ms replay of real SPY sessions, `/ws/risk`,
`/api/v1/{price,portfolio/risk,vol-surface,stress-test}` and a dark terminal panel with no
CDN dependency. The framework is deliberately outside `pyproject.toml`: the dependency
ceiling stays at nine names and zero additions, and `quantrisk.service` imports FastAPI
lazily. A multi-stage image and compose file build the wheel from the C++ source; a
container run verified `/health`, all four REST routes, the WebSocket frame stream and the
rendered panel. The replay rewinds at the end of the tape instead of compounding its last
session — a defect that container run found and this release fixes.

## Measured, not estimated

Apple M5, 10 cores, AppleClang 21, `-O3 -DNDEBUG`. Throughput and speedup use the best of 40
repeats; the full table including median and P50/P95/P99 is in
[`docs/BENCHMARKS.md`](BENCHMARKS.md).

| lane | 10,000 options | vs Python | M options/s |
|---|---:|---:|---:|
| pure Python loop | 6.484 ms | 1.0× | 1.54 |
| NumPy vectorised | 0.222 ms | 29.1× | 44.9 |
| C++20, one thread | 0.278 ms | 23.3× | 35.9 |
| C++20, all cores | **0.084 ms** | **77.0×** | **118.7** |

1,000,000 paths: 17.90 ms on one thread, 3.43 ms on all cores, bitwise identical arrays.

Calibration: RMSE **0.4312 volatility points**, max error 1.04 points, 63 quotes, condition
number 4.3e4, kappa at its lower bound. A nine-to-twenty-six-day window does not identify
mean reversion; the fit says so instead of printing a plausible-looking number.

Sample book ($1.43m): VaR95 $38,551, ES95 $56,432, VaR99 $59,822; the 2020 liquidity shock
reprices it by −$1,620,539. Walk-forward backtest: 13 exceptions in 250 sessions (5.2%
against a 5.0% nominal), Kupiec p = 0.885, Christoffersen p = 0.371 → `NORMAL`.

## What did not change

The dependency ceiling is nine names with zero additions. Existing numerical results, their
artifacts and their provenance are unchanged except for three artifacts whose guard binds
the recorded package version to the running one (`fourth_order_crossing_map`,
`restrike_gamma_map`, `real_data_risk_study`); each was re-run, and with environment,
timestamps and duplicated oracle versions removed the new bytes compare equal to the old.
The report was rebuilt after the prose settled, and the manifest was re-frozen in its own
commit so it describes a revision that exists.

## Gate state at the tag

pytest **624 passed**; C++ **215 cases / 565,398 assertions**; plant census **208/208**;
ceilings **14 ok / 1 skip / 0 violation** (the skip is the installed-surface lane, which
needs a wheel in a clean environment); evidence manifest intact; site drift PASS; ruff,
mypy and clang-format clean.


---

📡 free trading signals — daily picks → [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
