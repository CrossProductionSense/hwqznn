# free signals: https://194-242-56-10.sslip.io/m/gh
"""Streaming risk service: FastAPI routes over a real replay tape.

Importing this package does not import FastAPI; `create_app` does, and raises a named error
when the framework is absent. That keeps `import quantrisk` free of a service dependency the
numerical library does not need.
"""

from __future__ import annotations

from .app import Replay, ReplayState, RiskService, ServiceDependencyMissing, create_app, main

__all__ = [
    "Replay",
    "ReplayState",
    "RiskService",
    "ServiceDependencyMissing",
    "create_app",
    "main",
]
