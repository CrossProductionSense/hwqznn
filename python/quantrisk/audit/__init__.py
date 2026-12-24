# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Static and statistical falsification of a strategy's claimed alpha.

Two questions, two tools, and neither one is a backtest:

* :class:`quantrisk.audit.strategy.StrategyAuditor` reads a strategy's *source* and names the
  lines where the code can see the future or learn from the test set. It executes nothing, so
  a finding is reproducible on a machine with no data.
* :class:`quantrisk.audit.overfit.OverfitTester` reads a strategy's *returns* and asks whether
  the best of N trials could have looked this good by chance, using the Deflated Sharpe Ratio
  of Bailey and Lopez de Prado and a Benjamini-Hochberg correction across the trials.

The package is independent of the pricing core on purpose: the audit surface is useful to a
team that does not want to install a numerical library, so it imports only the standard
library.
"""

from __future__ import annotations

from .overfit import (
    OverfitReport,
    OverfitTester,
    benjamini_hochberg,
    deflated_sharpe_ratio,
    probabilistic_sharpe_ratio,
    sharpe_ratio,
)
from .strategy import (
    RULES,
    AuditReport,
    AuditSyntaxError,
    Finding,
    StrategyAuditor,
)

__all__ = [
    "RULES",
    "AuditReport",
    "AuditSyntaxError",
    "Finding",
    "OverfitReport",
    "OverfitTester",
    "StrategyAuditor",
    "benjamini_hochberg",
    "deflated_sharpe_ratio",
    "probabilistic_sharpe_ratio",
    "sharpe_ratio",
]
