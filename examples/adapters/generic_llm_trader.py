"""Any LLM trader: give the model a tool result it can act on, not a boolean it can ignore.

Language-model trading loops call tools such as ``place_order(symbol, side, quantity)`` and
then narrate the result. A guard bolted on after the fact changes nothing: by the time the
order exists, the decision is made. This adapter sits *inside* the tool call and returns a
structured result the model must read -- including the largest size that fits -- so a
reduction becomes a new attempt at the approved size rather than a failed trade.

Unknown tool names are passed through untouched (``handled: false``) so an agent's other tools
keep working; a known order tool that carries no quantity is refused with a named error rather
than silently approved.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

ORDER_TOOLS = frozenset({"place_order", "submit_order", "execute_trade", "trade", "order"})


def _signed_quantity(arguments: Mapping[str, Any]) -> tuple[float, str]:
    side = str(arguments.get("side") or arguments.get("action") or "").lower()
    quantity = arguments.get("quantity", arguments.get("qty", arguments.get("size")))
    if quantity is None:
        raise ValueError("the order tool call carries no quantity")
    size = float(quantity)
    if side in {"sell", "short"}:
        size = -abs(size)
    elif side in {"buy", "long"}:
        size = abs(size)
    return size, side


def guard_tool_call(
    client: Any,
    tool_name: str,
    arguments: Mapping[str, Any],
    *,
    spot: float,
    positions: Sequence[Mapping[str, Any]] = (),
    equity: float | None = None,
) -> dict[str, Any]:
    """Wrap one tool call; returns the tool result an agent should consume."""
    if tool_name not in ORDER_TOOLS:
        return {"handled": False, "execute": False, "tool_result": {"status": "not an order tool"}}
    quantity, side = _signed_quantity(arguments)
    symbol = str(arguments.get("symbol") or arguments.get("ticker") or "SPY")
    order = {"kind": "spot", "quantity": quantity, "label": f"{side or 'order'} {symbol}"}
    book = (
        {"spot": float(spot), "legs": list(positions), "name": "agent portfolio"}
        if positions
        else None
    )
    decision = client.check(order, book=book, equity=equity)
    approved = float(decision["approved_quantity"])
    execute = decision["decision"] == "APPROVED"
    if execute:
        status = f"accepted: {approved:.4g} units of {symbol}"
    elif decision["decision"] == "REDUCE_SIZE":
        status = (
            f"reduced: {abs(approved):.4g} of {abs(quantity):.4g} units of {symbol} fit the "
            "limits; call the tool again with the approved quantity or stop"
        )
    else:
        status = (
            "blocked by the circuit breaker: the portfolio is outside its limits; reduce "
            "existing positions before opening new ones"
        )
    return {
        "handled": True,
        "execute": execute,
        "tool_result": {
            "status": status,
            "decision": decision["decision"],
            "approved_quantity": approved,
            "requested_quantity": quantity,
            "metrics": decision["metrics"],
            "compute_microseconds": decision["compute_microseconds"],
        },
    }
