"""Portfolio risk: full revaluation, VaR/ES, stress, and the model-failure tests.

The engine revalues the book rather than differentiating it. A six-leg option book is small
enough that the exact P&L of a shock costs a batch call, and a delta-gamma approximation
would introduce a second model whose error nobody measures -- the classic way a risk report
looks precise and is wrong in the tail, which is the only place it is read.

**What the numbers mean.** Historical VaR replays the realised daily returns in the frozen
SPY file against today's book with volatilities held at their quoted level (sticky strike).
Monte Carlo VaR draws returns from a normal with the same sample standard deviation. Both
are one-day horizons and both are reported with the estimator that produced them; neither is
a regulatory number.

**The backtest.** A VaR that is never checked is a decoration. The rolling backtest computes
the 95% VaR from the trailing 250 days, then compares it with the next day's realised P&L,
for every day the window allows. Kupiec's proportion-of-failures test asks whether the
exception rate is the nominal one; Christoffersen's independence test asks whether
exceptions cluster. Their p-values are computed in closed form -- chi-square with one and two
degrees of freedom -- so no SciPy is needed and no p-value is approximated by a table.

**The conformal bound.** A distribution-free upper bound on tomorrow's loss, from the
empirical quantile of the same scores with the finite-sample correction
`ceil((n + 1)(1 - alpha)) / n`. It is deliberately *not* a VaR: it makes no distributional
assumption and it is therefore wider, which is the point of keeping it beside the parametric
number.
"""

from __future__ import annotations

import csv
import json
import math
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

from quantrisk import fast

HISTORY_GLOB = "nasdaq_spy_daily_*.csv"


def data_root() -> Path:
    """Same resolution order as `quantrisk.data.options`: env, checkout, working directory."""
    override = os.environ.get("QUANTRISK_DATA_ROOT")
    if override:
        return Path(override)
    checkout = Path(__file__).resolve().parents[3] / "data"
    if checkout.is_dir():
        return checkout
    return Path.cwd() / "data"


class BookError(ValueError):
    """A portfolio file that cannot be priced as written."""


@dataclass(frozen=True)
class Leg:
    kind: str  # "spot" or "option"
    quantity: float
    strike: float = 0.0
    is_call: bool = True
    maturity: float = 0.0
    volatility: float = 0.0
    label: str = ""

    def validate(self) -> None:
        if self.kind not in {"spot", "option"}:
            raise BookError(f"leg {self.label!r} has kind {self.kind!r}, expected spot or option")
        if self.kind == "option" and (
            self.strike <= 0.0 or self.maturity <= 0.0 or not (0.0 < self.volatility < 5.0)
        ):
            raise BookError(
                f"leg {self.label!r} needs strike > 0, maturity > 0 and 0 < volatility < 5"
            )


@dataclass(frozen=True)
class Book:
    name: str
    spot: float
    legs: tuple[Leg, ...]
    source: str = ""

    def validate(self) -> None:
        if not (self.spot > 0.0):
            raise BookError("spot must be > 0")
        for leg in self.legs:
            leg.validate()

    @property
    def option_legs(self) -> tuple[Leg, ...]:
        return tuple(leg for leg in self.legs if leg.kind == "option")

    def value(
        self, *, spot_scale: float = 1.0, volatility_scale: float = 1.0, rate_shift: float = 0.0
    ) -> float:
        """Mark-to-model value of the whole book at a shocked spot and volatility level."""
        spot = self.spot * spot_scale
        total = 0.0
        for leg in self.legs:
            if leg.kind == "spot":
                total += leg.quantity * spot
        options = self.option_legs
        if options:
            size = len(options)
            prices = fast.price_options(
                spot=np.full(size, spot),
                strike=np.array([leg.strike for leg in options]),
                rate=np.full(size, rate_shift),
                dividend=np.zeros(size),
                volatility=np.array([leg.volatility * volatility_scale for leg in options]),
                maturity=np.array([leg.maturity for leg in options]),
                is_call=np.array([leg.is_call for leg in options]),
                threads=1,
            )
            total += float(
                sum(leg.quantity * price for leg, price in zip(options, prices, strict=True))
            )
        return total

    def greeks(self, *, volatility_scale: float = 1.0) -> dict[str, float]:
        """Aggregate Greeks, spot position included as delta of one per unit."""
        spot_size = sum(leg.quantity for leg in self.legs if leg.kind == "spot")
        options = self.option_legs
        totals = {
            "value": spot_size * self.spot,
            "delta": spot_size,
            "gamma": 0.0,
            "vega": 0.0,
            "theta": 0.0,
            "rho": 0.0,
            "delta_notional": spot_size * self.spot,
        }
        if not options:
            return totals
        size = len(options)
        batch = fast.greeks(
            spot=np.full(size, self.spot),
            strike=np.array([leg.strike for leg in options]),
            rate=np.zeros(size),
            dividend=np.zeros(size),
            volatility=np.array([leg.volatility * volatility_scale for leg in options]),
            maturity=np.array([leg.maturity for leg in options]),
            is_call=np.array([leg.is_call for leg in options]),
            threads=1,
        )
        quantity = np.array([leg.quantity for leg in options])
        aggregate = fast.aggregate_greeks(
            book=batch, quantity=quantity, spot=np.full(size, self.spot)
        )
        for key in ("value", "delta", "gamma", "vega", "theta", "rho", "delta_notional"):
            totals[key] += aggregate[key]
        return totals

    def scenario_pnl(
        self,
        returns: np.ndarray,
        *,
        volatility_scale: float = 1.0,
        rate_shift: float = 0.0,
        threads: int = 0,
    ) -> np.ndarray:
        """Exact P&L of every shock in `returns`, each a return on spot.

        ``threads=0`` keeps the replay's default (every core). A pre-trade check passes
        ``threads=1`` deliberately: at a few hundred scenarios the C++ pool's per-call
        start-up costs more than the arithmetic, measured at 1.33 ms against 0.15 ms for the
        same 750 prices on the development machine, and a circuit breaker that is slower than
        the order it guards is not a circuit breaker.
        """
        scenarios = max(int(returns.size), 0)
        if scenarios == 0:
            return np.zeros(0)
        options = self.option_legs
        total = np.zeros(scenarios)
        shocked_spot = self.spot * (1.0 + returns)
        for leg in self.legs:
            if leg.kind == "spot":
                total += leg.quantity * (shocked_spot - self.spot)
        if options:
            size = len(options)
            strikes = np.array([leg.strike for leg in options])
            volatilities = np.array([leg.volatility for leg in options])
            maturities = np.array([leg.maturity for leg in options])
            calls = np.array([leg.is_call for leg in options])
            quantities = np.array([leg.quantity for leg in options])

            # The base prices are subtracted, not ignored: a P&L is a difference, and the
            # option book's level is not a profit. Repricing the base once here is what makes
            # the scenario vector comparable with `value(spot_scale=...) - value()`.
            base = fast.price_options(
                spot=np.full(size, self.spot),
                strike=strikes,
                rate=np.full(size, rate_shift),
                dividend=np.zeros(size),
                volatility=volatilities,
                maturity=maturities,
                is_call=calls,
                threads=1,
            )
            shocked = fast.price_options(
                spot=np.repeat(shocked_spot, size),
                strike=np.tile(strikes, scenarios),
                rate=np.full(scenarios * size, rate_shift),
                dividend=np.zeros(scenarios * size),
                volatility=np.tile(volatilities * volatility_scale, scenarios),
                maturity=np.tile(maturities, scenarios),
                is_call=np.tile(calls, scenarios),
                threads=threads,
            )
            change = shocked.reshape(scenarios, size) - base
            total += change @ quantities
        return total


def load_book(path: Path | str) -> Book:
    """Read a portfolio JSON; option legs without a volatility are refused, not defaulted."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    legs = []
    for index, raw in enumerate(payload.get("legs", [])):
        label = raw.get("label") or f"leg-{index}"
        if raw.get("kind") == "option" and "volatility" not in raw:
            raise BookError(
                f"leg {label!r} has no volatility: a default would be an assumption the report "
                "cannot see, so the file must state it"
            )
        legs.append(
            Leg(
                kind=str(raw.get("kind", "option")),
                quantity=float(raw.get("quantity", 0.0)),
                strike=float(raw.get("strike", 0.0)),
                is_call=str(raw.get("type", "call")).lower() != "put",
                maturity=float(raw.get("maturity", 0.0)),
                volatility=float(raw.get("volatility", 0.0)),
                label=str(label),
            )
        )
    book = Book(
        name=str(payload.get("name", Path(path).stem)),
        spot=float(payload["spot"]),
        legs=tuple(legs),
        source=str(path),
    )
    book.validate()
    return book


def load_returns(path: Path | str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Daily close-to-close returns and the dates they belong to, from the frozen history."""
    if path is None:
        root = data_root() / "market"
        candidates = sorted(root.glob(HISTORY_GLOB))
        if not candidates:
            raise FileNotFoundError(f"no daily history matched {HISTORY_GLOB} under {root}")
        path = candidates[-1]
    closes: list[float] = []
    dates: list[date] = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            closes.append(float(row["close"]))
            dates.append(date.fromisoformat(row["date"]))
    values = np.asarray(closes, dtype=np.float64)
    returns = np.diff(values) / values[:-1]
    return returns, np.asarray(dates[1:], dtype="datetime64[D]")


def historical_var_es(pnl: np.ndarray, level: float = 0.95) -> tuple[float, float]:
    """VaR and ES in currency, from a P&L sample; losses are positive."""
    if pnl.size == 0:
        return 0.0, 0.0
    losses = -pnl
    var = float(np.quantile(losses, level))
    tail = losses[losses >= var]
    return var, float(tail.mean()) if tail.size else var


def monte_carlo_pnl(
    book: Book, *, paths: int, seed: int, daily_volatility: float, volatility_scale: float = 1.0
) -> np.ndarray:
    """P&L of `paths` normal shocks with the sample's own daily standard deviation."""
    generator = np.random.default_rng(seed)
    returns = generator.normal(0.0, daily_volatility, paths)
    return book.scenario_pnl(returns, volatility_scale=volatility_scale)


@dataclass(frozen=True)
class StressCase:
    name: str
    spot_shock: float
    volatility_scale: float
    description: str
    rate_shift: float = 0.0

    def pnl(self, book: Book) -> float:
        base = book.value()
        shocked = book.value(
            spot_scale=1.0 + self.spot_shock,
            volatility_scale=self.volatility_scale,
            rate_shift=self.rate_shift,
        )
        return shocked - base


DEFAULT_STRESSES = (
    StressCase("2020 liquidity shock", -0.34, 2.5, "SPY's February-March 2020 drawdown, vol x2.5"),
    StressCase("volatility doubles", 0.0, 2.0, "spot unchanged, every implied vol x2"),
    StressCase(
        "rates +100bp",
        0.0,
        1.0,
        "discount curve +100bp with the book's own maturities",
        rate_shift=0.01,
    ),
)


@dataclass(frozen=True)
class KupiecResult:
    exceptions: int
    observations: int
    nominal_rate: float
    observed_rate: float
    statistic: float
    p_value: float

    @property
    def rejects(self) -> bool:
        return self.p_value < 0.05


def kupiec_pof(exceptions: int, observations: int, level: float) -> KupiecResult:
    """Proportion-of-failures likelihood ratio, chi-square with one degree of freedom."""
    nominal = 1.0 - level
    if observations <= 0:
        raise BookError("Kupiec needs at least one observation")
    observed = exceptions / observations
    if exceptions == 0:
        statistic = -2.0 * observations * math.log(1.0 - nominal)
    elif exceptions == observations:
        statistic = -2.0 * observations * math.log(nominal)
    else:
        statistic = -2.0 * (
            (observations - exceptions) * math.log(1.0 - nominal)
            + exceptions * math.log(nominal)
            - (observations - exceptions) * math.log(1.0 - observed)
            - exceptions * math.log(observed)
        )
    # Survival function of chi-square with one degree of freedom.
    p_value = math.erfc(math.sqrt(max(statistic, 0.0) / 2.0))
    return KupiecResult(exceptions, observations, nominal, observed, statistic, p_value)


@dataclass(frozen=True)
class IndependenceResult:
    transitions: tuple[int, int, int, int]  # n00, n01, n10, n11
    statistic: float
    p_value: float
    joint_statistic: float
    joint_p_value: float

    @property
    def rejects(self) -> bool:
        return self.p_value < 0.05


def christoffersen_independence(exceptions: np.ndarray, level: float) -> IndependenceResult:
    """First-order Markov independence of the exception indicator, plus the joint test."""
    flags = np.asarray(exceptions, dtype=bool)
    previous = flags[:-1]
    following = flags[1:]
    n00 = int(np.sum(~previous & ~following))
    n01 = int(np.sum(~previous & following))
    n10 = int(np.sum(previous & ~following))
    n11 = int(np.sum(previous & following))
    nominal = 1.0 - level

    def safe_log(value: float) -> float:
        return math.log(value) if value > 0.0 else 0.0

    probability_01 = n01 / (n00 + n01) if (n00 + n01) else nominal
    probability_11 = n11 / (n10 + n11) if (n10 + n11) else nominal
    probability = (n01 + n11) / max(n00 + n01 + n10 + n11, 1)
    statistic = -2.0 * (
        (n00 + n10) * safe_log(1.0 - probability)
        + (n01 + n11) * safe_log(probability)
        - n00 * safe_log(1.0 - probability_01)
        - n01 * safe_log(probability_01)
        - n10 * safe_log(1.0 - probability_11)
        - n11 * safe_log(probability_11)
    )
    p_value = math.exp(-max(statistic, 0.0) / 2.0)  # chi-square, two degrees of freedom

    pof = kupiec_pof(n11 + n01, n00 + n01 + n10 + n11, level)
    joint = pof.statistic + statistic
    return IndependenceResult(
        (n00, n01, n10, n11), statistic, p_value, joint, math.exp(-max(joint, 0.0) / 2.0)
    )


@dataclass(frozen=True)
class ConformalBound:
    bound: float
    level: float
    window: int
    finite_sample_rank: int

    def breached(self, loss: float) -> bool:
        return loss > self.bound


def conformal_upper_bound(scores: np.ndarray, level: float = 0.95) -> ConformalBound:
    """Distribution-free upper bound with the `ceil((n+1)(1-alpha))/n` empirical quantile."""
    values = np.sort(np.asarray(scores, dtype=np.float64))
    count = int(values.size)
    if count == 0:
        raise BookError("the conformal bound needs at least one score")
    rank = min(int(math.ceil((count + 1) * level)), count)
    return ConformalBound(float(values[rank - 1]), level, count, rank)


@dataclass(frozen=True)
class VaRBacktest:
    level: float
    window: int
    forecasts: int
    exceptions: int
    kupiec: KupiecResult
    independence: IndependenceResult
    conformal: ConformalBound
    realised_losses: np.ndarray = field(repr=False)
    var_series: np.ndarray = field(repr=False)

    @property
    def exception_rate(self) -> float:
        return self.exceptions / self.forecasts if self.forecasts else float("nan")


def rolling_var_backtest(
    book: Book,
    returns: np.ndarray,
    *,
    level: float = 0.95,
    window: int = 250,
) -> VaRBacktest:
    """Walk-forward 95% VaR with full revaluation, then test the exceptions it produced."""
    if returns.size <= window + 1:
        raise BookError(f"{returns.size} returns cannot fill a {window}-day window")
    forecasts: list[float] = []
    realised: list[float] = []
    for index in range(window, returns.size):
        trailing = returns[index - window : index]
        forecasts.append(historical_var_es(book.scenario_pnl(trailing), level)[0])
        realised.append(-float(book.scenario_pnl(returns[index : index + 1])[0]))
    var_series = np.asarray(forecasts)
    losses = np.asarray(realised)
    exceptions = (losses > var_series).astype(np.int8)
    count = int(exceptions.sum())
    return VaRBacktest(
        level=level,
        window=window,
        forecasts=int(losses.size),
        exceptions=count,
        kupiec=kupiec_pof(count, int(losses.size), level),
        independence=christoffersen_independence(exceptions, level),
        conformal=conformal_upper_bound(losses, level),
        realised_losses=losses,
        var_series=var_series,
    )


@dataclass(frozen=True)
class RiskStatus:
    state: str
    reasons: tuple[str, ...]
    var_95: float
    es_95: float
    var_99: float
    es_99: float
    monte_carlo_var_95: float
    greeks: dict[str, float]
    stress: dict[str, float]
    backtest: VaRBacktest

    def as_dict(self) -> dict[str, object]:
        return {
            "state": self.state,
            "reasons": list(self.reasons),
            "var_95": self.var_95,
            "es_95": self.es_95,
            "var_99": self.var_99,
            "es_99": self.es_99,
            "monte_carlo_var_95": self.monte_carlo_var_95,
            "greeks": self.greeks,
            "stress": self.stress,
            "backtest": {
                "forecasts": self.backtest.forecasts,
                "exceptions": self.backtest.exceptions,
                "exception_rate": self.backtest.exception_rate,
                "kupiec_p": self.backtest.kupiec.p_value,
                "kupiec_statistic": self.backtest.kupiec.statistic,
                "christoffersen_p": self.backtest.independence.p_value,
                "christoffersen_statistic": self.backtest.independence.statistic,
                "joint_p": self.backtest.independence.joint_p_value,
                "conformal_bound": self.backtest.conformal.bound,
            },
        }


def classify(backtest: VaRBacktest, *, level: float = 0.95) -> RiskStatus:
    """Three states, with the rule that produced them written down beside them.

    `ELEVATED` when one test rejects at five percent; `MODEL_BREAKDOWN` when both do, or when
    the exception rate is more than twice the nominal one -- a book that breaches twice as
    often as it promised has a broken model even if neither test has enough power to reject.
    """
    reasons: list[str] = []
    state = "NORMAL"
    if backtest.kupiec.rejects:
        reasons.append(
            f"Kupiec rejects the nominal {backtest.kupiec.nominal_rate:.0%} exception rate "
            f"(p={backtest.kupiec.p_value:.4f}, {backtest.exceptions}/{backtest.forecasts})"
        )
    if backtest.independence.rejects:
        reasons.append(
            f"Christoffersen rejects independence of exceptions (p="
            f"{backtest.independence.p_value:.4f})"
        )
    if reasons:
        state = "ELEVATED"
    doubled = backtest.exception_rate > 2.0 * (1.0 - level)
    if (backtest.kupiec.rejects and backtest.independence.rejects) or doubled:
        state = "MODEL_BREAKDOWN"
        if doubled:
            reasons.append(
                f"exception rate {backtest.exception_rate:.1%} exceeds twice the nominal "
                f"{1.0 - level:.0%}"
            )
    if not reasons:
        reasons.append(
            f"both tests accept at 5% (Kupiec p={backtest.kupiec.p_value:.4f}, "
            f"Christoffersen p={backtest.independence.p_value:.4f})"
        )
    return RiskStatus(
        state=state,
        reasons=tuple(reasons),
        var_95=float("nan"),
        es_95=float("nan"),
        var_99=float("nan"),
        es_99=float("nan"),
        monte_carlo_var_95=float("nan"),
        greeks={},
        stress={},
        backtest=backtest,
    )


def assess(
    book: Book,
    returns: np.ndarray,
    *,
    level: float = 0.95,
    window: int = 250,
    monte_carlo_paths: int = 20000,
    seed: int = 7,
    stresses: tuple[StressCase, ...] = DEFAULT_STRESSES,
) -> RiskStatus:
    """Everything the risk panel needs, from one call over one book and one history."""
    trailing = returns[-window:]
    pnl = book.scenario_pnl(trailing)
    var_95, es_95 = historical_var_es(pnl, 0.95)
    var_99, es_99 = historical_var_es(pnl, 0.99)
    daily_volatility = float(np.std(trailing, ddof=1))
    simulated = monte_carlo_pnl(
        book, paths=monte_carlo_paths, seed=seed, daily_volatility=daily_volatility
    )
    backtest = rolling_var_backtest(book, returns, level=level, window=window)
    status = classify(backtest, level=level)
    return RiskStatus(
        state=status.state,
        reasons=status.reasons,
        var_95=var_95,
        es_95=es_95,
        var_99=var_99,
        es_99=es_99,
        monte_carlo_var_95=historical_var_es(simulated, 0.95)[0],
        greeks=book.greeks(),
        stress={case.name: case.pnl(book) for case in stresses},
        backtest=backtest,
    )
