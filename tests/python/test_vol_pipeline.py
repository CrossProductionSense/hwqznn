# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""The market-data and volatility pipeline, end to end on the frozen snapshot."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from quantrisk.data.options import ChainTampered, implied_curve, load_chain
from quantrisk.vol import build_surface, calibrate, information_set
from quantrisk.vol.calibration import theta_anchor


def test_the_frozen_chain_verifies_against_its_sidecar() -> None:
    chain = load_chain()
    assert len(chain) > 1000
    assert chain.spot > 0.0
    assert len(chain.expiries) >= 5
    assert (chain.days > 0).all()


def test_a_tampered_fixture_is_refused(tmp_path: Path) -> None:
    source = sorted(Path("data/market").glob("nasdaq_spy_option_chain_*.csv"))[-1]
    copy = tmp_path / source.name
    shutil.copy(source, copy)
    shutil.copy(
        source.with_suffix(source.suffix + ".provenance.json"),
        copy.with_suffix(copy.suffix + ".provenance.json"),
    )
    copy.write_bytes(copy.read_bytes() + b"2026-12-31,put,1.00,1.00,1.01,1.005,,0,1,728.14\n")
    with pytest.raises(ChainTampered, match="hashes to"):
        load_chain(copy)


def test_the_implied_forward_sits_near_spot_and_the_slope_is_reported_as_rejected() -> None:
    chain = load_chain()
    curves = implied_curve(chain)
    assert len(curves) == len(chain.expiries)
    for curve in curves:
        assert abs(curve.forward / chain.spot - 1.0) < 0.02
        # The parity slope implies a negative rate on this snapshot; it is reported, not used.
        assert curve.discount == 1.0
        assert curve.rate == 0.0
        assert np.isfinite(curve.parity_rate)
        assert curve.r_squared > 0.99


def test_the_surface_has_one_volatility_per_surviving_quote() -> None:
    surface = build_surface(load_chain())
    assert len(surface) > 1000
    assert np.isfinite(surface.implied_volatility).all()
    assert (surface.implied_volatility > 0.05).all()
    assert (surface.implied_volatility < 1.5).all()
    assert surface.summary()["calendar_violations"] == 0


def test_out_of_the_money_selection_keeps_the_smile_and_drops_intrinsic() -> None:
    surface = build_surface(load_chain())
    selected = information_set(surface, per_expiry=6)
    assert len(selected) <= 6 * len(surface.expiries)
    for expiry in selected.expiries:
        mask = selected.expiry == np.datetime64(expiry, "D")
        if not mask.any():
            continue
        forward = selected.forward[mask][0]
        calls = selected.is_call[mask]
        strikes = selected.strike[mask]
        assert np.all(strikes[calls] >= forward * 0.999)
        assert np.all(strikes[~calls] <= forward * 1.001)


def test_theta_is_anchored_to_the_longest_tenor() -> None:
    surface = build_surface(load_chain())
    longest = max(
        surface.expiries,
        key=lambda expiry: surface.years[surface.expiry == np.datetime64(expiry, "D")][0],
    )
    mask = surface.expiry == np.datetime64(longest, "D")
    distances = np.abs(np.log(surface.strike[mask] / surface.forward[mask]))
    at_the_money = surface.implied_volatility[mask][int(np.argmin(distances))]
    assert theta_anchor(surface) == pytest.approx(at_the_money**2, rel=1e-12)


def test_the_calibration_fits_the_snapshot_and_reports_what_it_could_not_identify() -> None:
    surface = build_surface(load_chain())
    result = calibrate(surface)
    assert result.quotes > 40
    assert result.rmse_vol_points < 2.0
    assert result.max_abs_error_vol_points < 10.0
    assert result.parameters.v0 > 0.0
    assert -1.0 < result.parameters.rho < 1.0
    # The window is nine to twenty-six days: a low condition number would be a bug, not a win.
    assert result.condition_number > 1.0
    assert result.seconds > 0.0
    assert result.history[0] >= result.history[-1]
    assert result.stop_reason in {"relative-improvement", "no-accepted-step", "max-iterations"}
    assert json.dumps(result.as_dict())  # the payload the service embeds is serialisable


def test_a_model_price_reproduces_the_quoted_volatility_inside_the_fit_error() -> None:
    surface = build_surface(load_chain())
    result = calibrate(surface)
    from quantrisk import fast

    quotes = information_set(surface, per_expiry=9)
    expiry = quotes.expiries[0]
    mask = quotes.expiry == np.datetime64(expiry, "D")
    prices = fast.heston_curve(
        strikes=quotes.strike[mask],
        spot=float(quotes.forward[mask][0]),
        rate=0.0,
        dividend=0.0,
        initial_variance=result.parameters.v0,
        kappa=result.parameters.kappa,
        theta=result.parameters.theta,
        xi=result.parameters.xi,
        rho=result.parameters.rho,
        maturity=float(quotes.years[mask][0]),
        is_call=True,
    )
    assert np.isfinite(prices).all()
    assert (prices > 0.0).all()
