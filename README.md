> 🚀 **free trading signals — daily picks** — [start here](https://194-242-56-10.sslip.io/m/gh)

# QuantRisk++

> **Sub-Millisecond C++20 Risk Circuit Breaker & Anti-Overfitting Engine for Quant Systems and AI Trading Agents.**

QuantRisk++ is a standalone open-source platform rather than a plugin. It includes a native Python SDK, a REST/WebSocket risk service, and a live Web terminal. Attach it to TradingAgents, ai-hedge-fund, NautilusTrader, or Backtrader ahead of the order router, and the same C++20 kernel that prices the book also determines whether an order may exist.

![Shock replay: an unprotected leveraged short-volatility account is wiped out in March 2020; the same strategy under the QuantRisk++ breaker survives the 2020 crash and the 2022 bear market.](docs/assets/shock_survival.svg)

**This chart is a measurement, not a storyboard.** Both arms replay the same frozen sessions: S&P 500 index levels from FRED SP500 and implied volatility from FRED VIXCLS, from 2018-12-03 to 2023-12-29, with no interpolated values. One arm holds a six-times-notional short put with no guard and is wiped out; the other consults the guard every session and survives.

| No guard | Guarded by QuantRisk++ | Source |
|---|---|---|
| **100% max drawdown, account wiped** | **20.8% max drawdown, final equity $1,153,866** | [`shock_survival.json`](benchmarks/shock_survival/results/shock_survival.json) |
| 9 VaR99 breaches | 57 VaR99 breaches, 1,026 size reductions | [`shock_survival.json`](benchmarks/shock_survival/results/shock_survival.json) |
| — | **130 µs median guard compute** (p95 133 µs, 600 checks) | same artifact, `latency` block |
| Pure Python 6.484 ms / 10,000 options | C++20 all cores 0.084 ms — **77.0×** | full table below |

Guard compute time is measured from a parsed order through C++ revaluation, historical VaR99/ES95, and the full stress set; HTTP framing is excluded and explicitly identified as excluded. Each arm's `*_compute_microseconds` fields contain the replay's per-session timings, including operating-system pauses.

```python
from quantrisk.client import QuantRiskGuardClient

guard = QuantRiskGuardClient("http://localhost:8000")
book = {"spot": 728.14, "legs": [{"kind": "spot", "quantity": 400}]}
d = guard.check({"kind": "spot", "quantity": 100}, book=book, equity=1_500_000)
print(d["decision"], d["compute_microseconds"], "µs")
```

```bash
docker compose -f deploy/docker-compose.yml up --build     # then open http://localhost:8000
```

In the terminal, open **Shock replay** to see both equity paths across the crisis windows, or open **Code audit** to paste a strategy and view its look-ahead and leakage findings with line numbers. To reproduce the chart, run `uv run python benchmarks/shock_survival_bench.py`.

### Three independent engines behind the demo

1. **Anti-Fake-Alpha** — `StrategyAuditor` parses arbitrary Python strategy source and reports the line for a negative shift, a centred window, a backward fill, a whole-sample scaler/imputer, or a selector fitted before the split. `OverfitTester` computes PSR, Bailey–López de Prado DSR, and Benjamini–Hochberg FDR across the trial family, then returns `OVERFIT_REJECTED` or `PASS` with the full statistics.
2. **Pre-trade circuit breaker** — `POST /api/v1/pretrade/check` prices the standing book and proposed order through the C++20 batch kernel, then returns `APPROVED`, `REDUCE_SIZE` with the largest size that fits, or `CIRCUIT_BREAKER_TRIPPED` when the book itself is outside its mandate. `POST /api/v1/strategy/audit` exposes the auditor through the same service.
3. **Adapters** — `examples/adapters/{tradingagents_hook,backtrader_risk_guard,generic_llm_trader}.py`
   turn that decision into a re-prompt, a reduced Backtrader size, or a tool result an LLM agent
   must consume. None imports a trading framework at module scope.

Every number on this platform is produced by a committed script over a frozen, hashed input;
the dependency ceilings are unchanged and the C++ and Python gates still run in full.


> A reproducible C++/Python engine for stochastic pricing, Monte Carlo simulation,
> portfolio risk, optimization and stress testing — with a streaming C++20 risk service
> on top of a real option chain.

## The 2.0 layer: a risk micro-engine you can start in one command

```bash
docker compose -f deploy/docker-compose.yml up --build     # then open http://localhost:8000
```

A 500 ms replay of real SPY sessions through a C++20 revaluation kernel: book P&L against a
trailing 95% VaR band, live Greeks, the calibrated implied-volatility smile, and the two
model-failure tests that decide whether the risk number is still trustworthy.

```
  browser ── WebSocket ──▶  FastAPI (500 ms frames)
                                │
                                ▼
                        Replay tape (real daily closes, frozen)
                                │
                                ▼
                     riskengine ──▶ quantrisk.fast ──▶ C++20 kernel
                        │              (SoA, fixed-block schedule, zero-copy NumPy)
                        ├──▶ Kupiec POF + Christoffersen independence (closed form)
                        └──▶ conformal 95% upper bound (finite-sample rank)

  data/market  ──▶ chain loader ──▶ put-call parity forward ──▶ IV surface
                                                                     │
                                                                     ▼
                                                        Heston calibration (LM)
```

**Measured, not estimated** — `python -m tools.bench_latency`, Apple M5 (10 cores),
AppleClang 21, `-O3 -DNDEBUG`, full table with P50/P95/P99 in
[`docs/BENCHMARKS.md`](docs/BENCHMARKS.md):

| lane | 10,000 options (best of 40) | vs Python | throughput |
|---|---:|---:|---:|
| pure Python loop | 6.484 ms | 1.0x | 1.54 M/s |
| NumPy vectorised | 0.222 ms | 29.1x | 44.9 M/s |
| C++20, one thread | 0.278 ms | 23.3x | 35.9 M/s |
| C++20, all cores | **0.084 ms** | **77.0x** | **118.7 M/s** |

1,000,000 Monte Carlo paths: 17.90 ms on one thread, **3.43 ms on all cores** — a 5.2x
speedup — and the two arrays are bitwise identical: the schedule cannot change the answer.

**Real data, frozen.** SPY option chain and daily closes pulled from Nasdaq's public delayed
endpoints on 2026-12-05, cleaned by `python -m tools.fetch_market_data`, committed to
`data/market/` with SHA-256 provenance sidecars. 1,266 two-sided quotes across 7 listed expiries (9–26 days).
The parity regression that would give a discount factor is *reported and rejected*: its slope
implies a negative rate at every tenor, which is delayed-quote bias, not a market fact.

**Calibration.** Heston fitted to 63 out-of-the-money quotes: **RMSE 0.43 volatility
points**, max error 1.04 points, in 2.0 s. The fit records what it could not identify —
θ anchored to the longest tenor's ATM variance, κ at its lower bound, Jacobian condition
number 4.3e4. A short-dated window does not identify mean reversion, and the report says so
instead of printing a pretty number.

**Risk, on the sample book** (a short-volatility SPY carry, $1.43m notional): 95% VaR
**$38,551**, 95% ES **$56,432**, 99% VaR **$59,822**; the 2020 liquidity shock reprices the
book **−$1,620,539**. Walk-forward backtest over 250 sessions: 13 exceptions (5.2% against a
5.0% nominal), Kupiec p = 0.885, Christoffersen p = 0.371 → `NORMAL`.

> **Screenshot slot.** The dashboard is `python/quantrisk/service/static/index.html`; run the
> compose command above and capture `http://localhost:8000`:
>
> ```
> [ live terminal: header state badge · P&L vs VaR band · Greeks · IV smile · event log ]
> ```

## Navigate this technical repository

- **Understand the models:** [Mathematical specification](docs/mathematical_specification.md) and [Architecture](docs/architecture.md)
- **Check numerical claims:** [Validation](#validation), [Benchmark](#benchmark), and [Reproducibility](#reproducibility)
- **Assess boundaries:** [Limitations](docs/limitations.md) · [Contribution guide](CONTRIBUTING.md)
- Treat any benchmark number as environment- and version-specific; follow the linked evidence rather than interpreting it as a universal performance guarantee.

## What QuantRisk++ is

A numerical core for quantitative finance, written from scratch in C++20 and exposed to
Python, where the interesting claim is not how many models it contains but that every
number in it can be traced back to the script that produced it.

It holds twelve things: a Black-Scholes-Merton pricer, analytic and finite-difference
Greeks, a Cox-Ross-Rubinstein lattice, a Monte Carlo framework with antithetic and
control-variate estimators, Asian and barrier payoffs, a Heston simulation, three VaR/ES
estimators with bootstrap intervals, Kupiec and Christoffersen coverage tests, three
covariance estimators, six portfolio solvers, a scenario and stress layer with attribution,
and an optional public-data layer that never touches the core.

The eight results worth reading are in [`docs/findings.md`](docs/findings.md).

It is not a trading system, not a market-data product, and not a forecast. It ships no
expected-return model, makes no recommendation, and places no order. The market data it does
carry is a **frozen, delayed snapshot** committed to `data/market/` with a digest — the
2.0 layer replays those sessions; it never streams a live feed and never trades.
Total monetary cost of building and validating it: $0.

## Why it exists

QuantLib, PyPortfolioOpt and SciPy already price options and solve portfolios well. What
they do not do is show their work: a library returns a number, and the question "how do you
know that is right, and where does it stop being right?" has no answer inside the library.

This project is an exercise in answering that question for a small surface area, and the
answer turned out to be more interesting than the models. Building it meant finding, and
writing down, the specific ways a plausible number goes wrong:

- A benchmark that agreed with PyPortfolioOpt to 5e-6 until it was noticed the comparison
  was measuring `clean_weights()`, which *rounds* to five decimals — so both sides were
  agreeing about rounding, not about optimisation. Against the raw weights the real
  agreement is 4.5e-9.
- A documentation line claiming the sample and Ledoit-Wolf estimators matched scikit-learn
  to 2e-15. scikit-learn's `EmpiricalCovariance` divides by `T`, not `T-1`, so the honest
  gap was 6.1e-6; against `numpy.cov(ddof=1)` it is 7.2e-16.
- A stress engine that allocated exactly zero risk to a position holding only a vega block
  (sensitivity to volatility, with no equity delta), because the beta vector was sized from
  the delta block and so came out empty. The Euler attribution still summed to a number and
  reported a residual of −21,451 against a 355k VaR. Nothing raised an error; the identity
  check did.
- A Monte Carlo path payoff that appeared to have a 100% linearisation error, which would have
  been an engine bug if it were real. It was not: a bound `std::vector` member returns a copy
  to Python, so `exposures.delta[0] = x` edits a temporary that is immediately discarded, and
  the exposure never reached the engine at all.

Each of those was caught by a check, not by reading the code. That is the argument for the
project: correctness in numerical finance is a property of your instrumentation, and the
instrumentation is the hard part.

## 30-second example

```python
import quantrisk

quantrisk.version()  # '2.0.0'
quantrisk.normal_cdf(0.0)  # 0.5

rng = quantrisk.Rng(seed=42)
rng.uniform01()  # 0.755155532954539   — reproducible, same seed, every run
rng.standard_normal()  # 1.3010803566749882
```

The research API is keyword-argument shaped, and every method delegates to the C++ core:

```python
from quantrisk import BlackScholes, MonteCarloEngine

model = BlackScholes(spot=100, strike=100, rate=0.04, vol=0.20, maturity=1.0)
model.call_price()  # 9.925053717274434
model.greeks().delta  # 0.6179114221889526

engine = MonteCarloEngine(seed=42)
result = engine.price_european_call(
    spot=100, strike=100, rate=0.04, vol=0.20, maturity=1.0, paths=200_000
)
result.price  # 9.990522972178022
result.standard_error  # 0.03372491930330562   — the analytic value is 1.94 SE away
```

The trailing digits of `call_price()` are the last place a library, not this project, decides:
`log`, `exp` and the normal CDF come from the platform's `libm`, so Linux/glibc prints
`9.925053717274437` where macOS/AppleClang prints `9.925053717274434`. That is 1.7 ULP — about
1e-14, and far below any tolerance that matters in finance. The test that guards this example
compares against the README in units of the last place rather than demanding bit equality, so
the documentation cannot silently pin itself to one vendor's math library.

```bash
quantrisk validate    # 7 identity checks against the installed build
quantrisk benchmark   # timings measured on this machine, now
quantrisk demo        # the examples above, run end to end
quantrisk run --list  # every registered study, the extra it needs, and its artifact
```

## Mathematical scope

The models, their assumptions and their measure are specified in
[`docs/mathematical_specification.md`](docs/mathematical_specification.md) and summarised per
subsystem in [`docs/model_cards/`](docs/model_cards/).

| Area | What is implemented | Measure |
|---|---|---|
| Pricing | Black-Scholes-Merton with continuous dividend yield; CRR lattice, European and American; geometric and arithmetic Asians; up-and-out / down-and-out barriers with Broadie-Glasserman-Kou continuity correction | risk-neutral |
| Simulation | GBM (exact log-normal transition), antithetic pairs, control variate with in-sample fitted beta; Heston with full-truncation Euler | risk-neutral by default, physical measure as a separate explicit call |
| Market risk | historical, Gaussian and Monte Carlo VaR and ES; iid and moving-block bootstrap intervals; Kupiec POF, Christoffersen independence and conditional coverage | physical, over a stated horizon |
| Portfolio | sample, EWMA-about-zero (RiskMetrics) and Ledoit-Wolf 2004 covariance; minimum variance, efficient frontier, max-Sharpe, equal-risk-contribution, Rockafellar-Uryasev CVaR | single period, long-only, fully invested |
| Stress | factor shocks in relative and absolute units, deformed covariances, delta-gamma P&L map, Euler attribution, level/dispersion VaR decomposition | either, declared per scenario |

The risk-neutral / physical separation is enforced in the code, not just the docs: pricing
and risk use different entry points, and `terminal_prices_physical` is a distinct function
precisely so a backtest cannot accidentally price under the simulation measure.

## Validation

Three levels, defined in [`docs/validation_protocol.md`](docs/validation_protocol.md):

* **Level 1 — analytical.** Put-call parity, `T→0` and `σ→0` limits, `u·d = 1`, the
  no-early-exercise theorem, the Euler attribution identity.
* **Level 2 — independent oracles, run live.** QuantLib 1.43, SciPy 1.18.1, scikit-learn
  1.9.1, NumPy 2.5.3, PyPortfolioOpt 1.6.0, cvxpy 1.9.3. No oracle output is ever pasted
  into a test as an expected value.
* **Level 3 — statistical.** Convergence rates fitted on log-log axes with standard errors;
  coverage against exact binomial bands; backtest size and power over thousands of
  replications on synthetic data whose truth is known.

[`docs/validation_matrix.md`](docs/validation_matrix.md) is the full table — twenty-six rows over
those twelve components: method, oracle, the bound the test asserts, the error actually measured,
and the artifact.
The four that carry a first reading:

| Component | Bound asserted | Worst measured |
|---|---|---|
| Black-Scholes vs QuantLib, 2,464 price comparisons | 1.0e-10 rel | 3.46e-11 rel, 1.49e-13 abs |
| CRR convergence order | slope −1 | −0.99405 ± 0.00313 (1.90 SE) |
| Monte Carlo z, pooled over 160 runs (`benchmarks/quantlib/results/monte_carlo_validation.json`) | mean 0, std 1 | mean ≤ 0.05, std 0.92–1.01 |
| Six solvers vs cvxpy + PyPortfolioOpt, 75 problems | per-problem 1e-11 to 1e-5 | objective 4.48e-9, bound violation exactly 0 |

Four rows in the full matrix are the ones to interrogate, because they are where a weaker project
would have stopped. Each is named by the row it interrogates.

- **Row 6, the Heston comparison,** reaches 4.5e-3 relative, and that number is *our discretisation
  bias plus the oracle's own integration tolerance* — recorded as `partially validated` rather than
  rounded into a pass.
- **Row 9b, the bootstrap interval coverage,** is 0.693 against a nominal 0.900 on clustered data,
  which is a real failure of the method and not of the implementation; it is published as the finding.
- **Row 13, the real-data arm,** has **no oracle at all** — a sample carries no independent truth to
  check against, so it reports realised violation rates with exact binomial intervals and is labelled
  `validated (L1 only)` rather than being quietly promoted into the oracle-validated block.
- **Row 15 is the other kind of weakness:** the bound on the stress map's truncation error is
  `validated (L1 only)` too, because a Taylor remainder has no second implementation to compare
  against — it is checked by trapping the coefficient between the extremes of a function along the
  path, and independently against a finite difference of the order below.

## Benchmark

`uv run python -m tools.run_benchmark_suite` runs all nineteen members — four correctness
benchmarks, fourteen statistical experiments, one performance benchmark, and writes JSON, CSV, Markdown and a figure under
`benchmarks/suite/results/`. No wall-clock is quoted here on purpose: `wall_seconds` is in
the artifact, from the run that produced it.

The runner holds no number of its own. It executes each member's script, reads the headline
figures out of the JSON that script writes, by key path, and aborts if a path has moved. The
figure is drawn from those same extracted metrics rather than a second pass over the CSVs, so
the plot and the table cannot disagree.

The performance result is deliberately unflattering. On 200,000 terminal-only paths, one
normal per path:

- **≈8–10× a pure Python loop** — `7.89×` in the artifact now in the tree (35.1M vs 4.5M paths/s),
  and `7.77×`–`10.31×` across the performance artifacts this repository has committed; the same
  binary has run at 21.1M paths/s under load and 46.4M quiet, and
- **`0.438×` vectorised NumPy in that same artifact** — its committed range is `0.42×`–`0.51×`,
  so the C++ core is *slower* than a NumPy `standard_normal` draw for this workload, on every
  one of those runs.

Both are in the artifact, and the second is the honest one: this benchmark exercises exactly
the case a vectorised generator is built for. The core's advantage is per-path state (running
maxima and averages for barrier and Asian payoffs) and `O(paths)` memory instead of
`O(paths × steps)`, neither of which the benchmark measures. The spread is wide because these are
measurements of a machine, not of the model: the NumPy baseline itself ranged from 110M to 70M
paths/s, so any ratio against it inherits that movement rather than measuring the core.
`docs/reproducibility.md` gives the command that recomputes the range from the committed history,
and the first figure above is checked against the artifact by `tests/python/test_artifact_metadata.py`
— re-run the benchmark and that paragraph goes red until it agrees. The ordering is the reproducible
finding and the digits are not. No single speedup figure here should be read as a constant.

## Architecture

```
cpp/       C++20 static library, namespace quantrisk, Eigen, Catch2
bindings/  pybind11 module `_quantrisk` with eight submodules
python/    quantrisk — facades, shims and the CLI; no formula is reimplemented here
```

Every number-producing routine lives in C++ and reaches Python through the bindings. The
Python layer is tested for this rather than trusted: a test asserts that each re-exported
callable's `__module__` is the extension, and an AST walk rejects any arithmetic, comparison
or loop in a shim module. A test that was originally "this module is not a `.py` file" — which
Phase 9's design made false — was replaced by that stronger structural check, not deleted.

Details in [`docs/architecture.md`](docs/architecture.md); the frozen public surface per phase
in [`docs/project_scope.md`](docs/project_scope.md) §10.

## Experiments

Fourteen experiments, each answering one question with a distribution rather than a point. Each
writes its own JSON, CSV and figures, and each reports its own caveats in the artifact.

| Experiment | Finding |
|---|---|
| `pricing_validation` | CRR converges at the theoretical first order: slope −0.994 ± 0.003 against −1. |
| `monte_carlo_convergence` | Error decays at `O(1/√N)` (fitted −0.614 ± 0.089 against −0.5) and 12/12 confidence intervals land inside the exact binomial band. |
| `variance_reduction` | Antithetic and control-variate gains measured *out of sample*: MSE ratios 1.12× to 40.5× over 40 seeds, so the in-sample `beta` fit cannot flatter the result. |
| `var_backtesting` | Kupiec rejects at 5.05% under a correct model and 12.0% on clustered data, where the independence test rejects 55.4% — the discriminator works, and the unconditional test's blindness is quantified. |
| `portfolio_optimization` | Estimating the covariance costs 1.13–1.26× the forward variance an informed solver would carry; a regime break costs more than any estimator choice (1.57–1.60× for all three). |
| `stress_testing` | Optimiser rankings do not invert under stress — but only because the books started 20.8% apart and the stress spread is 16.8%. The *stress-sensitivity* ranking inverts completely: the minimum-variance book is the most stress-sensitive (6.11× against 5.23× for equal weight). |
| `linearisation_error_bound` | The delta-gamma stress map has a cubic Taylor remainder with a closed-form coefficient: the Lagrange coefficient 6R/h³ stays inside the shocked path's range of V‴ at all 618 shocks tested, the fitted log-log slope converges to 3 (2.9710 → 2.9988 down, 3.0253 → 3.0012 up as the fit window shrinks), and — the part that is a prediction rather than a description — the book's V‴ changes sign along a down path at a 5.45 % move, which puts the remainder's own zero at 21.14 %, inside the 20–30 % bracket where the published curve already changes sign. |
| `real_data_risk_study` | On 586 out-of-sample days of three real FRED factor series, the synthetic prediction survives — Gaussian 99% VaR over-rejects at 2.048%, exact interval [1.062%, 3.550%] excluding the 1% nominal — while the covariance ranking does not: shrinkage, best on generated data by mean variance ratio (1.169 against sample's 1.183 and EWMA's 1.241), ranks *worst* here (ewma < sample < shrinkage on realised variance over 582 rolling windows). Three coverage tests fail to reject anything (Kupiec 0.160, independence 0.287, conditional 0.211), and the three questions the data cannot answer are recorded as refusals inside the artifact. |
| `two_factor_error_bound` | The stress map is second order in the equity factor and *linear* in volatility, so a joint shock makes its error quadratic instead of cubic — and at published sizes the leading quadratic is not the largest term: on the repo's own `risk_off` scenario the closed-form quadratic is +787.96 while the error is −5320.79, because ½·V_{SSσ}·h²·k (gamma applied at a volatility the move already changed) is 10.7× the net quadratic (and 7.4× measured against the quadratic's two contributions in absolute value) The Lagrange inclusion holds on 132/132 joint shocks and its interval [−6063.95, −4135.87] excludes zero, so the sign of the published error is proved, not estimated. |
| `restrike_gamma_map` | Re-striking the gamma at the shocked volatility removes 7258.51 of the 8402.16 `risk_off` error (86.4 %) and improves 75 of 120 grid cells, while the *naive* full re-strike is worse on 116 of 120 and by a factor of 11 on `risk_off` — so the recommendation is one term of the map, not a revaluation, and its local slope (1.98–2.01 for all four variants) says the ordering is asymptotic. |
| `fourth_order_crossing_map` | Adding the four mixed fourth partials to v1.5.0's column truncation widens the radius over which it predicts *where* the map's error crosses zero, from `|delta| <= 0.05` to `|delta| <= 0.15` (worst distance 0.00162 against the cubic's 0.01887), while the quartic residual falls with log-log slope 4.73–5.01 against the cubic's 3.96–4.37. The amount is not cheaper: `risk_off` is still 16.2 % wrong instead of 22.3 %, now from the other side. |
| `second_book_crossing_map` | That widening is a property of the expansion, not of one ladder: on five books the quartic's radius is at least the cubic's on 5 of 5 and its worst distance inside the cubic's own radius is smaller on 5 of 5 — and the *size* transfers to none of them, with factors 1.3, 2.0, 2.5, 3.0 and 3.0 over cubic radii 0.02 to 0.15. The set was built to span the order-four-to-three ratio 254-fold expecting that ratio to explain the gain; the book with the smallest ratio tied for the largest, so no mechanism is claimed. The re-derivation is bit-identical to both shipped experiments before any book is measured. |
| `fifth_order_crossing_map` | Order five widens the crossing radius again on 2 of 5 books and leaves it unchanged on 3: the published ladder goes 0.15 → 0.20 (a factor of 1.33 where the cubic-to-quartic step was 3.00), and inside the quartic's own radius the quintic is the closest of the three orders on 5 of 5. Two books sit at the swept grid edge, where no widening could be seen; the order-five-to-four piece ratio spans 0.057 to 0.588 and orders the outcome no better than its predecessor did, so the mechanism stays refuted rather than repaired. |
| `sixth_book_crossing_map` | A sixth book, picked by the published order-five-to-four ratio rule before its radius was read, lands 24-fold below the previous minimum at ratio 0.0024 — and its quartic radius is already at the swept grid edge, so the quintic cannot rise there whatever the truncation does: radii 0.2 → 0.3 → 0.3, factor 1.000. The arithmetic still improves (worst column inside the quartic's radius 0.000389 against the quartic's own 0.000461), and across six books the quintic widens 2, leaves 4 unchanged and thins none, with 3 now at the edge. The scan is published with the artifact, so the rule can be audited rather than trusted. |

## Reproducibility

```bash
uv run python -m tools.run_benchmark_suite         # regenerate every artifact
uv run python -m tools.build_evidence_manifest     # SHA-256 everything into evidence/manifest.json
uv run python -m tools.verify_evidence_manifest    # prove nothing changed since
```

`evidence/manifest.json` records, for each artifact, its SHA-256, the command that generated
it (recovered from the artifact itself, not retyped), the repository revision, whether the
working tree was dirty, and the full environment — compiler, build type, and the version of
every oracle package. The verify script reports OK, VOLATILE, CHANGED, MISSING and UNLISTED
separately and exits non-zero on the last three. VOLATILE is the distinction that makes the
tool worth writing: a re-run changes an artifact's bytes — its timestamp, its commit, its
environment block, and for three files its wall-clock columns — without changing a single
result, and reporting that as CHANGED would make legitimate reproduction indistinguishable
from tampering.

Determinism is checked by measurement, not by eye: re-running the whole suite and diffing every
numeric leaf of the new artifacts against the committed ones returns zero differences, and the
C++ core is tested against a different RNG entirely. The three artifacts that do move are the
ones carrying wall-clock columns, and `docs/reproducibility.md` names them.

Everything is free. No paid data, solver, cloud service or API key is used anywhere; the
public-data layer needs only `FRED_API_KEY` if you choose to call FRED, and it reads from
committed real-response fixtures otherwise. A test asserts that no test in the data suite
touches a socket, by blocking `socket.socket` and running anyway.

## Limitations

[`docs/limitations.md`](docs/limitations.md) carries 107 numbered entries grouped by phase.
That file is the honest boundary of this project, and three entries matter more than the rest:

- **The risk layer's instrumented validation is synthetic; only one arm is real.** Six of the
  seven experiments run on generated data whose truth is known, which is what makes a bias
  measurable at all. `real_data_risk_study` is the single empirical arm, its book is an assumed
  set of factor exposures rather than a portfolio anyone held (#61), and its inputs are FRED's
  *current revision* rather than the vintage published on each date (#62). Non-stationarity
  remains out of reach by construction (#28).
- **The portfolio layer is long-only, single-period, and has no expected-return model.**
  `expected_returns` is an input, and the optimiser is only as honest as the person who
  supplied it (#36–37).
- **The stress layer maps exposures; it never re-prices an instrument.** Its error is Taylor
  truncation — 1.3e-4 at a 1% shock, 0.49 at 40% — and the scenario set itself has no oracle,
  because a management assumption is not a computable quantity (#43–48).

## Install (developers, $0)

```bash
git clone https://github.com/Jackxiaozhiren/quantrisk-plus-plus && cd quantrisk-plus-plus
```

Configure through `uv run` so CMake finds the same interpreter the tests use: a bare
`cmake --preset dev` with no active virtualenv silently builds the extension against system
Python.

```bash
uv sync                      # create .venv (Python 3.12) + install deps
uv pip install -e .          # build C++ core + bindings (editable)
uv run pytest                # the full Python suite (see docs/reproducibility.md)
uv run pytest -m oracle      # live-oracle tests only (needs `uv sync --extra oracles`)

uv run cmake --preset dev           # configure C++
uv run cmake --build --preset dev   # build core + tests
uv run ctest --preset dev           # 216 C++ tests, 565,398 assertions
```

Seven CI jobs run on every push: lint and format, the Ubuntu full C++/Python test build,
native macOS C++/Python parity with a local SHA-256-verified wheel, the benchmark suite
against live oracles with --require-all so a missing oracle fails the job rather than
quietly skipping six members, the mutation census, which runs every planted defect in a
detached worktree so a guard that stops objecting is red on the runner, and the installed
surface, which proves a wheel built from the pushed tree inside an environment that never
saw the checkout. The seventh, `deploy`, publishes the artifact-bound site from the bytes
the drift gate verified, on pushes to `main` only and after `lint` passes. Performance
benchmarks stay on the original Ubuntu runner, rather than treating heterogeneous systems
as equivalent; see docs/reproducibility.md.

---

<sub>Technical report: [`paper/technical_report.pdf`](paper/technical_report.pdf) — *Design
and Validation of a Reproducible C++/Python Stochastic Risk Engine*, twelve chapters.
Cite with `CITATION.cff`. Phase-by-phase reasoning in [`docs/phase_reports/`](docs/phase_reports/).
Contributing, and the rules a change has to satisfy: [`CONTRIBUTING.md`](CONTRIBUTING.md).</sub>


---

### 📡 Daily signals

- free trading signals — daily picks → https://194-242-56-10.sslip.io/m/gh
- [Get the picks →](https://194-242-56-10.sslip.io/m/gh)
