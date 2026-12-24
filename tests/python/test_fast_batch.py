# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""The batch kernel: same numbers as the scalar path, at any thread count."""

from __future__ import annotations

import numpy as np
import pytest
import quantrisk
from quantrisk import fast
from quantrisk._quantrisk import ValidationError


def book(size: int = 512, seed: int = 7) -> dict[str, np.ndarray]:
    generator = np.random.default_rng(seed)
    spot = generator.uniform(80.0, 120.0, size)
    return {
        "spot": spot,
        "strike": spot * generator.uniform(0.8, 1.2, size),
        "rate": np.full(size, 0.03),
        "dividend": np.full(size, 0.01),
        "volatility": generator.uniform(0.1, 0.6, size),
        "maturity": generator.uniform(0.05, 2.0, size),
        "is_call": generator.random(size) > 0.5,
    }


def scalar_price(columns: dict[str, np.ndarray], index: int) -> float:
    option = quantrisk.BlackScholes(
        spot=float(columns["spot"][index]),
        strike=float(columns["strike"][index]),
        rate=float(columns["rate"][index]),
        vol=float(columns["volatility"][index]),
        maturity=float(columns["maturity"][index]),
        dividend_yield=float(columns["dividend"][index]),
    )
    return option.call_price() if columns["is_call"][index] else option.put_price()


def test_the_batch_price_is_the_scalar_price() -> None:
    columns = book(256)
    prices = fast.price_options(**columns)
    for index in range(prices.size):
        assert prices[index] == scalar_price(columns, index)


def test_the_schedule_does_not_change_the_answer() -> None:
    columns = book(5000)
    single = fast.greeks(**columns, threads=1)
    many = fast.greeks(**columns, threads=8)
    for name in ("price", "delta", "gamma", "vega", "theta", "rho"):
        assert np.array_equal(single[name], many[name]), f"{name} moved with the thread count"


def test_the_terminal_simulation_is_reproducible_at_any_thread_count() -> None:
    arguments = {
        "spot": 100.0,
        "rate": 0.03,
        "dividend": 0.0,
        "volatility": 0.2,
        "maturity": 1.0,
        "paths": 200_000,
        "seed": 11,
    }
    single = fast.simulate_terminal(**arguments, threads=1)
    many = fast.simulate_terminal(**arguments, threads=8)
    assert np.array_equal(single, many)
    assert single.size == 200_000


def test_the_monte_carlo_estimate_is_consistent_with_the_closed_form() -> None:
    estimate = fast.price_european_mc(
        spot=100.0,
        strike=105.0,
        rate=0.03,
        dividend=0.0,
        volatility=0.2,
        maturity=1.0,
        is_call=True,
        paths=400_000,
        seed=3,
    )
    analytic = quantrisk.BlackScholes(
        spot=100.0, strike=105.0, rate=0.03, vol=0.2, maturity=1.0
    ).call_price()
    assert abs(estimate["price"] - analytic) < 4.0 * estimate["standard_error"]


def test_the_facade_copies_once_at_the_edge_and_the_binding_refuses_to() -> None:
    """Two layers, two contracts: the facade converts, the kernel never does it silently."""
    columns = book(64)
    strided = np.zeros(columns["spot"].size * 2)[::2]
    strided[:] = columns["spot"]
    assert not strided.flags["C_CONTIGUOUS"]

    # The facade documents that it converts at the caller's edge, and does.
    assert np.allclose(
        fast.price_options(**{**columns, "spot": strided}), fast.price_options(**columns)
    )
    # The binding underneath refuses instead of hiding the copy.
    with pytest.raises(ValueError, match="C-contiguous"):
        quantrisk._quantrisk.fast.price_batch(
            strided,
            columns["strike"],
            columns["rate"],
            columns["dividend"],
            columns["volatility"],
            columns["maturity"],
            columns["is_call"].astype(np.uint8),
        )


def test_a_non_float_array_is_refused_with_the_conversion_named() -> None:
    columns = book(32)
    with pytest.raises(TypeError):
        quantrisk._quantrisk.fast.price_batch(
            columns["spot"].astype(np.float32),
            columns["strike"],
            columns["rate"],
            columns["dividend"],
            columns["volatility"],
            columns["maturity"],
            columns["is_call"].astype(np.uint8),
        )


def test_a_domain_violation_names_the_record() -> None:
    columns = book(8)
    columns["volatility"] = columns["volatility"].copy()
    columns["volatility"][3] = -1.0
    with pytest.raises(ValidationError, match="record 3"):
        fast.price_options(**columns)


def test_heston_reduces_to_black_scholes_when_vol_of_vol_vanishes() -> None:
    market = {
        "spot": 100.0,
        "rate": 0.03,
        "dividend": 0.01,
        "initial_variance": 0.04,
        "kappa": 2.0,
        "theta": 0.04,
        "xi": 1e-3,
        "rho": -0.5,
        "maturity": 1.25,
    }
    for strike in (80.0, 100.0, 120.0):
        heston = fast.heston_price(**market, strike=strike, is_call=True)
        black = quantrisk.BlackScholes(
            spot=100.0, strike=strike, rate=0.03, vol=0.2, maturity=1.25, dividend_yield=0.01
        ).call_price()
        assert heston == pytest.approx(black, abs=3e-3)


def test_implied_volatility_round_trips() -> None:
    price = quantrisk.BlackScholes(
        spot=100.0, strike=105.0, rate=0.03, vol=0.23, maturity=0.75, dividend_yield=0.01
    ).call_price()
    recovered = fast.implied_volatility(
        price=np.array([price]),
        spot=np.array([100.0]),
        strike=np.array([105.0]),
        rate=np.array([0.03]),
        dividend=np.array([0.01]),
        maturity=np.array([0.75]),
        is_call=np.array([True]),
    )
    assert recovered[0] == pytest.approx(0.23, abs=1e-9)


def test_greek_aggregation_matches_a_manual_sum() -> None:
    columns = book(16)
    batch = fast.greeks(**columns)
    quantity = np.linspace(-3.0, 3.0, 16)
    aggregate = fast.aggregate_greeks(book=batch, quantity=quantity, spot=columns["spot"])
    assert aggregate["delta"] == pytest.approx(float(np.sum(quantity * batch["delta"])), rel=1e-13)
    assert aggregate["vega"] == pytest.approx(float(np.sum(quantity * batch["vega"])), rel=1e-13)
