# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""TradingAgents: a one-call hook between an agent's proposal and the order router.

TradingAgents-style graphs decide a direction and a size inside a language-model node and then
hand that decision to an execution layer. The safe place to interrupt them is exactly there:
after the proposal exists, before it becomes an order. This module is that interrupt.

It is deliberately not a wrapper around the framework. A wrapper would pin a version and a
class hierarchy; a *hook* takes a client and a proposal, returns a decision, and can be called
from any node the framework exposes. The caller decides what to do with a reduction -- most
agents should re-prompt with the approved size, which is why the result carries both the
decision and the number.

``positions`` uses the same shape as the book payload: ``{"spot": level, "legs": [...]}``. An
agent's portfolio is generally spot-only, so :func:`spot_book` builds that payload from a
mapping of ticker to share count when the caller has nothing richer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def spot_book(spot: float, positions: Mapping[str, float]) -> dict[str, Any]:
    """A spot-only book payload from a ticker-to-shares mapping, skipping empty positions."""
    legs = [
        {"kind": "spot", "quantity": float(quantity), "label": str(ticker)}
        for ticker, quantity in positions.items()
        if float(quantity) != 0.0
    ]
    return {"spot": float(spot), "legs": legs, "name": "agent portfolio"}


def _order_from_proposal(proposal: Mapping[str, Any]) -> dict[str, Any]:
    action = str(proposal.get("action") or proposal.get("side") or "").upper()
    if action not in {"BUY", "SELL"}:
        raise ValueError(f"the proposal's action must be BUY or SELL, got {action!r}")
    quantity = proposal.get("quantity", proposal.get("qty"))
    if quantity is None:
        raise ValueError("the proposal carries no quantity")
    signed = float(quantity) if action == "BUY" else -float(quantity)
    return {
        "kind": "spot",
        "quantity": signed,
        "label": f"{action} {proposal.get('ticker') or proposal.get('symbol') or 'SPY'}",
    }


def guard_agent_trade(
    client: Any,
    proposal: Mapping[str, Any],
    *,
    spot: float,
    positions: Mapping[str, float] | Sequence[Mapping[str, Any]] = (),
    equity: float | None = None,
) -> dict[str, Any]:
    """Check an agent's trade proposal and return the decision it must obey.

    The result's ``allowed`` flag is the only field a router should branch on; ``approved_size``
    is what a re-prompt should ask for, and ``message`` is written for the agent to read.
    """
    order = _order_from_proposal(proposal)
    if isinstance(positions, Mapping):
        book = spot_book(spot, positions)
    else:
        book = {"spot": float(spot), "legs": list(positions), "name": "agent portfolio"}
    decision = client.check(order, book=book if book["legs"] else None, equity=equity)
    approved = float(decision["approved_quantity"])
    allowed = decision["decision"] == "APPROVED"
    if decision["decision"] == "REDUCE_SIZE":
        message = (
            f"the guard reduced the order from {order['quantity']:.4g} to {approved:.4g} units; "
            "resubmit at the approved size or do nothing"
        )
    elif decision["decision"] == "CIRCUIT_BREAKER_TRIPPED":
        message = (
            "the circuit breaker refuses every order: the portfolio is already outside its "
            "limits and must be reduced before trading resumes"
        )
    else:
        message = "the order fits every limit"
    return {
        "allowed": allowed,
        "decision": decision["decision"],
        "approved_size": approved,
        "requested_size": float(order["quantity"]),
        "message": message,
        "metrics": decision["metrics"],
        "compute_microseconds": decision["compute_microseconds"],
    }
