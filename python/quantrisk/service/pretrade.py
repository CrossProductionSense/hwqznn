# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Pre-trade risk: price the order, then decide whether the book may carry it.

A trading agent asks one question before it sends: *if I do this, does the book stay inside
its limits?* The answer has to be cheap enough to sit in the order path, exact enough to be
worth obeying, and structured enough that a caller can act on it without parsing prose. This
module is that answer.

**Why the arithmetic is affine in the order.** A book's P&L under a scenario is linear in each
leg's quantity, because a quantity multiplies a price and nothing else. So one unit of the
proposed leg is priced once -- its scenario vector, its value and its stress P&Ls -- and every
hypothetical size is `base + s * quantity * unit`, exactly, with no revaluation. The only
non-linear step left is the quantile that turns a P&L vector into VaR, and that is cheap.

**Why the breaker has two thresholds and not one.** A size that breaks a limit is not the same
event as a book that already breaks it. The first is answered by shrinking the order to the
largest size that fits (``REDUCE_SIZE``); the second cannot be answered by any order, so every
order is refused until the book is reduced elsewhere (``CIRCUIT_BREAKER_TRIPPED``). Conflating
them lets a guard approve a small order into an insolvent book.

**What the latency number is.** ``compute_microseconds`` times the arithmetic from the parsed
order to the decision, not the HTTP round trip and not JSON encoding; those are measured by the
caller if it cares. The number is produced by the same code path that produced the decision, so
it cannot drift away from what it claims to time.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from ..riskengine import Book, Leg
from ..riskengine.engine import DEFAULT_STRESSES

APPROVED = "APPROVED"
REDUCE_SIZE = "REDUCE_SIZE"
CIRCUIT_BREAKER_TRIPPED = "CIRCUIT_BREAKER_TRIPPED"

#: Bisection stops at a relative resolution of 2**-12, which is finer than any lot size a
#: desk trades and costs twelve quantiles rather than an unbounded search.
_BISECTION_STEPS = 12


def _number(payload: Mapping[str, Any], key: str, default: float | None = None) -> float:
    value = payload.get(key, default)
    if value is None:
        raise ValueError(f"{key} is required")
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{key} must be a number, got {value!r}") from error
    if not math.isfinite(number):
        raise ValueError(f"{key} must be finite, got {value!r}")
    return number


@dataclass(frozen=True)
class Limits:
    """The fractions of the book's own value a position may risk."""

    max_var99_fraction: float = 0.05
    max_es95_fraction: float = 0.07
    max_stress_loss_fraction: float = 0.25
    max_order_notional_fraction: float = 0.25
    min_reduce_fraction: float = 0.10

    def __post_init__(self) -> None:
        fractions = {
            "max_var99_fraction": self.max_var99_fraction,
            "max_es95_fraction": self.max_es95_fraction,
            "max_stress_loss_fraction": self.max_stress_loss_fraction,
            "max_order_notional_fraction": self.max_order_notional_fraction,
            "min_reduce_fraction": self.min_reduce_fraction,
        }
        for name, value in fractions.items():
            if not 0.0 < value <= 1.0:
                raise ValueError(f"{name} must lie inside (0, 1], got {value}")

    def as_dict(self) -> dict[str, float]:
        return {
            "max_var99_fraction": self.max_var99_fraction,
            "max_es95_fraction": self.max_es95_fraction,
            "max_stress_loss_fraction": self.max_stress_loss_fraction,
            "max_order_notional_fraction": self.max_order_notional_fraction,
            "min_reduce_fraction": self.min_reduce_fraction,
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any] | None) -> Limits:
        if payload is None:
            return cls()
        known = set(cls.__dataclass_fields__)
        unknown = sorted(set(payload) - known)
        if unknown:
            raise ValueError(f"unknown limit(s): {unknown}")
        return cls(**{name: float(payload[name]) for name in known if name in payload})


def leg_from_order(order: Mapping[str, Any]) -> Leg:
    """One proposed trade, read strictly: a field this parser does not know is refused.

    A guard that silently ignores ``quantity`` misspelled as ``qty`` would approve a zero-size
    order and a caller would read that as a green light, so the parser is deliberately narrow.
    """
    kind = str(order.get("kind", "option")).lower()
    if kind not in {"spot", "option"}:
        raise ValueError(f"kind must be 'spot' or 'option', got {kind!r}")
    quantity = _number(order, "quantity")
    side = str(order.get("side", "")).lower()
    if side in {"buy", "sell"}:
        quantity = quantity if side == "buy" else -quantity
    elif side:
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    if quantity == 0.0:
        raise ValueError("quantity must be non-zero; a zero order needs no check")
    label = str(order.get("label") or f"proposed {kind}")
    if kind == "spot":
        return Leg(kind="spot", quantity=quantity, label=label)
    leg = Leg(
        kind="option",
        quantity=quantity,
        strike=_number(order, "strike"),
        is_call=str(order.get("type", "call")).lower() != "put",
        maturity=_number(order, "maturity"),
        volatility=_number(order, "volatility"),
        label=label,
    )
    leg.validate()
    return leg


def _sorted_quantile(ordered: np.ndarray, level: float) -> float:
    """The linear-interpolation quantile of an ascending array.

    Identical to ``numpy.quantile(values, level)`` -- the same two order statistics and the same
    interpolation -- on a vector that is already sorted, so both the 99% and the 95% tail come
    out of one sort. A test pins the equality on random input so the shortcut cannot drift from
    the definition it claims.
    """
    size = ordered.size
    if size == 0:
        return 0.0
    position = (size - 1) * level
    lower = int(math.floor(position))
    upper = min(lower + 1, size - 1)
    fraction = position - lower
    if lower == upper:
        return float(ordered[lower])
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction)


def _tails(ordered: np.ndarray, level: float) -> tuple[float, float]:
    """VaR and ES of an ascending loss vector, with the ES over the observed tail."""
    var = _sorted_quantile(ordered, level)
    tail = ordered[ordered >= var]
    return var, float(tail.mean()) if tail.size else var


def book_from_payload(payload: Mapping[str, Any]) -> Book:
    """A book read from the wire, with the same strictness as an order.

    ``spot`` is the level every leg is marked at; each leg is parsed by :func:`leg_from_order`,
    so a leg with no volatility is refused rather than defaulted.
    """
    spot = _number(payload, "spot")
    raw_legs = payload.get("legs")
    if not isinstance(raw_legs, (list, tuple)) or not raw_legs:
        raise ValueError("book.legs must be a non-empty list")
    legs: list[Leg] = []
    for index, raw in enumerate(raw_legs):
        if not isinstance(raw, Mapping):
            raise ValueError(f"book.legs[{index}] must be an object")
        legs.append(leg_from_order(raw))
    name = str(payload.get("name") or "client book")
    book = Book(name=name, spot=spot, legs=tuple(legs))
    book.validate()
    return book


class PretradeEngine:
    """A book, a frozen return window, and the arithmetic that answers one order at a time."""

    def __init__(self, book: Book, returns: np.ndarray, *, window: int = 250) -> None:
        self.book = book
        self.window = int(window)
        if self.window < 30:
            raise ValueError("the risk window needs at least 30 observations")
        sample = np.asarray(returns, dtype=np.float64)
        if sample.size < self.window:
            raise ValueError(
                f"the return history holds {sample.size} observations, the window needs "
                f"{self.window}"
            )
        self.trailing = sample[-self.window :]
        # Everything that depends only on the standing book is computed once per check; the
        # per-order part is one unit leg, priced once and scaled.
        self._stresses = tuple(DEFAULT_STRESSES)

    def _book_metrics(self, book: Book) -> dict[str, float]:
        greeks = book.greeks()
        return {key: float(value) for key, value in greeks.items()}

    def _stress_pnls(self, book: Book) -> list[float]:
        base = book.value()
        return [
            book.value(
                spot_scale=1.0 + case.spot_shock,
                volatility_scale=case.volatility_scale,
                rate_shift=case.rate_shift,
            )
            - base
            for case in self._stresses
        ]

    def check(
        self,
        order: Mapping[str, Any],
        limits: Limits | None = None,
        book: Book | None = None,
        equity: float | None = None,
    ) -> dict[str, Any]:
        """Decide one order against ``book`` (the standing book by default).

        A caller that supplies its own book makes the check stateless: a trading agent sends
        the positions it holds and the order it wants, and the answer does not depend on what
        the service replayed five seconds ago.
        """
        rules = limits or Limits()
        leg = leg_from_order(order)
        current = self.book if book is None else book
        current.validate()
        started = time.perf_counter_ns()

        trailing = self.trailing
        base_value = current.value()
        base_greeks = self._book_metrics(current)
        base_pnl = current.scenario_pnl(trailing, threads=1)
        base_stress = self._stress_pnls(current)

        unit_leg = replace(leg, quantity=1.0)
        unit_book = Book(name="proposal unit", spot=current.spot, legs=(unit_leg,))
        unit_value = unit_book.value()
        unit_pnl = unit_book.scenario_pnl(trailing, threads=1)
        unit_stress = self._stress_pnls(unit_book)
        unit_greeks = self._book_metrics(unit_book)

        requested = leg.quantity
        requested_notional = abs(requested * unit_value)
        base_notional_fraction = requested_notional / max(abs(base_value), 1e-12)

        def notional_fraction(scale: float) -> float:
            """The order's size against *capital*, scaled with the quantity it describes.

            Reading the requested notional here instead of the scaled one made the single-order
            limit independent of the size the bisection proposed: every candidate breached it,
            the search never found a feasible point, and the breaker tripped on an order it
            could have shrunk. A limit that cannot be satisfied by trading smaller is not a
            size limit.
            """
            return abs(requested * scale * unit_value) / capital

        capital = max(abs(equity) if equity else abs(base_value), 1e-12)

        def metrics_at(scale: float) -> dict[str, float]:
            quantity = requested * scale
            value = base_value + quantity * unit_value
            ordered = np.sort(-(base_pnl + quantity * unit_pnl))
            var99, es99 = _tails(ordered, 0.99)
            es95 = _tails(ordered, 0.95)[1]
            worst = min(
                base_stress[index] + quantity * unit_stress[index]
                for index in range(len(self._stresses))
            )
            denominator = capital
            return {
                "approved_fraction": scale,
                "book_value": value,
                "var99": var99,
                "es95": es95,
                "es99": es99,
                "var99_fraction": var99 / denominator,
                "es95_fraction": es95 / denominator,
                "worst_stress_pnl": worst,
                "worst_stress_fraction": -worst / denominator,
                "delta": base_greeks["delta"] + quantity * unit_greeks["delta"],
                "gamma": base_greeks["gamma"] + quantity * unit_greeks["gamma"],
                "vega": base_greeks["vega"] + quantity * unit_greeks["vega"],
                "theta": base_greeks["theta"] + quantity * unit_greeks["theta"],
                "rho": base_greeks["rho"] + quantity * unit_greeks["rho"],
            }

        def breaches(metrics: Mapping[str, float]) -> list[tuple[str, str]]:
            found: list[tuple[str, str]] = []
            if metrics["var99_fraction"] > rules.max_var99_fraction:
                found.append(
                    (
                        "var99",
                        f"VaR99 {metrics['var99_fraction']:.2%} of value exceeds the "
                        f"{rules.max_var99_fraction:.2%} limit",
                    )
                )
            if metrics["es95_fraction"] > rules.max_es95_fraction:
                found.append(
                    (
                        "es95",
                        f"ES95 {metrics['es95_fraction']:.2%} of value exceeds the "
                        f"{rules.max_es95_fraction:.2%} limit",
                    )
                )
            if metrics["worst_stress_fraction"] > rules.max_stress_loss_fraction:
                found.append(
                    (
                        "stress",
                        f"worst stress loss {metrics['worst_stress_fraction']:.2%} of value "
                        f"exceeds the {rules.max_stress_loss_fraction:.2%} limit",
                    )
                )
            fraction = notional_fraction(metrics["approved_fraction"])
            if fraction > rules.max_order_notional_fraction:
                found.append(
                    (
                        "notional",
                        f"the order's notional is {fraction:.2%} of capital, above the "
                        f"{rules.max_order_notional_fraction:.2%} single-order limit",
                    )
                )
            return found

        standing = metrics_at(0.0)
        standing_breaches = [reason for code, reason in breaches(standing) if code != "notional"]
        if standing_breaches:
            decision = CIRCUIT_BREAKER_TRIPPED
            approved = 0.0
            reasons = [
                "the standing book is already outside its limits, so no order can be approved: "
                + "; ".join(standing_breaches)
            ]
            evidence = standing
        else:
            full = metrics_at(1.0)
            full_breaches = [reason for _, reason in breaches(full)]
            if not full_breaches:
                decision = APPROVED
                approved = requested
                reasons = ["every limit holds at the requested size"]
                evidence = full
            else:
                low, high = 0.0, 1.0
                for _ in range(_BISECTION_STEPS):
                    middle = 0.5 * (low + high)
                    if breaches(metrics_at(middle)):
                        high = middle
                    else:
                        low = middle
                # The bisection assumes the breach set grows with size, which holds whenever the
                # order adds risk. The candidate it returns is re-tested rather than trusted:
                # an approval that the engine has not itself measured is exactly the property a
                # circuit breaker exists to deny.
                if low >= rules.min_reduce_fraction and not breaches(metrics_at(low)):
                    decision = REDUCE_SIZE
                    approved = requested * low
                    reasons = [
                        "the requested size breaches: " + "; ".join(full_breaches),
                        f"the largest size that fits is {low:.2%} of the request",
                    ]
                    evidence = metrics_at(low)
                else:
                    decision = CIRCUIT_BREAKER_TRIPPED
                    approved = 0.0
                    reasons = [
                        "no size above the minimum reduction fits: " + "; ".join(full_breaches),
                        f"the largest admissible size is {low:.2%} of the request, below the "
                        f"{rules.min_reduce_fraction:.2%} floor",
                    ]
                    evidence = full

        elapsed = (time.perf_counter_ns() - started) / 1000.0
        stress_rows = [
            {
                "name": case.name,
                "spot_shock": case.spot_shock,
                "volatility_scale": case.volatility_scale,
                "pnl": base_stress[index] + approved * unit_stress[index],
            }
            for index, case in enumerate(self._stresses)
        ]
        return {
            "decision": decision,
            "requested_quantity": requested,
            "approved_quantity": approved,
            "approved_fraction": approved / requested if requested else 0.0,
            "reasons": reasons,
            "limits": rules.as_dict(),
            "metrics": {key: float(value) for key, value in evidence.items()},
            "stress": stress_rows,
            "order": {
                "kind": leg.kind,
                "label": leg.label,
                "notional": requested_notional,
                "notional_fraction": base_notional_fraction,
            },
            "risk_capital": capital,
            "returns_window": int(self.trailing.size),
            "compute_microseconds": elapsed,
            "engine": "C++20 batch pricing, single-threaded per check",
        }
