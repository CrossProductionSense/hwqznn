"""The risk engine: closed-form tail tests, exact revaluation, and the three-state rule."""

from __future__ import annotations

import math

import numpy as np
import pytest
from quantrisk.riskengine import (
    Book,
    BookError,
    Leg,
    assess,
    christoffersen_independence,
    conformal_upper_bound,
    kupiec_pof,
    load_book,
    load_returns,
    rolling_var_backtest,
)


def sample_book() -> Book:
    return Book(
        name="test book",
        spot=100.0,
        legs=(
            Leg(kind="spot", quantity=100.0),
            Leg(
                kind="option",
                quantity=-200.0,
                strike=95.0,
                is_call=False,
                maturity=0.25,
                volatility=0.22,
                label="short put",
            ),
            Leg(
                kind="option",
                quantity=100.0,
                strike=110.0,
                is_call=True,
                maturity=0.25,
                volatility=0.18,
                label="long call",
            ),
        ),
    )


def test_a_spot_leg_is_worth_quantity_times_spot() -> None:
    book = Book(name="spot only", spot=50.0, legs=(Leg(kind="spot", quantity=10.0),))
    assert book.value() == pytest.approx(500.0)


def test_an_option_leg_without_a_volatility_is_refused(tmp_path) -> None:
    path = tmp_path / "book.json"
    path.write_text(
        '{"name": "x", "spot": 100, "legs": [{"kind": "option", "quantity": 1, '
        '"strike": 100, "maturity": 0.1}]}',
        encoding="utf-8",
    )
    with pytest.raises(BookError, match="no volatility"):
        load_book(path)


def test_stress_and_scenario_pnl_agree_on_one_shock() -> None:
    book = sample_book()
    through_scenarios = book.scenario_pnl(np.array([-0.10]))[0]
    stressed = book.value(spot_scale=0.90) - book.value()
    assert through_scenarios == pytest.approx(stressed, rel=1e-12)


def test_kupiec_matches_a_hand_computation() -> None:
    result = kupiec_pof(exceptions=13, observations=250, level=0.95)
    expected = -2.0 * (
        237 * math.log(0.95)
        + 13 * math.log(0.05)
        - 237 * math.log(237 / 250)
        - 13 * math.log(13 / 250)
    )
    assert result.statistic == pytest.approx(expected, rel=1e-12)
    assert result.p_value == pytest.approx(math.erfc(math.sqrt(expected / 2.0)), rel=1e-12)
    assert not result.rejects


def test_kupiec_rejects_when_every_day_breaches() -> None:
    result = kupiec_pof(exceptions=60, observations=250, level=0.95)
    assert result.rejects
    assert result.p_value < 1e-12


def test_christoffersen_rejects_clustering_and_accepts_an_independent_sequence() -> None:
    clustered = np.zeros(400, dtype=bool)
    clustered[200:220] = True
    assert christoffersen_independence(clustered, 0.95).rejects

    # A fixed pseudo-random sequence at roughly the nominal rate must not look dependent;
    # the seed is fixed so this is a reading, not a flaky draw.
    generator = np.random.default_rng(4)
    independent = generator.random(4000) < 0.05
    assert not christoffersen_independence(independent, 0.95).rejects


def test_the_conformal_bound_uses_the_finite_sample_rank() -> None:
    scores = np.arange(1.0, 101.0)
    bound = conformal_upper_bound(scores, level=0.95)
    assert bound.finite_sample_rank == 96  # ceil((100 + 1) * 0.95)
    assert bound.bound == 96.0
    assert bound.breached(97.0)
    assert not bound.breached(95.0)


def test_the_rolling_backtest_produces_one_forecast_per_usable_day() -> None:
    returns, _ = load_returns()
    book = sample_book()
    result = rolling_var_backtest(book, returns, window=250)
    assert result.forecasts == returns.size - 250
    assert 0 <= result.exceptions <= result.forecasts
    assert result.kupiec.observations == result.forecasts
    assert result.conformal.window == result.forecasts


def test_the_sample_book_is_assessed_with_real_numbers() -> None:
    returns, _ = load_returns()
    book = load_book("data/portfolios/spy_short_vol.json")
    assert book.value() > 0.0
    status = assess(book, returns)
    assert status.state in {"NORMAL", "ELEVATED", "MODEL_BREAKDOWN"}
    assert status.var_95 > 0.0
    assert status.es_95 >= status.var_95
    assert status.var_99 >= status.var_95
    assert status.monte_carlo_var_95 > 0.0
    assert set(status.stress) == {"2020 liquidity shock", "volatility doubles", "rates +100bp"}
    assert status.stress["2020 liquidity shock"] < status.stress["rates +100bp"]
    payload = status.as_dict()
    assert payload["backtest"]["forecasts"] > 0
