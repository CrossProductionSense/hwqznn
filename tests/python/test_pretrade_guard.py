# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""The pre-trade guard: three decisions, each one measured rather than asserted.

The properties pinned here are the ones a trading client would rely on: an approval is inside
every limit, a reduction is itself a size the engine re-checked, and a book already outside its
limits refuses every order instead of approving a small one into it. The latency claim is
checked only for sanity -- the measured number is published by the benchmark -- because a wall
clock assertion on a shared CI runner would fail for the machine's reasons, not the code's.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from quantrisk.riskengine import load_book, load_returns
from quantrisk.service.pretrade import (
    APPROVED,
    CIRCUIT_BREAKER_TRIPPED,
    REDUCE_SIZE,
    Limits,
    PretradeEngine,
    _sorted_quantile,
    book_from_payload,
    leg_from_order,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_BOOK = REPO_ROOT / "data" / "portfolios" / "spy_short_vol.json"


@pytest.fixture(scope="module")
def engine() -> PretradeEngine:
    book = load_book(DEMO_BOOK)
    returns, _ = load_returns()
    return PretradeEngine(book, returns)


@pytest.fixture(scope="module")
def small_book():
    book = load_book(DEMO_BOOK)
    return book_from_payload(
        {
            "name": "reduced demo book",
            "spot": book.spot,
            "legs": [
                {"kind": "spot", "quantity": 400},
                {
                    "kind": "option",
                    "type": "put",
                    "strike": 700.0,
                    "quantity": -800,
                    "maturity": 0.071233,
                    "volatility": 0.217283,
                },
            ],
        }
    )


def _order(quantity: float) -> dict[str, object]:
    return {
        "kind": "option",
        "side": "sell",
        "quantity": quantity,
        "strike": 690.0,
        "type": "put",
        "maturity": 0.08,
        "volatility": 0.235,
    }


def test_the_guard_reaches_all_three_decisions_on_a_real_book(engine, small_book) -> None:
    approved = engine.check(_order(50), book=small_book, equity=1_500_000.0)
    reduced = engine.check(_order(800), book=small_book, equity=1_500_000.0)
    tripped = engine.check(_order(20_000), book=small_book, equity=1_500_000.0)

    assert approved["decision"] == APPROVED
    assert approved["approved_quantity"] == pytest.approx(-50.0)
    assert all(
        result["decision"] in {APPROVED, REDUCE_SIZE, CIRCUIT_BREAKER_TRIPPED}
        for result in (approved, reduced, tripped)
    )
    assert reduced["decision"] == REDUCE_SIZE
    assert 0.0 < abs(reduced["approved_quantity"]) < 800.0
    assert tripped["decision"] == CIRCUIT_BREAKER_TRIPPED
    assert tripped["approved_quantity"] == 0.0
    assert all(result["compute_microseconds"] > 0.0 for result in (approved, reduced, tripped))
    assert all(result["compute_microseconds"] < 20_000.0 for result in (approved, reduced, tripped))


def test_a_reduced_size_is_re_measured_and_passes_the_limits(engine, small_book) -> None:
    """The bisection's answer is re-tested by the same rule that rejected the request.

    An approval the guard has not itself measured is the property a circuit breaker exists to
    deny, so the reduced quantity is fed back as its own order and must come out APPROVED.
    """
    reduced = engine.check(_order(800), book=small_book, equity=1_500_000.0)
    approved_quantity = abs(float(reduced["approved_quantity"]))
    again = engine.check(_order(approved_quantity), book=small_book, equity=1_500_000.0)
    assert again["decision"] == APPROVED, again["reasons"]
    assert again["metrics"]["var99_fraction"] <= reduced["limits"]["max_var99_fraction"]
    assert (
        again["metrics"]["worst_stress_fraction"] <= reduced["limits"]["max_stress_loss_fraction"]
    )


def test_a_standing_book_outside_its_limits_refuses_every_order(engine) -> None:
    """The demo book loses more than its value under the 2020 stress, so no size can be approved."""
    result = engine.check(_order(1), equity=1_500_000.0)
    assert result["decision"] == CIRCUIT_BREAKER_TRIPPED
    assert result["approved_quantity"] == 0.0
    assert "standing book" in result["reasons"][0]
    assert result["metrics"]["worst_stress_fraction"] > result["limits"]["max_stress_loss_fraction"]


def test_the_order_and_the_limits_are_parsed_strictly() -> None:
    with pytest.raises(ValueError, match="volatility"):
        leg_from_order({"kind": "option", "quantity": 1, "strike": 700.0, "maturity": 0.1})
    with pytest.raises(ValueError, match="non-zero"):
        leg_from_order({"kind": "spot", "quantity": 0.0})
    with pytest.raises(ValueError, match="unknown limit"):
        Limits.from_payload({"max_var99_fraction": 0.1, "max_leverage": 3.0})
    with pytest.raises(ValueError, match="0, 1"):
        Limits(max_var99_fraction=1.5)


def test_the_sorted_quantile_is_the_definition_numpy_uses() -> None:
    generator = np.random.default_rng(11)
    values = np.sort(generator.normal(size=251))
    for level in (0.95, 0.99, 0.5, 0.0, 1.0):
        assert _sorted_quantile(values, level) == pytest.approx(
            float(np.quantile(values, level)), rel=0, abs=1e-15
        )


def test_the_stress_rows_are_the_scenarios_the_engine_publishes(engine, small_book) -> None:
    result = engine.check(_order(50), book=small_book, equity=1_500_000.0)
    names = {row["name"] for row in result["stress"]}
    assert "2020 liquidity shock" in names
    assert len(result["stress"]) >= 3
    assert result["risk_capital"] == pytest.approx(1_500_000.0)


def test_the_guard_is_serialisable_as_the_service_returns_it(engine, small_book) -> None:
    """The response crosses JSON on the way to a client, so it must survive the trip intact."""
    result = engine.check(_order(50), book=small_book, equity=1_500_000.0)
    round_tripped = json.loads(json.dumps(result))
    assert round_tripped["decision"] == result["decision"]
    assert round_tripped["metrics"]["var99"] == pytest.approx(result["metrics"]["var99"])
