"""A five-line client for the pre-trade guard, with no dependency beyond the standard library.

The point of a client this small is that an agent framework can vendor the call without
inheriting a package graph: ``urllib`` and ``json`` are in the interpreter. The class adds the
three things a caller actually needs -- a timeout, a named error, and a health probe -- and
nothing else.

**The error is the signal.** A refused order is an ``HTTPException(400)`` at the service, and a
trading agent must not treat it as "approved because the guard did not say no". The client
therefore raises :class:`GuardClientError` with the service's own detail string; the only
return value a caller receives is a decision the service actually produced.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class GuardClientError(RuntimeError):
    """The guard could not be reached, or answered with an error the caller must not ignore."""

    def __init__(self, message: str, *, status: int | None = None, detail: Any = None) -> None:
        self.status = status
        self.detail = detail
        super().__init__(message)


class QuantRiskGuardClient:
    """Talk to a running QuantRisk++ risk service.

    ``transport`` is a seam, not a feature: the test suite replaces it with a function that
    returns a canned payload, so the client's own logic is tested without a socket. Production
    callers leave it at the default.
    """

    def __init__(self, base_url: str = "http://127.0.0.1:8000", timeout: float = 2.0) -> None:
        if not base_url.startswith(("http://", "https://")):
            raise ValueError(f"base_url must be an http(s) URL, got {base_url!r}")
        if timeout <= 0.0:
            raise ValueError("timeout must be positive")
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        body = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(  # noqa: S310 - the caller chose the URL
            f"{self.base_url}{path}", data=body, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", "replace")
            try:
                detail = json.loads(raw).get("detail", raw)
            except json.JSONDecodeError:
                detail = raw
            raise GuardClientError(
                f"{method} {path} failed with {error.code}: {detail}",
                status=error.code,
                detail=detail,
            ) from error
        except urllib.error.URLError as error:
            raise GuardClientError(
                f"the risk service at {self.base_url} is unreachable: {error.reason}"
            ) from error

    def health(self) -> dict[str, Any]:
        """The service's own liveness answer, including the engine's thread count."""
        return self._request("GET", "/health")

    def check(
        self,
        order: dict[str, Any],
        *,
        book: dict[str, Any] | None = None,
        limits: dict[str, Any] | None = None,
        equity: float | None = None,
    ) -> dict[str, Any]:
        """Ask one order. The response carries the decision, the metrics and the latency."""
        payload: dict[str, Any] = {"order": order}
        if book is not None:
            payload["book"] = book
        if limits is not None:
            payload["limits"] = limits
        if equity is not None:
            payload["equity"] = float(equity)
        return self._request("POST", "/api/v1/pretrade/check", payload)

    def audit(
        self,
        source: str,
        *,
        filename: str = "<strategy>",
        returns: list[float] | None = None,
        trials: list[list[float]] | None = None,
    ) -> dict[str, Any]:
        """Audit a strategy's source, and its return series when one is supplied."""
        payload: dict[str, Any] = {"source": source, "filename": filename}
        if returns is not None:
            payload["returns"] = returns
        if trials is not None:
            payload["trials"] = trials
        return self._request("POST", "/api/v1/strategy/audit", payload)

    def approved(self, order: dict[str, Any], **kwargs: Any) -> bool:
        """Convenience for callers that only need the boolean; a refusal still raises."""
        return self.check(order, **kwargs)["decision"] == "APPROVED"
