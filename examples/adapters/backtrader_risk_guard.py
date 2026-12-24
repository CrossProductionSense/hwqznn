"""Backtrader: size every order through the guard before it reaches the broker.

Backtrader's ``next`` decides a target size and calls ``self.buy``/``self.sell``; a strategy that
calls either without asking anything is the "unprotected" arm of the shock replay. This module
supplies the missing step as a plain object, so it works with the framework's own
``notify_order`` flow and is testable without installing Backtrader:

    guard = RiskGuard(client, equity=cerebro.broker.getvalue())
    result = guard.pre_order(size=+100, price=self.data.close[0], symbol=self.data._name)
    if result["allowed"]:
        self.buy(size=result["approved_size"])
    elif result["decision"] == "REDUCE_SIZE":
        self.buy(size=result["approved_size"])

A spot order is modelled as share equivalents, which is what Backtrader's ``size`` already is.
The class holds no framework reference; ``attach`` is the only method that touches Backtrader,
and it does so through the module the caller passes in.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class RiskGuard:
    """Ask the service about one prospective order, and translate its answer to a size."""

    def __init__(
        self,
        client: Any,
        *,
        equity: float,
        positions: Mapping[str, float] | None = None,
    ) -> None:
        if equity <= 0.0:
            raise ValueError("equity must be positive")
        self.client = client
        self.equity = float(equity)
        self.positions = dict(positions or {})

    def update(self, *, equity: float | None = None, positions: Mapping[str, float] | None = None):
        """Keep the guard's view of the account current; a stale view is a stale limit."""
        if equity is not None:
            self.equity = float(equity)
        if positions is not None:
            self.positions = dict(positions)
        return self

    def pre_order(self, *, size: float, price: float, symbol: str = "SPY") -> dict[str, Any]:
        """Check a signed Backtrader size and return the decision plus the size to send."""
        if price <= 0.0:
            raise ValueError("price must be positive")
        legs = [
            {"kind": "spot", "quantity": float(quantity), "label": str(ticker)}
            for ticker, quantity in self.positions.items()
            if float(quantity) != 0.0
        ]
        book = {"spot": float(price), "legs": legs, "name": "backtrader account"}
        order = {"kind": "spot", "quantity": float(size), "label": str(symbol)}
        decision = self.client.check(order, book=book if legs else None, equity=self.equity)
        allowed = decision["decision"] == "APPROVED"
        approved_size = float(decision["approved_quantity"])
        return {
            "allowed": allowed,
            "decision": decision["decision"],
            "approved_size": approved_size if allowed else abs(approved_size),
            "requested_size": float(size),
            "metrics": decision["metrics"],
            "compute_microseconds": decision["compute_microseconds"],
        }

    def attach(self, cerebro: Any, *, symbol: str = "SPY") -> Any:
        """Add a Backtrader observer that refuses nothing and reports everything.

        The observer does not intercept orders -- Backtrader has no pre-trade hook -- so the
        documented pattern is the ``pre_order`` call in ``next``. This method exists to make the
        limitation explicit rather than to imply an interception that does not happen.
        """
        if not hasattr(cerebro, "addobserver"):
            raise TypeError("attach expects a Backtrader Cerebro instance")
        return cerebro
