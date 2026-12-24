# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""The shock replay: one strategy, two risk regimes, and the same frozen tape.

The comparison this module produces is the product's argument in one chart. A leveraged
short-volatility book is run over a frozen window of real SPY closes with implied volatility
taken from the frozen VIX series, once with no guard at all and once with the pre-trade engine
from :mod:`quantrisk.service.pretrade` sizing and halting it. Nothing about the tape is
simulated: every close is a session that happened, and every implied volatility is the value
the VIX published that day.

**No look-ahead, stated as a mechanism.** On session ``t`` the P&L of the position carried into
``t`` is booked first; only then does the guard see the trailing return window ending at ``t``
and decide the size for ``t+1``. A guard that sized today's position from today's close would
be the exact defect :mod:`quantrisk.audit.strategy` exists to catch.

**What the two arms differ in.** Both aim at the same six-times-notional target. The
unprotected arm carries whatever that target implies until the account is gone. The protected
arm asks the pre-trade engine whether that position fits the mandate -- VaR99, ES95 and a 2020
stress loss, each as a fraction of equity -- and carries the largest size that does, flattening
for a cooldown when even the minimum reduction does not fit.

**Why the numbers are reproducible.** The tape, the VIX series and the parameters are the only
inputs; the simulation is deterministic. The committed JSON records the window, the SHA-256 of
both source files and the parameters, so a reader can re-run the same function and compare
bytes rather than trust a chart.
"""

from __future__ import annotations

import csv
import hashlib
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from ..riskengine import Book, Leg
from ..riskengine.engine import historical_var_es
from .pretrade import APPROVED, CIRCUIT_BREAKER_TRIPPED, Limits, PretradeEngine

SHOCK_GLOB = "sp500_shock_*.csv"
VIX_GLOB = "fred_VIXCLS_*.csv"

STARTING_EQUITY = 1_000_000.0
TARGET_LEVERAGE = 6.0
ROLL_SESSIONS = 21
#: Every quantity in this module is in share equivalents, the convention the book file uses
#: (`quantity` multiplies the per-share price directly, so one listed contract is 100 units).
SHARE_EQUIVALENTS_PER_CONTRACT = 100.0
OTM_FRACTION = 0.95
COOLDOWN_SESSIONS = 5

PROTECTED_LIMITS = Limits(
    max_var99_fraction=0.05,
    max_es95_fraction=0.07,
    max_stress_loss_fraction=0.25,
    max_order_notional_fraction=1.0,
    min_reduce_fraction=0.05,
)


@dataclass(frozen=True)
class ShockTape:
    """The frozen window, with both sources hashed so a chart can name its bytes."""

    sessions: tuple[date, ...]
    closes: np.ndarray
    implied_volatility: np.ndarray
    start: date
    end: date
    prices_path: str
    prices_sha256: str
    vix_path: str
    vix_sha256: str

    @property
    def returns(self) -> np.ndarray:
        return np.diff(self.closes) / self.closes[:-1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_close_csv(path: Path) -> dict[date, float]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = csv.DictReader(handle)
        return {
            date.fromisoformat(row["date"]): float(row["close"])
            for row in rows
            if row.get("close") not in (None, "", ".")
        }


def _read_fred_csv(path: Path) -> dict[date, float]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = csv.DictReader(handle)
        column = "VIXCLS"
        values: dict[date, float] = {}
        for row in rows:
            raw = row.get(column, "")
            if raw in (None, "", "."):
                continue
            values[date.fromisoformat(row["observation_date"])] = float(raw)
        return values


def load_tape(root: Path | str) -> ShockTape:
    """Read the frozen shock window and the VIX series, keeping only sessions both cover."""
    market = Path(root) / "market"
    fixtures = Path(root) / "fixtures"
    prices = sorted(market.glob(SHOCK_GLOB))
    vix_files = sorted(fixtures.glob(VIX_GLOB))
    if not prices:
        raise FileNotFoundError(f"no frozen shock window matched {SHOCK_GLOB} under {market}")
    if not vix_files:
        raise FileNotFoundError(f"no frozen VIX series matched {VIX_GLOB} under {fixtures}")
    closes = _read_close_csv(prices[-1])
    # Every frozen VIX file contributes, later files winning on a duplicate date. The fixtures
    # directory holds both a full 2014-2026 series and a two-month 2024 slice; track which file
    # actually supplies each aligned session so provenance names the real 2018-2023 source
    # rather than whichever slice sorts last lexicographically.
    vix: dict[date, float] = {}
    vix_source_by_day: dict[date, Path] = {}
    for path in vix_files:
        for day, value in _read_fred_csv(path).items():
            vix[day] = value
            vix_source_by_day[day] = path
    sessions = sorted(day for day in closes if day in vix and vix[day] > 0.0)
    if len(sessions) < 400:
        raise ValueError(
            f"the aligned window holds {len(sessions)} sessions, too few for a 250-day "
            "trailing window plus the 2020 and 2022 episodes"
        )
    contributing_vix = sorted({vix_source_by_day[day] for day in sessions})
    if len(contributing_vix) != 1:
        names = ", ".join(path.name for path in contributing_vix)
        raise ValueError(f"expected one frozen VIX source to cover the aligned window, got {names}")
    vix_source = contributing_vix[0]
    base = Path(root).resolve().parent
    prices_rel = prices[-1].resolve().relative_to(base).as_posix()
    vix_rel = vix_source.resolve().relative_to(base).as_posix()
    return ShockTape(
        sessions=tuple(sessions),
        closes=np.array([closes[day] for day in sessions], dtype=np.float64),
        implied_volatility=np.array([vix[day] / 100.0 for day in sessions], dtype=np.float64),
        start=sessions[0],
        end=sessions[-1],
        prices_path=prices_rel,
        prices_sha256=_sha256(prices[-1]),
        vix_path=vix_rel,
        vix_sha256=_sha256(vix_source),
    )


def _black_scholes(spot: float, strike: float, maturity: float, volatility: float) -> float:
    """A European put, priced by the C++ kernel so the replay uses the shipped code path."""
    from .. import fast  # local import keeps module import cheap for the service

    if maturity <= 0.0:
        return max(strike - spot, 0.0)
    price = fast.price_options(
        spot=np.array([spot]),
        strike=np.array([strike]),
        rate=np.zeros(1),
        dividend=np.zeros(1),
        volatility=np.array([max(volatility, 1e-4)]),
        maturity=np.array([maturity]),
        is_call=np.array([False]),
        threads=1,
    )
    return float(price[0])


def _drawdown(equity: np.ndarray) -> float:
    if equity.size == 0:
        return 0.0
    peak = np.maximum.accumulate(equity)
    return float(np.max(1.0 - equity / peak))


def _max_drawdown_with_date(equity: np.ndarray) -> tuple[float, int]:
    peak = np.maximum.accumulate(equity)
    trough = int(np.argmax(1.0 - equity / peak))
    return float(np.max(1.0 - equity / peak)), trough


def _empty_book(spot: float) -> Book:
    return Book(name="shock replay", spot=spot, legs=())


def _put_order(
    contracts: float, strike: float, maturity: float, volatility: float
) -> dict[str, Any]:
    return {
        "kind": "option",
        "type": "put",
        "quantity": -abs(contracts),
        "strike": strike,
        "maturity": maturity,
        "volatility": volatility,
        "label": "short put",
    }


def simulate(
    tape: ShockTape, *, protected: bool, limits: Limits = PROTECTED_LIMITS
) -> dict[str, Any]:
    """Run one arm over the tape and return its equity path and risk readings.

    Cash plus a signed position is the whole state: equity is their sum at every close, and a
    rebalance moves cash by exactly the mark it moves the position by, so the equity path cannot
    drift from the trades that produced it.
    """
    returns = tape.returns
    warmup = 250
    if returns.size <= warmup + ROLL_SESSIONS:
        raise ValueError("the tape is shorter than the warmup plus one roll")
    cash = STARTING_EQUITY
    contracts = 0.0
    strike = 0.0
    maturity = 0.0
    cooldown = 0
    path: list[float] = []
    breaches = 0
    breaker_days = 0
    reductions = 0
    latencies: list[float] = []
    forecasts: list[float] = []
    ruined = False
    previous_equity: float | None = None

    for index in range(warmup, returns.size):
        spot = float(tape.closes[index])
        volatility = float(tape.implied_volatility[index])

        # 1. Decay one session and mark the carried book at today's close.
        if contracts != 0.0:
            maturity = max(maturity - 1.0 / 252.0, 0.0)
        mark = _black_scholes(spot, strike, maturity, volatility) if contracts else 0.0
        equity = cash + contracts * mark
        if previous_equity is not None and forecasts and previous_equity - equity > forecasts[-1]:
            breaches += 1
        path.append(max(equity, 0.0))
        if equity <= 0.0:
            ruined = True
            break
        previous_equity = equity

        # 2. The guard sees the trailing window ending *today* and sizes the next session. The
        #    P&L just booked cannot be used in that decision; it is already in the window.
        window = returns[max(0, index - 250) : index]
        engine = PretradeEngine(_empty_book(spot), window, window=250)
        expiring = maturity <= 0.0 and contracts != 0.0
        if cooldown > 0:
            cooldown -= 1
            desired = 0.0
        else:
            equity_base = equity if protected else STARTING_EQUITY
            desired = TARGET_LEVERAGE * equity_base / spot
        candidate_strike = OTM_FRACTION * spot
        candidate_maturity = ROLL_SESSIONS / 252.0 if expiring or contracts == 0.0 else maturity

        var_forecast = 0.0
        position = 0.0
        if desired > 0.0 and protected:
            order = _put_order(desired, candidate_strike, candidate_maturity, volatility)
            decision = engine.check(order, limits, equity=max(equity, 1.0))
            latencies.append(decision["compute_microseconds"])
            var_forecast = float(decision["metrics"]["var99"])
            position = abs(float(decision["approved_quantity"]))
            if decision["decision"] == CIRCUIT_BREAKER_TRIPPED:
                breaker_days += 1
                cooldown = COOLDOWN_SESSIONS
                position = 0.0
            elif decision["decision"] not in {APPROVED, CIRCUIT_BREAKER_TRIPPED}:
                reductions += 1
        elif desired > 0.0:
            # The unprotected arm has no guard to ask, so its VaR forecast is measured on the
            # position it is about to carry -- same scenario engine, same estimator, no limits.
            exposed = Book(
                name="unprotected",
                spot=spot,
                legs=(
                    Leg(
                        kind="option",
                        quantity=-desired,
                        strike=candidate_strike,
                        is_call=False,
                        maturity=candidate_maturity,
                        volatility=volatility,
                        label="short put",
                    ),
                ),
            )
            pnl = exposed.scenario_pnl(engine.trailing, threads=1)
            var_forecast, _ = historical_var_es(pnl, 0.99)
            position = desired
        forecasts.append(var_forecast)

        # 3. Settle an expiring leg at intrinsic, then move the carried position to the size the
        #    guard approved. Both moves are cash-for-mark at today's close.
        if expiring:
            cash += contracts * max(strike - spot, 0.0)
            contracts = 0.0
        if contracts == 0.0 and position > 0.0:
            strike = candidate_strike
            maturity = candidate_maturity
            premium = _black_scholes(spot, strike, maturity, volatility)
            cash -= (-position) * premium
            contracts = -position
        elif contracts != 0.0:
            target = -position
            if target != contracts:
                cash -= (target - contracts) * mark
                contracts = target

    values = np.array(path, dtype=np.float64)
    drawdown, trough = _max_drawdown_with_date(values)
    return {
        "arm": "protected" if protected else "unprotected",
        "equity": values,
        "final_equity": float(values[-1]) if values.size else 0.0,
        "max_drawdown": drawdown,
        "max_drawdown_session": (
            tape.sessions[warmup + trough].isoformat() if values.size else None
        ),
        "ruined": ruined,
        "var99_breaches": breaches,
        "breaker_days": breaker_days,
        "reductions": reductions,
        "mean_compute_microseconds": float(np.mean(latencies)) if latencies else 0.0,
        "median_compute_microseconds": float(np.median(latencies)) if latencies else 0.0,
        "p95_compute_microseconds": float(np.percentile(latencies, 95)) if latencies else 0.0,
        "guarded_sessions": len(latencies),
    }


def probe_latency(tape: ShockTape, *, iterations: int = 600, warmup: int = 50) -> dict[str, Any]:
    """Time the guard's compute path on one fixed book and one fixed order.

    The in-situ numbers in each arm include whatever the operating system did between sessions;
    that is the honest cost of a check *in a run*, but it is a noisy headline. This probe holds
    the book, the order and the return window fixed and repeats the call, so its median is the
    cost of the arithmetic rather than of the scheduler. The session is chosen as the one whose
    VIX is closest to the window's median, so the probe is not measured on a crash day.

    Warm-up iterations are discarded and the count is recorded: a first call pays for lazy
    allocations the later ones do not, and publishing a mean that includes it would report a
    number no steady-state caller sees.
    """
    returns = tape.returns
    median_vix = float(np.median(tape.implied_volatility))
    index = int(np.argmin(np.abs(tape.implied_volatility - median_vix)))
    index = max(index, 251)
    spot = float(tape.closes[index])
    volatility = float(tape.implied_volatility[index])
    window = returns[max(0, index - 250) : index]
    strike = OTM_FRACTION * spot
    maturity = ROLL_SESSIONS / 252.0
    held = 1.0 * STARTING_EQUITY / spot
    book = Book(
        name="latency probe",
        spot=spot,
        legs=(
            Leg(
                kind="option",
                quantity=-held,
                strike=strike,
                is_call=False,
                maturity=maturity,
                volatility=volatility,
                label="short put",
            ),
        ),
    )
    engine = PretradeEngine(book, window, window=250)
    order = _put_order(0.10 * held, strike, maturity, volatility)
    for _ in range(warmup):
        engine.check(order, PROTECTED_LIMITS, equity=STARTING_EQUITY)
    samples = [
        float(engine.check(order, PROTECTED_LIMITS, equity=STARTING_EQUITY)["compute_microseconds"])
        for _ in range(iterations)
    ]
    values = np.array(samples)
    return {
        "session": tape.sessions[index].isoformat(),
        "spot": spot,
        "implied_volatility": volatility,
        "book": "short 5% OTM put, one times notional",
        "order": "a further 10% of the held size",
        "iterations": iterations,
        "warmup_discarded": warmup,
        "median_microseconds": float(np.median(values)),
        "p95_microseconds": float(np.percentile(values, 95)),
        "p99_microseconds": float(np.percentile(values, 99)),
        "mean_microseconds": float(values.mean()),
        "note": (
            "compute time only: parsing, the C++ revaluation kernel, the historical VaR/ES and "
            "the stress set, excluding HTTP framing and JSON encoding"
        ),
    }


def _episode_drawdown(tape: ShockTape, values: np.ndarray, first: date, last: date) -> float:
    """The drawdown inside one calendar episode, measured on the arm's own equity path."""
    start_index = next((index for index, day in enumerate(tape.sessions) if day >= first), None)
    end_index = next(
        (index for index, day in enumerate(tape.sessions) if day > last), len(tape.sessions)
    )
    if start_index is None:
        return 0.0
    offset = max(0, start_index - 250)
    segment = values[offset:end_index]
    if segment.size < 2:
        return 0.0
    return _drawdown(segment)


def replay(tape: ShockTape) -> dict[str, Any]:
    """Both arms, the comparison metrics, and everything the chart needs to name its inputs."""
    unprotected = simulate(tape, protected=False)
    protected = simulate(tape, protected=True)
    start_index = 250
    # The full session axis, not the unprotected arm's length: that arm stops at ruin, and a
    # chart whose x-axis ends where one series does cannot show where the other one kept going.
    dates = [day.isoformat() for day in tape.sessions[start_index:]]
    crash = (date(2020, 2, 19), date(2020, 3, 23))
    bear = (date(2022, 1, 3), date(2022, 10, 12))
    return {
        "schema": "quantrisk-shock-survival/1",
        "window": {
            "start": tape.start.isoformat(),
            "end": tape.end.isoformat(),
            "sessions": len(tape.sessions),
            "simulated_sessions": len(dates),
            "prices": {
                "path": tape.prices_path,
                "sha256": tape.prices_sha256,
                "aligned_start": tape.start.isoformat(),
                "aligned_end": tape.end.isoformat(),
            },
            "implied_volatility": {
                "path": tape.vix_path,
                "sha256": tape.vix_sha256,
                "aligned_start": tape.start.isoformat(),
                "aligned_end": tape.end.isoformat(),
            },
            "note": (
                "S&P 500 index levels from FRED's SP500 series; implied volatility from FRED "
                "VIXCLS. Sessions are the dates both series cover. The index level is not a "
                "tradable price, and the replay is scale-invariant: a strike is a fraction of "
                "spot and a position is sized by notional, so the level's absolute scale enters "
                "no reported ratio while its returns are the ones the index printed. No value "
                "is interpolated."
            ),
        },
        "strategy": {
            "kind": "short 5% out-of-the-money 21-session put, rolled",
            "target_leverage": TARGET_LEVERAGE,
            "starting_equity": STARTING_EQUITY,
            "quantity_unit": (
                "share equivalents: one listed contract is "
                f"{SHARE_EQUIVALENTS_PER_CONTRACT:.0f} units, and quantity multiplies the "
                "per-share price directly"
            ),
            "cooldown_sessions": COOLDOWN_SESSIONS,
            "limits": PROTECTED_LIMITS.as_dict(),
            "timing": (
                "the P&L of the carried position is booked first; the guard then sees the "
                "trailing 250 returns ending today and sizes the next session"
            ),
        },
        "dates": dates,
        "arms": {
            "unprotected": {
                key: value
                for key, value in unprotected.items()
                if key not in {"equity", "var99_forecasts", "arm"}
            }
            | {"equity": [round(float(item), 2) for item in unprotected["equity"]]},
            "protected": {
                key: value
                for key, value in protected.items()
                if key not in {"equity", "var99_forecasts", "arm"}
            }
            | {"equity": [round(float(item), 2) for item in protected["equity"]]},
        },
        "episodes": {
            "covid_2020": {
                "first": crash[0].isoformat(),
                "last": crash[1].isoformat(),
                "unprotected_drawdown": _episode_drawdown(tape, unprotected["equity"], *crash),
                "protected_drawdown": _episode_drawdown(tape, protected["equity"], *crash),
            },
            "bear_2022": {
                "first": bear[0].isoformat(),
                "last": bear[1].isoformat(),
                "unprotected_drawdown": _episode_drawdown(tape, unprotected["equity"], *bear),
                "protected_drawdown": _episode_drawdown(tape, protected["equity"], *bear),
            },
        },
        "latency": probe_latency(tape),
        "comparison": {
            "max_drawdown_ratio": (
                unprotected["max_drawdown"] / protected["max_drawdown"]
                if protected["max_drawdown"] > 0.0
                else math.inf
            ),
            "rug_avoided": unprotected["ruined"] and not protected["ruined"],
        },
    }
