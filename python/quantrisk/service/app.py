# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Streaming risk service: a real replay tape, a WebSocket, and a REST surface.

The service does not invent a price path. It replays the frozen SPY daily closes one frame at
a time and revalues a real option book against each frame, so every number the panel shows is
a function of a date that actually happened. The frame interval is a demo knob (500 ms); the
tape is not.

Dependencies are deliberately *not* in `pyproject.toml`. The project's dependency ceiling is a
committed gate, and a service framework is not a runtime need of a numerical library. The
service therefore imports FastAPI lazily and raises a named error when it is absent, while
`deploy/requirements.txt` installs the framework for the container and for a local demo.
"""

# No `from __future__ import annotations` here, deliberately. FastAPI resolves a websocket
# endpoint's parameter annotations from module globals, and `WebSocket` is imported inside
# `create_app` because FastAPI itself is an optional dependency. With postponed annotations
# the parameter arrives as the string "WebSocket", the lookup fails, and the server answers
# the handshake with 403 -- which is what this file did until the annotation was evaluated
# eagerly.
import asyncio
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from quantrisk import fast, version
from quantrisk.audit import AuditSyntaxError, OverfitTester, StrategyAuditor
from quantrisk.data.options import load_chain
from quantrisk.riskengine import Book, assess, load_book, load_returns
from quantrisk.riskengine.engine import data_root, historical_var_es
from quantrisk.service.pretrade import Limits, PretradeEngine, book_from_payload
from quantrisk.vol import build_surface, calibrate

STATIC_ROOT = Path(__file__).resolve().parent / "static"
BOOK_PATH = Path("data/portfolios/spy_short_vol.json")
FRAME_SECONDS = 0.5


class ServiceDependencyMissing(RuntimeError):
    """FastAPI or uvicorn is not installed in this environment."""


def _require_fastapi() -> Any:
    try:
        import fastapi  # noqa: PLC0415 - optional dependency, imported on purpose here
    except ImportError as error:  # pragma: no cover - exercised only without the extra
        raise ServiceDependencyMissing(
            "the risk service needs FastAPI, which this project keeps out of its runtime "
            "dependencies; install it with `uv pip install -r deploy/requirements.txt` or run "
            "`docker compose -f deploy/docker-compose.yml up`"
        ) from error
    return fastapi


@dataclass(frozen=True)
class ReplayState:
    """One frame of the tape, with the risk that belongs to it."""

    index: int
    session: date
    spot: float
    previous_spot: float
    pnl: float
    var_95: float
    es_95: float
    greeks: dict[str, float]
    state: str
    reasons: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "frame": self.index,
            "session": self.session.isoformat(),
            "spot": self.spot,
            "previous_spot": self.previous_spot,
            "pnl": self.pnl,
            # Basis points of the book's own value, not of the index level: a $1,600 loss on a
            # $1.5m book is 10.7 bp, and dividing by the spot instead would print a number
            # that looks like a market move and is not one.
            "pnl_basis_points": (self.pnl / self.greeks["value"]) * 1e4
            if self.greeks.get("value")
            else 0.0,
            "var_95": self.var_95,
            "es_95": self.es_95,
            "greeks": self.greeks,
            "state": self.state,
            "reasons": list(self.reasons),
            "breach": self.pnl < -self.var_95,
        }


class Replay:
    """Walks the frozen tape, one frame per call, and values the book at each step."""

    def __init__(self, book: Book, returns: np.ndarray, sessions: np.ndarray, window: int = 250):
        self.book = book
        self.returns = returns
        self.sessions = sessions
        self.window = window
        self.start = max(window, returns.size - 180)
        self.index = self.start
        self.spot = book.spot

    def _book_at(self, spot: float) -> Book:
        return Book(name=self.book.name, spot=spot, legs=self.book.legs, source=self.book.source)

    def frame(self) -> ReplayState:
        if self.index >= self.returns.size:
            # The tape is finite. Holding the last index and re-applying its return would
            # compound one session's move forever -- the demo showed 502, 487, 473 on three
            # consecutive frames all stamped with the same date. Rewind instead: the loop is
            # visible in the session column, and the book is revalued at the spot it started
            # from rather than at a level no session produced.
            self.index = self.start
            self.spot = self.book.spot
        previous_spot = self.spot
        self.spot = self.spot * (1.0 + float(self.returns[self.index]))
        current = self._book_at(self.spot)
        previous = self._book_at(previous_spot)
        trailing = self.returns[max(0, self.index - self.window) : self.index]
        pnl_sample = current.scenario_pnl(trailing)
        var_95, es_95 = historical_var_es(pnl_sample, 0.95)
        pnl = current.value() - previous.value()
        state = "NORMAL"
        reasons: tuple[str, ...] = ()
        if var_95 > 0.0 and pnl < -var_95:
            state = "ELEVATED"
            reasons = (
                f"the session's loss {pnl:,.0f} exceeded the trailing 95% VaR {var_95:,.0f}",
            )
        result = ReplayState(
            index=int(self.index),
            session=date.fromisoformat(str(self.sessions[self.index])),
            spot=self.spot,
            previous_spot=previous_spot,
            pnl=pnl,
            var_95=var_95,
            es_95=es_95,
            greeks=current.greeks(),
            state=state,
            reasons=reasons,
        )
        self.index += 1
        return result


@dataclass
class RiskService:
    """Everything the routes read, built once at startup."""

    book: Book
    replay: Replay
    baseline: dict[str, Any]
    surface_payload: dict[str, Any]
    pretrade: PretradeEngine
    returns: np.ndarray
    last_frame: ReplayState | None = None
    shock: dict[str, Any] | None = None

    @classmethod
    def build(cls) -> "RiskService":
        book = load_book(BOOK_PATH)
        returns, sessions = load_returns()
        chain = load_chain()
        surface = build_surface(chain)
        calibration = calibrate(surface)
        status = assess(book, returns)

        points = [
            {
                "days": int(day),
                "strike": float(strike),
                "iv": float(vol),
                "call": bool(call),
            }
            for day, strike, vol, call in zip(
                surface.days,
                surface.strike,
                surface.implied_volatility,
                surface.is_call,
                strict=True,
            )
        ]
        return cls(
            book=book,
            replay=Replay(book, returns, sessions),
            baseline=status.as_dict()
            | {
                "book": book.name,
                "spot": book.spot,
                "as_of": chain.as_of.isoformat(),
                "calibration": calibration.as_dict(),
            },
            pretrade=PretradeEngine(book, returns),
            returns=returns,
            surface_payload={
                "as_of": chain.as_of.isoformat(),
                "spot": chain.spot,
                "summary": surface.summary(),
                "calibration": calibration.as_dict(),
                "points": points,
            },
        )


def create_app() -> Any:
    """Build the FastAPI application. Importing this module does not import FastAPI."""
    fastapi = _require_fastapi()
    from fastapi import Body, HTTPException, WebSocket, WebSocketDisconnect  # noqa: PLC0415
    from fastapi.responses import HTMLResponse, JSONResponse  # noqa: PLC0415

    service = RiskService.build()
    application = fastapi.FastAPI(
        title="QuantRisk++ streaming risk engine",
        version=version(),
        description=(
            "A 500 ms replay of a real tape through a C++20 revaluation kernel. Every frame "
            "carries the book's Greeks, its trailing 95% VaR and the state of the model-failure "
            "tests that were measured on the same frozen history."
        ),
    )

    @application.get("/", response_class=HTMLResponse)
    def dashboard() -> str:
        return (STATIC_ROOT / "index.html").read_text(encoding="utf-8")

    @application.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": version(),
            "engine": {"threads": fast.threads(), "batched": True},
            "book": service.book.name,
            "frames_available": int(service.replay.returns.size - service.replay.start),
        }

    @application.get("/api/v1/portfolio/risk")
    def portfolio_risk() -> dict[str, Any]:
        frame = service.last_frame or service.replay.frame()
        service.last_frame = frame
        return {"frame": frame.as_dict(), "baseline": service.baseline}

    @application.get("/api/v1/vol-surface")
    def vol_surface() -> dict[str, Any]:
        return service.surface_payload

    @application.post("/api/v1/price")
    def price(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:  # noqa: B008
        options = payload.get("options")
        if not isinstance(options, list) or not options:
            raise HTTPException(status_code=400, detail="options must be a non-empty list")
        try:
            columns = {
                "spot": np.array([float(option["spot"]) for option in options]),
                "strike": np.array([float(option["strike"]) for option in options]),
                "rate": np.array([float(option.get("rate", 0.0)) for option in options]),
                "dividend": np.array([float(option.get("dividend", 0.0)) for option in options]),
                "volatility": np.array([float(option["volatility"]) for option in options]),
                "maturity": np.array([float(option["maturity"]) for option in options]),
                "is_call": np.array(
                    [str(option.get("type", "call")).lower() != "put" for option in options]
                ),
            }
            batch = fast.greeks(
                spot=columns["spot"],
                strike=columns["strike"],
                rate=columns["rate"],
                dividend=columns["dividend"],
                volatility=columns["volatility"],
                maturity=columns["maturity"],
                is_call=columns["is_call"],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {
            "prices": batch["price"].tolist(),
            "greeks": {
                name: batch[name].tolist() for name in ("delta", "gamma", "vega", "theta", "rho")
            },
        }

    @application.post("/api/v1/stress-test")
    def stress_test(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:  # noqa: B008
        spot_shock = float(payload.get("spot_shock", 0.0))
        volatility_scale = float(payload.get("volatility_scale", 1.0))
        rate_shift = float(payload.get("rate_shift", 0.0))
        spot = service.last_frame.spot if service.last_frame else service.book.spot
        book = Book(name=service.book.name, spot=spot, legs=service.book.legs)
        base = book.value()
        shocked = book.value(
            spot_scale=1.0 + spot_shock, volatility_scale=volatility_scale, rate_shift=rate_shift
        )
        return {
            "spot_shock": spot_shock,
            "volatility_scale": volatility_scale,
            "rate_shift": rate_shift,
            "base_value": base,
            "stressed_value": shocked,
            "pnl": shocked - base,
            "pnl_fraction_of_value": (shocked - base) / base if base else float("nan"),
        }

    @application.get("/api/v1/pretrade/limits")
    def pretrade_limits() -> dict[str, Any]:
        """The mandate the service checks against when a caller does not supply one."""
        return {
            "defaults": Limits().as_dict(),
            "quantities": "share equivalents; one listed contract is 100 units",
            "decisions": ["APPROVED", "REDUCE_SIZE", "CIRCUIT_BREAKER_TRIPPED"],
        }

    @application.post("/api/v1/pretrade/check")
    def pretrade_check(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:  # noqa: B008
        order = payload.get("order")
        if not isinstance(order, dict):
            raise HTTPException(status_code=400, detail="order must be an object")
        try:
            limits = Limits.from_payload(payload.get("limits"))
            client_book = None
            if payload.get("book") is not None:
                if not isinstance(payload["book"], dict):
                    raise ValueError("book must be an object")
                client_book = book_from_payload(payload["book"])
            equity = payload.get("equity")
            equity_value = None if equity is None else float(equity)
            return service.pretrade.check(order, limits, client_book, equity_value)
        except (ValueError, KeyError, TypeError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @application.post("/api/v1/strategy/audit")
    def strategy_audit(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:  # noqa: B008
        source = payload.get("source")
        if not isinstance(source, str) or not source.strip():
            raise HTTPException(status_code=400, detail="source must be a non-empty string")
        if len(source) > 400_000:
            raise HTTPException(status_code=413, detail="source is larger than 400 kB")
        try:
            report = StrategyAuditor().audit_source(
                source, str(payload.get("filename") or "<strategy>")
            )
        except AuditSyntaxError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        response: dict[str, Any] = {"audit": report.as_dict(), "overfit": None}
        returns = payload.get("returns")
        trials = payload.get("trials")
        if returns is not None or trials is not None:
            if not isinstance(returns, list) or not isinstance(trials, list):
                raise HTTPException(
                    status_code=400, detail="returns and trials must be lists of return series"
                )
            try:
                overfit = OverfitTester(
                    confidence=float(payload.get("confidence", 0.95)),
                    false_discovery_rate=float(payload.get("false_discovery_rate", 0.05)),
                ).evaluate(returns, trials)
            except (ValueError, TypeError) as error:
                raise HTTPException(status_code=400, detail=str(error)) from error
            response["overfit"] = overfit.as_dict()
        return response

    @application.get("/api/v1/shock-replay")
    def shock_replay() -> dict[str, Any]:
        if service.shock is None:
            try:
                from quantrisk.service.shock import load_tape, replay  # noqa: PLC0415
            except ImportError as error:  # pragma: no cover - numpy is a runtime dependency
                raise HTTPException(status_code=503, detail=str(error)) from error
            try:
                tape = load_tape(data_root())
            except (FileNotFoundError, ValueError) as error:
                raise HTTPException(status_code=503, detail=str(error)) from error
            service.shock = replay(tape)
        return service.shock

    @application.websocket("/ws/risk")
    async def risk_stream(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                frame = service.replay.frame()
                service.last_frame = frame
                await websocket.send_text(json.dumps(frame.as_dict()))
                await asyncio.sleep(FRAME_SECONDS)
        except WebSocketDisconnect:
            return
        except RuntimeError:
            return

    @application.exception_handler(ServiceDependencyMissing)
    def dependency_missing(_: Any, error: ServiceDependencyMissing) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(error)})

    return application


def main() -> int:
    """`python -m quantrisk.service` — uvicorn, with the port from the environment."""
    try:
        import uvicorn  # noqa: PLC0415 - optional dependency
    except ImportError as error:  # pragma: no cover
        raise ServiceDependencyMissing(
            "uvicorn is not installed; `uv pip install -r deploy/requirements.txt`"
        ) from error
    import os  # noqa: PLC0415

    uvicorn.run(
        create_app(),
        host=os.environ.get("QUANTRISK_HOST", "127.0.0.1"),
        port=int(os.environ.get("QUANTRISK_PORT", "8000")),
        log_level="info",
        # wsproto rather than uvicorn's auto-detected sans-io implementation: the latter
        # rejected the handshake with 403 against the websockets client in this environment,
        # and the explicit protocol is the one that was verified end to end here.
        ws="wsproto",
    )
    return 0
