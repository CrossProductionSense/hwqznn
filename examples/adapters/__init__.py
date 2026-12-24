# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""The three adapters named in the README, importable as `examples.adapters`."""

from __future__ import annotations

from .backtrader_risk_guard import RiskGuard
from .generic_llm_trader import guard_tool_call
from .tradingagents_hook import guard_agent_trade

__all__ = ["RiskGuard", "guard_agent_trade", "guard_tool_call"]
