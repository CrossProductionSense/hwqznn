# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Frozen option-chain snapshots and the forward curve implied from them.

A chain is a real Nasdaq delayed-quote pull, cleaned once and committed with a provenance
sidecar (see :mod:`tools.fetch_market_data`). This module reads that file, refuses it if the
bytes no longer match the digest the sidecar recorded, and derives the one thing a surface
needs before any volatility can be inverted: the forward and the discount factor of each
expiry.

**Why the curve is implied, not assumed.** A dividend yield typed into a config is an
assumption that a short-dated ETF option chain cannot check, and a wrong carry moves every
implied volatility in the same direction. Put-call parity at a fixed strike is exact for
European claims, so `call_mid - put_mid = D (F - K)` identifies the forward.

**What the data would not support, and what is done instead.** The unconstrained regression
is computed and reported as a diagnostic -- and on the frozen SPY snapshot its slope implies
a negative rate of tens of percent at every tenor, which is not a market fact but the
signature of delayed, asynchronously updated mids. The intercept is stable across strike
bands and expiries (727.1 to 727.5 against a 728.14 spot) while the slope is not, so the
forward is estimated with the slope held at one,

    F = mean(call_mid - put_mid + K)

over the pairs within ten percent of spot, and the discount factor is taken as one. At the
seven to twenty-six day tenors in this snapshot a four percent rate would move the discount
factor by at most 0.3 percent, which is under 0.2 volatility points; the `parity_rate` field
keeps the rejected estimate visible rather than silently dropping it.

**Forward space.** Downstream code prices with the forward as the spot and a zero dividend
yield: only `F` and `D` enter a European price, so this removes the dividend assumption
instead of estimating it.
"""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from .provenance import Provenance, sha256_of

CHAIN_GLOB = "nasdaq_spy_option_chain_*.csv"


def data_root() -> Path:
    """Where the committed data lives, in a checkout and in an installed container.

    In a checkout the repository root is three parents above this file. In an installed
    wheel it is not there at all, and the fixture corpus is a mounted volume, so
    `QUANTRISK_DATA_ROOT` wins and a working-directory `data/` is the last resort. The
    order is explicit because the failure it prevents -- a service that starts, reports
    healthy, and cannot find the tape -- is silent otherwise.
    """
    override = os.environ.get("QUANTRISK_DATA_ROOT")
    if override:
        return Path(override)
    checkout = Path(__file__).resolve().parents[3] / "data"
    if checkout.is_dir():
        return checkout
    return Path.cwd() / "data"


def fixture_root() -> Path:
    """`data/market`, not `data/fixtures`: the evidence manifest owns that directory.

    The committed research evidence (FRED, EDGAR and CFTC snapshots) is a frozen corpus with
    a manifest entry each; adding a market snapshot there would move a published baseline.
    The 2.0 layer's inputs are their own corpus, with the same provenance discipline.
    """
    return data_root() / "market"


DAY_COUNT = 365.0


class ChainNotFound(FileNotFoundError):
    """No frozen chain is in the tree, or the name asked for is not there."""


class ChainTampered(RuntimeError):
    """The chain's bytes disagree with the digest its sidecar recorded."""


@dataclass(frozen=True)
class ExpiryCurve:
    """One expiry's implied forward, plus the parity fit that was rejected as a rate."""

    expiry: date
    days: int
    years: float
    forward: float
    r_squared: float
    pairs: int
    parity_discount: float
    parity_rate: float

    @property
    def discount(self) -> float:
        """The factor actually used: one, per the module docstring."""
        return 1.0

    @property
    def rate(self) -> float:
        return 0.0


@dataclass(frozen=True)
class OptionChain:
    """A snapshot: one row per two-sided quote, plus the level it was quoted against."""

    as_of: date
    spot: float
    expiry: np.ndarray  # datetime64[D]
    days: np.ndarray
    strike: np.ndarray
    is_call: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    mid: np.ndarray
    open_interest: np.ndarray
    source: str

    def __len__(self) -> int:
        return int(self.strike.size)

    @property
    def expiries(self) -> list[date]:
        return sorted({date.fromisoformat(str(day)) for day in np.unique(self.expiry)})

    def years(self) -> np.ndarray:
        return self.days.astype(np.float64) / DAY_COUNT

    def mask(self, expiry: date) -> np.ndarray:
        return self.expiry == np.datetime64(expiry, "D")

    def columns(self) -> dict[str, np.ndarray]:
        """The shape :func:`quantrisk.fast.greeks` takes, in forward space."""
        curves = {curve.expiry: curve for curve in implied_curve(self)}
        forward = np.empty_like(self.strike)
        rate = np.empty_like(self.strike)
        for expiry, curve in curves.items():
            selection = self.mask(expiry)
            forward[selection] = curve.forward
            rate[selection] = curve.rate
        return {
            "spot": forward,
            "strike": self.strike,
            "rate": rate,
            "dividend": np.zeros_like(self.strike),
            "maturity": self.years(),
            "is_call": self.is_call,
        }


def _read_rows(path: Path) -> OptionChain:
    as_of = date.fromisoformat(path.stem.rsplit("_", 1)[-1])
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ChainNotFound(f"{path} holds no quotes")
    expiry, days, strike, is_call = [], [], [], []
    bid, ask, mid, open_interest = [], [], [], []
    spot = float(rows[0]["spot"])
    for row in rows:
        when = date.fromisoformat(row["expiry"])
        expiry.append(np.datetime64(when, "D"))
        days.append((when - as_of).days)
        strike.append(float(row["strike"]))
        is_call.append(row["option_type"] == "call")
        bid.append(float(row["bid"]))
        ask.append(float(row["ask"]))
        mid.append(float(row["mid"]))
        open_interest.append(int(row["open_interest"]))
    return OptionChain(
        as_of=as_of,
        spot=spot,
        expiry=np.asarray(expiry, dtype="datetime64[D]"),
        days=np.asarray(days, dtype=np.int64),
        strike=np.asarray(strike, dtype=np.float64),
        is_call=np.asarray(is_call, dtype=bool),
        bid=np.asarray(bid, dtype=np.float64),
        ask=np.asarray(ask, dtype=np.float64),
        mid=np.asarray(mid, dtype=np.float64),
        open_interest=np.asarray(open_interest, dtype=np.int64),
        source=path.name,
    )


def load_chain(path: Path | str | None = None, *, verify: bool = True) -> OptionChain:
    """Load a frozen chain, verifying it against its provenance digest by default."""
    if path is None:
        root = fixture_root()
        candidates = sorted(root.glob(CHAIN_GLOB))
        if not candidates:
            raise ChainNotFound(
                f"no chain matched {CHAIN_GLOB} under {root}; run "
                "`python -m tools.fetch_market_data` where a network is available"
            )
        path = candidates[-1]
    path = Path(path)
    if not path.exists():
        raise ChainNotFound(f"{path} is not in the tree")
    sidecar = path.with_suffix(path.suffix + ".provenance.json")
    if verify:
        if not sidecar.exists():
            raise ChainTampered(f"{path} has no provenance sidecar at {sidecar.name}")
        record = Provenance.from_dict(json.loads(sidecar.read_text(encoding="utf-8")))
        digest = sha256_of(path.read_bytes())
        if digest != record.sha256:
            raise ChainTampered(
                f"{path.name} hashes to {digest[:16]}..., but {sidecar.name} recorded "
                f"{record.sha256[:16]}..."
            )
    return _read_rows(path)


def implied_curve(chain: OptionChain) -> list[ExpiryCurve]:
    """Per-expiry forward at unit discount, with the rejected parity slope kept as a diagnostic."""
    curves: list[ExpiryCurve] = []
    for expiry in chain.expiries:
        selection = chain.mask(expiry)
        expiry_calls = selection & chain.is_call
        expiry_puts = selection & ~chain.is_call
        common, call_index, put_index = np.intersect1d(
            np.round(chain.strike[expiry_calls], 2),
            np.round(chain.strike[expiry_puts], 2),
            return_indices=True,
        )
        if common.size < 3:
            continue
        difference = chain.mid[expiry_calls][call_index] - chain.mid[expiry_puts][put_index]
        years = float(chain.days[selection][0]) / DAY_COUNT

        # Slope held at one: the estimator the stability check supports.
        band = np.abs(common / chain.spot - 1.0) <= 0.10
        sample = band if int(band.sum()) >= 5 else np.ones_like(band, dtype=bool)
        forward = float(np.mean(difference[sample] + common[sample]))

        # Unconstrained fit, reported only: its slope is the diagnostic that says why.
        design = np.column_stack([np.ones_like(common), common])
        coefficients, *_ = np.linalg.lstsq(design, difference, rcond=None)
        slope = float(coefficients[1])
        parity_discount = -slope
        parity_rate = -np.log(parity_discount) / years if parity_discount > 0.0 else float("nan")
        residual = difference - design @ coefficients
        total = difference - difference.mean()
        r_squared = 1.0 - float(residual @ residual) / float(total @ total)

        curves.append(
            ExpiryCurve(
                expiry=expiry,
                days=int(chain.days[selection][0]),
                years=years,
                forward=forward,
                r_squared=r_squared,
                pairs=int(common.size),
                parity_discount=parity_discount,
                parity_rate=parity_rate,
            )
        )
    curves.sort(key=lambda curve: curve.years)
    return curves
