# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""The service's contract: routes, payload shape, and the replay advancing on real sessions."""

from __future__ import annotations

import importlib.util

import pytest

# A module-level `importorskip` would remove three tests from the collected total wherever
# the service extra is absent -- which is every CI lane -- and the published offline count
# would then depend on the machine that measured it (555 here, 552 on the runner). A skip
# marker keeps them collected everywhere and skipped where the framework is missing.
FASTAPI_AVAILABLE = importlib.util.find_spec("fastapi") is not None
requires_fastapi = pytest.mark.skipif(
    not FASTAPI_AVAILABLE, reason="the service extra is not installed"
)


@requires_fastapi
def test_the_app_exposes_the_documented_surface() -> None:
    from quantrisk.service import create_app

    application = create_app()
    paths = {getattr(route, "path", None) for route in application.routes}
    assert {
        "/health",
        "/api/v1/price",
        "/api/v1/portfolio/risk",
        "/api/v1/vol-surface",
        "/api/v1/stress-test",
        "/api/v1/pretrade/check",
        "/api/v1/pretrade/limits",
        "/api/v1/strategy/audit",
        "/api/v1/shock-replay",
        "/ws/risk",
        "/",
    } <= paths


@requires_fastapi
def test_the_replay_advances_on_frozen_sessions_and_revalues_the_book() -> None:
    from quantrisk.service.app import RiskService

    service = RiskService.build()
    first = service.replay.frame()
    second = service.replay.frame()

    assert second.session > first.session
    assert second.index == first.index + 1
    assert second.spot != first.spot
    assert second.var_95 > 0.0
    assert set(second.greeks) >= {"value", "delta", "gamma", "vega", "theta", "rho"}
    assert service.baseline["state"] in {"NORMAL", "ELEVATED", "MODEL_BREAKDOWN"}
    assert service.baseline["backtest"]["forecasts"] > 0
    assert len(service.surface_payload["points"]) > 100
    assert service.surface_payload["calibration"]["parameters"]["v0"] > 0.0


@requires_fastapi
def test_the_tape_rewinds_instead_of_compounding_its_last_session() -> None:
    """A finite tape that keeps applying its last return produces a spot no session produced."""
    from quantrisk.service.app import RiskService

    service = RiskService.build()
    replay = service.replay
    replay.index = replay.returns.size  # one frame past the end
    replay.spot = service.book.spot * 3.0

    frame = replay.frame()

    first_session = str(replay.sessions[replay.start])
    assert frame.session.isoformat() == first_session
    # Back at the start of the tape, so the spot is the starting level plus one session's move,
    # not three times the book's level compounded by a repeated return.
    assert abs(frame.spot / service.book.spot - 1.0) < 0.10


@requires_fastapi
def test_the_three_new_endpoints_answer_without_a_socket() -> None:
    """The route bodies are called directly, so the contract is checked without a test client.

    ``httpx`` is not a dependency of this repository, and adding one to test three handlers would
    put a second HTTP stack in the lockfile. Starlette resolves a handler's parameters itself, so
    calling the endpoint with the payload it would have received exercises the same code the
    server runs, minus framing.
    """
    from quantrisk.service import create_app

    application = create_app()
    routes = {getattr(route, "path", None): route for route in application.routes}

    limits = routes["/api/v1/pretrade/limits"].endpoint()
    assert limits["defaults"]["max_var99_fraction"] > 0.0
    assert "CIRCUIT_BREAKER_TRIPPED" in limits["decisions"]

    decision = routes["/api/v1/pretrade/check"].endpoint(
        {
            "order": {
                "kind": "option",
                "side": "sell",
                "quantity": 50,
                "strike": 690.0,
                "type": "put",
                "maturity": 0.08,
                "volatility": 0.235,
            },
            "book": {
                "spot": 728.14,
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
            },
            "equity": 1_500_000.0,
        }
    )
    assert decision["decision"] in {"APPROVED", "REDUCE_SIZE", "CIRCUIT_BREAKER_TRIPPED"}
    assert decision["compute_microseconds"] > 0.0

    audit = routes["/api/v1/strategy/audit"].endpoint(
        {"source": "signal = frame['close'].shift(-1)\n", "filename": "probe.py"}
    )
    assert audit["audit"]["verdict"] == "LEAKY"
    assert audit["audit"]["findings"][0]["line"] == 1

    replay = routes["/api/v1/shock-replay"].endpoint()
    assert replay["schema"] == "quantrisk-shock-survival/1"
    assert replay["arms"]["unprotected"]["ruined"] is True
    assert replay["arms"]["protected"]["ruined"] is False
