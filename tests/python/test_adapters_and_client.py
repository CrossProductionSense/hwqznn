# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""The client and the three adapters: what an outside trading stack actually receives.

The client is tested against a stubbed transport rather than a socket, because the property
worth pinning is the request it builds and the error it raises -- not that this machine can
bind a port. The adapters are tested against a stub client for the same reason: the question is
whether a reduction reaches the caller as a number it can resend, not whether a framework is
installed.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest
from quantrisk.client import GuardClientError, QuantRiskGuardClient

from examples.adapters import RiskGuard, guard_agent_trade, guard_tool_call


class _Response:
    def __init__(self, payload: dict[str, object]) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


def _decision(decision: str, approved: float, requested: float) -> dict[str, object]:
    return {
        "decision": decision,
        "approved_quantity": approved,
        "requested_quantity": requested,
        "metrics": {"var99_fraction": 0.01, "worst_stress_fraction": 0.05},
        "compute_microseconds": 210.0,
    }


class StubClient:
    def __init__(self, decision: str, approved: float, requested: float) -> None:
        self.payload = _decision(decision, approved, requested)
        self.seen: dict[str, object] = {}

    def check(self, order, **kwargs):
        self.seen = {"order": order, **kwargs}
        return self.payload


def test_the_client_builds_the_documented_check_request(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        captured["request"] = request
        captured["timeout"] = timeout
        return _Response(_decision("APPROVED", 10.0, 10.0))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = QuantRiskGuardClient("http://127.0.0.1:8000", timeout=3.0)
    decision = client.check({"kind": "spot", "quantity": 10}, equity=1_000_000.0)

    assert decision["decision"] == "APPROVED"
    request = captured["request"]
    assert isinstance(request, urllib.request.Request)
    assert request.full_url == "http://127.0.0.1:8000/api/v1/pretrade/check"
    assert json.loads(request.data) == {
        "order": {"kind": "spot", "quantity": 10},
        "equity": 1_000_000.0,
    }
    assert captured["timeout"] == 3.0


def test_an_error_status_is_a_named_error_carrying_the_service_detail(monkeypatch) -> None:
    def fake_urlopen(request: urllib.request.Request, timeout: float):
        raise urllib.error.HTTPError(
            request.full_url,
            400,
            "Bad Request",
            hdrs=None,
            fp=io.BytesIO(b'{"detail": "volatility is required"}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = QuantRiskGuardClient()
    with pytest.raises(GuardClientError) as caught:
        client.check({"kind": "spot", "quantity": 1})
    assert caught.value.status == 400
    assert caught.value.detail == "volatility is required"


def test_an_unreachable_service_says_so_instead_of_approving(monkeypatch) -> None:
    def fake_urlopen(request: urllib.request.Request, timeout: float):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = QuantRiskGuardClient("http://127.0.0.1:9")
    with pytest.raises(GuardClientError, match="unreachable"):
        client.health()
    with pytest.raises(GuardClientError):
        client.approved({"kind": "spot", "quantity": 1})


def test_the_tradingagents_hook_returns_the_size_the_router_may_send() -> None:
    client = StubClient("REDUCE_SIZE", -120.0, -400.0)
    result = guard_agent_trade(
        client,
        {"action": "SELL", "quantity": 400, "ticker": "SPY"},
        spot=500.0,
        positions={"SPY": 2500},
        equity=1_000_000.0,
    )
    assert result["allowed"] is False
    assert result["approved_size"] == pytest.approx(-120.0)
    assert "resubmit at the approved size" in result["message"]
    assert client.seen["order"] == {"kind": "spot", "quantity": -400.0, "label": "SELL SPY"}
    assert client.seen["book"]["legs"] == [{"kind": "spot", "quantity": 2500.0, "label": "SPY"}]


def test_a_buy_proposal_is_signed_for_the_guard() -> None:
    client = StubClient("APPROVED", 75.0, 75.0)
    result = guard_agent_trade(client, {"action": "BUY", "quantity": 75}, spot=500.0)
    assert result["allowed"] is True
    assert client.seen["order"]["quantity"] == 75.0
    assert result["message"] == "the order fits every limit"


def test_the_backtrader_guard_translates_a_reduction_into_the_size_to_send() -> None:
    client = StubClient("REDUCE_SIZE", -40.0, -200.0)
    guard = RiskGuard(client, equity=250_000.0, positions={"SPY": 100})
    result = guard.pre_order(size=-200, price=500.0)
    assert result["decision"] == "REDUCE_SIZE"
    assert result["allowed"] is False
    assert result["approved_size"] == pytest.approx(40.0)
    assert result["requested_size"] == -200.0
    assert client.seen["equity"] == pytest.approx(250_000.0)

    guard.update(equity=300_000.0)
    assert guard.equity == pytest.approx(300_000.0)


def test_the_llm_wrapper_tells_the_model_what_to_do_next() -> None:
    reduced = StubClient("REDUCE_SIZE", 15.0, 100.0)
    result = guard_tool_call(
        reduced,
        "place_order",
        {"symbol": "SPY", "side": "buy", "quantity": 100},
        spot=500.0,
        positions=[{"kind": "spot", "quantity": 10, "label": "SPY"}],
        equity=100_000.0,
    )
    assert result["handled"] is True
    assert result["execute"] is False
    assert "call the tool again with the approved quantity" in result["tool_result"]["status"]
    assert reduced.seen["order"]["quantity"] == 100.0

    blocked = StubClient("CIRCUIT_BREAKER_TRIPPED", 0.0, 100.0)
    refused = guard_tool_call(
        blocked, "execute_trade", {"symbol": "SPY", "side": "sell", "qty": 100}, spot=500.0
    )
    assert "blocked by the circuit breaker" in refused["tool_result"]["status"]
    assert blocked.seen["order"]["quantity"] == -100.0


def test_a_non_order_tool_is_left_alone() -> None:
    client = StubClient("APPROVED", 1.0, 1.0)
    result = guard_tool_call(client, "get_news", {"symbol": "SPY"}, spot=500.0)
    assert result == {
        "handled": False,
        "execute": False,
        "tool_result": {"status": "not an order tool"},
    }
    assert client.seen == {}
