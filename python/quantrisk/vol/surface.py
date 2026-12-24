"""Volatility surface: implied vols from a frozen chain, plus the arbitrage checks.

The surface is built in forward space (see :mod:`quantrisk.data.options`): each quote is
priced against its own expiry's implied forward with a unit discount factor, so no dividend
yield and no rate enter the inversion. What remains is a grid of `(maturity, strike)` cells
and a volatility in each.

Two static no-arbitrage conditions are checked and counted rather than assumed:

  * **Butterfly.** A call price must be convex and non-increasing in strike. A negative
    second difference at three consecutive strikes is a butterfly a reader could buy for a
    credit, so it is counted, not silently smoothed away.
  * **Calendar.** Total implied variance `w = sigma^2 T` must not decrease as maturity grows
    at a fixed moneyness. The check interpolates each later expiry at an earlier one's
    strikes, because the grid is not rectangular.

The counts are reported with their tolerance. They are not zero on real delayed quotes, and
a surface that claimed they were would be hiding its data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np

from quantrisk import fast
from quantrisk.data.options import OptionChain, implied_curve


@dataclass(frozen=True)
class Surface:
    """Quotes in forward space, one row per survived quote."""

    as_of: date
    years: np.ndarray
    days: np.ndarray
    expiry: np.ndarray
    strike: np.ndarray
    forward: np.ndarray
    is_call: np.ndarray
    implied_volatility: np.ndarray
    mid: np.ndarray
    relative_spread: np.ndarray
    expiries: tuple[date, ...] = ()
    dropped: int = 0
    violations: dict[str, int] = field(default_factory=dict)

    def __len__(self) -> int:
        return int(self.strike.size)

    @property
    def log_moneyness(self) -> np.ndarray:
        return np.log(self.strike / self.forward)

    def summary(self) -> dict[str, float | int]:
        weighted = self.implied_volatility
        return {
            "quotes": len(self),
            "expiries": len(self.expiries),
            "days_min": int(self.days.min()) if len(self) else 0,
            "days_max": int(self.days.max()) if len(self) else 0,
            "iv_min": float(weighted.min()) if len(self) else float("nan"),
            "iv_max": float(weighted.max()) if len(self) else float("nan"),
            "iv_median": float(np.median(weighted)) if len(self) else float("nan"),
            "median_relative_spread": float(np.median(self.relative_spread)) if len(self) else 0.0,
            "dropped": self.dropped,
            "butterfly_violations": self.violations.get("butterfly", 0),
            "calendar_violations": self.violations.get("calendar", 0),
        }


def build_surface(chain: OptionChain) -> Surface:
    """Invert every quote in the chain, then count the arbitrage it still contains."""
    curves = {curve.expiry: curve for curve in implied_curve(chain)}
    selection = np.isin(chain.expiry, [np.datetime64(expiry, "D") for expiry in curves])
    years = chain.years()[selection]
    strike = chain.strike[selection]
    is_call = chain.is_call[selection]
    forward = np.empty_like(strike)
    for expiry, curve in curves.items():
        forward[chain.expiry[selection] == np.datetime64(expiry, "D")] = curve.forward

    volatility = fast.implied_volatility(
        price=chain.mid[selection],
        spot=forward,
        strike=strike,
        rate=np.zeros_like(strike),
        dividend=np.zeros_like(strike),
        maturity=years,
        is_call=is_call,
    )
    usable = np.isfinite(volatility) & (volatility > 1e-4) & (volatility < 5.0)
    dropped = int((~usable).sum())
    mid = chain.mid[selection]
    spread = (chain.ask[selection] - chain.bid[selection]) / np.maximum(mid, 1e-12)

    surface = Surface(
        as_of=chain.as_of,
        years=years[usable],
        days=chain.days[selection][usable],
        expiry=chain.expiry[selection][usable],
        strike=strike[usable],
        forward=forward[usable],
        is_call=is_call[usable],
        implied_volatility=volatility[usable],
        mid=mid[usable],
        relative_spread=spread[usable],
        expiries=tuple(sorted(curves)),
        dropped=dropped,
    )
    violations = check_arbitrage(surface)
    return Surface(**{**surface.__dict__, "violations": violations})


def check_arbitrage(surface: Surface, tolerance: float = 0.01) -> dict[str, int]:
    """Count butterfly and calendar violations beyond one cent, the minimum tick.

    A tighter tolerance counts the tick itself as arbitrage: the frozen chain is quoted in
    pennies, so a second difference smaller than a penny is not a trade.
    """
    butterfly = 0
    for expiry in surface.expiries:
        for side in (True, False):
            mask = (surface.expiry == np.datetime64(expiry, "D")) & (surface.is_call == side)
            if int(mask.sum()) < 3:
                continue
            order = np.argsort(surface.strike[mask])
            prices = surface.mid[mask][order]
            second = prices[:-2] - 2.0 * prices[1:-1] + prices[2:]
            butterfly += int((second < -tolerance).sum())

    calendar = 0
    for earlier, later in zip(surface.expiries, surface.expiries[1:], strict=False):
        for side in (True, False):
            first = (surface.expiry == np.datetime64(earlier, "D")) & (surface.is_call == side)
            second_set = (surface.expiry == np.datetime64(later, "D")) & (surface.is_call == side)
            if int(first.sum()) < 3 or int(second_set.sum()) < 3:
                continue
            strikes = surface.strike[first][np.argsort(surface.strike[first])]
            variance_early = (
                surface.implied_volatility[first][np.argsort(surface.strike[first])] ** 2
                * surface.years[first][0]
            )
            order = np.argsort(surface.strike[second_set])
            later_strikes = surface.strike[second_set][order]
            variance_late = (
                surface.implied_volatility[second_set][order] ** 2 * surface.years[second_set][0]
            )
            interpolated = np.interp(
                strikes, later_strikes, variance_late, left=np.nan, right=np.nan
            )
            inside = np.isfinite(interpolated)
            calendar += int((variance_early[inside] > interpolated[inside] + tolerance).sum())
    return {"butterfly": butterfly, "calendar": calendar}


def information_set(surface: Surface, per_expiry: int = 9) -> Surface:
    """The quotes a calibration should use: out-of-the-money, nearest the forward.

    Out-of-the-money quotes are the informative ones -- a deep in-the-money option is
    almost entirely intrinsic and its mid is dominated by the spread. Taking the nearest
    `per_expiry` strikes on each side of the forward keeps the smile's shape without letting
    one liquid expiry outweigh the other six by quote count.
    """
    keep: list[int] = []
    for expiry in surface.expiries:
        mask = surface.expiry == np.datetime64(expiry, "D")
        indices = np.flatnonzero(mask)
        forward = surface.forward[indices[0]]
        out_of_the_money = [
            index
            for index in indices
            if (surface.is_call[index] and surface.strike[index] >= forward)
            or (not surface.is_call[index] and surface.strike[index] < forward)
        ]
        ranked = sorted(
            out_of_the_money,
            key=lambda index: abs(np.log(surface.strike[index] / forward)),
        )
        keep.extend(int(index) for index in ranked[:per_expiry])
    keep.sort()
    return Surface(
        as_of=surface.as_of,
        years=surface.years[keep],
        days=surface.days[keep],
        expiry=surface.expiry[keep],
        strike=surface.strike[keep],
        forward=surface.forward[keep],
        is_call=surface.is_call[keep],
        implied_volatility=surface.implied_volatility[keep],
        mid=surface.mid[keep],
        relative_spread=surface.relative_spread[keep],
        expiries=surface.expiries,
        dropped=surface.dropped,
        violations=surface.violations,
    )
