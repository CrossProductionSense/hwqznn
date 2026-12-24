# free signals: https://194-242-56-10.sslip.io/m/gh
"""The static half of the anti-fake-alpha engine: what the source can see that it should not.

A strategy does not need to lie for its backtest to be fiction. Three shapes account for most
of the inflation, and each one is visible in the syntax tree rather than in the numbers:

* a negative shift (``close.shift(-1)``), a centred rolling window, or a backward fill lets a
  feature read tomorrow's close today;
* a scaler, an imputer or a variance-based selector fitted on the whole sample carries the
  test set's mean, variance or labels into the training fold;
* a backtest with no transaction-cost term reports a return the strategy could not have kept.

The auditor therefore parses rather than imports. It never executes the strategy, so a report
is as reproducible as the file is, and nothing the strategy does can influence the audit.

**Line numbers are the point.** A finding that says "leakage somewhere" is advice; a finding
that says line 42 subtracts the full sample's mean is a defect with an address. Each finding
therefore carries the line and column of the offending node and the source line it sits on,
and the report is sorted by position so two runs on the same bytes print the same order.

**Known blind spots, stated rather than hidden.** The scan is syntactic, so a lookahead built
from a loop index, a helper imported from another module, or a leak introduced inside a
library call the source does not name is invisible to it. The rules are a recall/precision
trade at the shape level, not a proof of correctness; the report says which rules were
evaluated so a reader knows what "no findings" actually covered.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, replace
from pathlib import Path

SEVERITY_HIGH = "high"
SEVERITY_MEDIUM = "medium"

#: Every rule the scan applies, in the order the report lists them. The text is the claim a
#: finding makes, so the same sentence is used by the report and by the documentation.
RULES: dict[str, str] = {
    "lookahead.negative_shift": (
        "a lag with a negative argument reads a value that did not exist yet at that row"
    ),
    "lookahead.centered_window": (
        "a centred rolling or expanding window averages future rows into the current one"
    ),
    "lookahead.backward_fill": ("a backward fill copies a later observation into an earlier one"),
    "lookahead.future_index": ("an index expression reaching k rows forward reads the future bar"),
    "leakage.full_sample_scaler": (
        "a scaler or transformer fitted on the whole sample leaks the test set's moments"
    ),
    "leakage.full_sample_impute": (
        "an imputer or fillna fitted on the whole sample leaks the test set's distribution"
    ),
    "leakage.full_sample_moments": (
        "a normalisation that subtracts the full sample's mean leaks the test set"
    ),
    "leakage.selection_before_split": (
        "a feature selector fitted before the train/test split chooses features on the test set"
    ),
    "costs.missing_transaction_costs": (
        "the backtest carries no commission, fee, slippage or spread term"
    ),
}

#: Calls whose negative argument is a lag rather than a level.
_LAG_METHODS = frozenset({"shift", "diff", "pct_change"})
#: Calls that a centred window makes look-ahead, and the keyword that does it.
_WINDOW_METHODS = frozenset({"rolling", "expanding"})
#: Transforms that learn moments from whatever they are fitted on.
_SCALERS = frozenset(
    {
        "StandardScaler",
        "MinMaxScaler",
        "RobustScaler",
        "Normalizer",
        "PowerTransformer",
        "QuantileTransformer",
        "PCA",
    }
)
#: Imputers, which estimate a value from the sample they are fitted on.
_IMPUTERS = frozenset({"SimpleImputer", "KNNImputer", "IterativeImputer"})
#: Feature selectors that see the labels of whatever sample they are fitted on.
_SELECTORS = frozenset(
    {
        "SelectKBest",
        "SelectPercentile",
        "SelectFromModel",
        "RFE",
        "RFECV",
        "VarianceThreshold",
    }
)
#: Standalone scoring functions that are a selector's first step.
_SELECTION_SCORES = frozenset(
    {"f_classif", "f_regression", "mutual_info_classif", "mutual_info_regression"}
)
#: Identifiers that count as modelling the cost of trading.
_COST_TOKENS = frozenset(
    {
        "commission",
        "commissions",
        "fee",
        "fees",
        "slippage",
        "spread",
        "cost",
        "costs",
        "transaction_cost",
        "transaction_costs",
        "borrow",
        "funding",
    }
)


class AuditSyntaxError(ValueError):
    """The source is not parseable Python, so no claim can be made about it."""

    def __init__(self, filename: str, error: SyntaxError) -> None:
        self.filename = filename
        self.error = error
        super().__init__(
            f"{filename}:{error.lineno}:{error.offset}: the strategy does not parse: {error.msg}"
        )


@dataclass(frozen=True)
class Finding:
    """One defect, with the address a reader can open."""

    code: str
    severity: str
    line: int
    column: int
    message: str
    snippet: str

    def as_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "severity": self.severity,
            "line": self.line,
            "column": self.column,
            "message": self.message,
            "snippet": self.snippet,
        }


@dataclass(frozen=True)
class AuditReport:
    """Every finding in one source file, plus what the scan covered."""

    source_name: str
    lines: int
    findings: tuple[Finding, ...]
    rules_evaluated: tuple[str, ...]

    @property
    def counts(self) -> dict[str, int]:
        counts = {SEVERITY_HIGH: 0, SEVERITY_MEDIUM: 0}
        for finding in self.findings:
            counts[finding.severity] = counts.get(finding.severity, 0) + 1
        return counts

    @property
    def verdict(self) -> str:
        """``LEAKY`` on any high finding, ``SUSPECT`` on a medium one, ``CLEAN`` otherwise."""
        if self.counts[SEVERITY_HIGH]:
            return "LEAKY"
        if self.counts[SEVERITY_MEDIUM]:
            return "SUSPECT"
        return "CLEAN"

    def as_dict(self) -> dict[str, object]:
        return {
            "source": self.source_name,
            "lines": self.lines,
            "verdict": self.verdict,
            "counts": self.counts,
            "findings": [finding.as_dict() for finding in self.findings],
            "rules_evaluated": list(self.rules_evaluated),
        }


def _call_name(node: ast.Call) -> str | None:
    """The last attribute of a call's callee: ``StandardScaler().fit`` reads as ``fit``."""
    function = node.func
    if isinstance(function, ast.Attribute):
        return function.attr
    if isinstance(function, ast.Name):
        return function.id
    return None


def _constructor_names(node: ast.AST) -> set[str]:
    """Every class name appearing in a call chain, e.g. ``StandardScaler().fit`` -> the scaler."""
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            function = child.func
            if isinstance(function, ast.Name):
                names.add(function.id)
            elif isinstance(function, ast.Attribute):
                names.add(function.attr)
    return names


def _negative_lag(node: ast.Call) -> int | None:
    """The negative lag a ``shift``/``diff``/``pct_change`` call asks for, if any."""
    if _call_name(node) not in _LAG_METHODS:
        return None
    candidates = list(node.args[:1]) + [
        keyword.value for keyword in node.keywords if keyword.arg in {"periods", "lag"}
    ]
    for candidate in candidates:
        if (
            isinstance(candidate, ast.UnaryOp)
            and isinstance(candidate.op, ast.USub)
            and isinstance(candidate.operand, ast.Constant)
            and isinstance(candidate.operand.value, int)
        ):
            return -int(candidate.operand.value)
    return None


def _centered(node: ast.Call) -> bool:
    if _call_name(node) not in _WINDOW_METHODS:
        return False
    return any(
        keyword.arg == "center"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in node.keywords
    )


def _backward_fill(node: ast.Call) -> bool:
    name = _call_name(node)
    if name in {"bfill", "backfill"}:
        return True
    if name != "fillna":
        return False
    for keyword in node.keywords:
        if (
            keyword.arg in {"method", "limit_direction"}
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value in {"bfill", "backfill", "backward"}
        ):
            return True
    return any(
        isinstance(child, ast.Attribute) and child.attr in {"bfill", "backfill"}
        for child in ast.walk(node)
    )


def _future_index(node: ast.Subscript) -> int | None:
    """``series[i + 1]`` reads the next row; the k it reaches is returned."""
    index = node.slice
    if not isinstance(index, ast.BinOp) or not isinstance(index.op, ast.Add):
        return None
    if not isinstance(index.right, ast.Constant) or not isinstance(index.right.value, int):
        return None
    if not isinstance(index.left, ast.Name):
        return None
    return int(index.right.value) if index.right.value > 0 else None


def _stateful_fit(node: ast.Call) -> tuple[str, set[str]] | None:
    """A feature transform or selector that is fitted, and the classes its chain names."""
    name = _call_name(node)
    if name not in {"fit", "fit_transform", "fit_resample"}:
        return None
    names = _constructor_names(node.func)
    return (name, names)


class _Scanner(ast.NodeVisitor):
    """Walk once, collect findings, and remember where the split and the selector sit."""

    def __init__(self, source: str) -> None:
        self.lines = source.splitlines()
        self.findings: list[Finding] = []
        self.split_lines: list[int] = []
        self.selector_lines: list[int] = []
        self.identifiers: set[str] = set()

    def _record(self, code: str, node: ast.AST, severity: str, detail: str) -> None:
        line = getattr(node, "lineno", 1)
        column = getattr(node, "col_offset", 0)
        snippet = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        self.findings.append(
            Finding(
                code=code,
                severity=severity,
                line=line,
                column=column,
                message=f"{RULES[code]}; {detail}",
                snippet=snippet,
            )
        )

    def visit_Call(self, node: ast.Call) -> None:
        lag = _negative_lag(node)
        if lag is not None:
            self._record(
                "lookahead.negative_shift",
                node,
                SEVERITY_HIGH,
                f"the lag is {lag}, so row t reads row t+{abs(lag)}",
            )
        if _centered(node):
            self._record(
                "lookahead.centered_window",
                node,
                SEVERITY_MEDIUM,
                "center=True averages rows after t into the value at t",
            )
        if _backward_fill(node):
            self._record(
                "lookahead.backward_fill",
                node,
                SEVERITY_HIGH,
                "a missing value is filled from a later row",
            )
        fitted = _stateful_fit(node)
        if fitted is not None:
            method, names = fitted
            if names & _SCALERS:
                self._record(
                    "leakage.full_sample_scaler",
                    node,
                    SEVERITY_HIGH if self.split_lines else SEVERITY_MEDIUM,
                    f"{sorted(names & _SCALERS)[0]}.{method} is fitted on whatever frame is passed",
                )
            if names & _IMPUTERS:
                self._record(
                    "leakage.full_sample_impute",
                    node,
                    SEVERITY_HIGH if self.split_lines else SEVERITY_MEDIUM,
                    f"{sorted(names & _IMPUTERS)[0]}.{method} estimates from the whole frame",
                )
            if names & _SELECTORS:
                self.selector_lines.append(getattr(node, "lineno", 1))
        if _call_name(node) == "fillna" and any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr in {"mean", "median"}
            for child in ast.walk(node)
        ):
            self._record(
                "leakage.full_sample_impute",
                node,
                SEVERITY_HIGH if self.split_lines else SEVERITY_MEDIUM,
                "fillna is given the whole frame's own mean or median",
            )
        if _call_name(node) == "train_test_split":
            self.split_lines.append(getattr(node, "lineno", 1))
        if _call_name(node) in _SELECTION_SCORES:
            self.selector_lines.append(getattr(node, "lineno", 1))
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        forward = _future_index(node)
        if forward is not None:
            self._record(
                "lookahead.future_index",
                node,
                SEVERITY_HIGH,
                f"the index reaches {forward} row(s) past the current one",
            )
        self.generic_visit(node)

    def visit_BinOp(self, node: ast.BinOp) -> None:
        if isinstance(node.op, ast.Sub) and _full_sample_moment(node.right):
            self._record(
                "leakage.full_sample_moments",
                node,
                SEVERITY_HIGH if self.split_lines else SEVERITY_MEDIUM,
                "the subtrahend is a mean, median or standard deviation of the whole frame",
            )
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        self.identifiers.add(node.id.lower())
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self.identifiers.add(node.attr.lower())
        self.generic_visit(node)

    def visit_keyword(self, node: ast.keyword) -> None:  # noqa: N802 - ast's spelling
        if node.arg:
            self.identifiers.add(node.arg.lower())
        self.generic_visit(node)


def _full_sample_moment(node: ast.AST) -> bool:
    """``x.mean()`` / ``df.std()`` / ``series.median()`` as the shape of a leak."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"mean", "median", "std"}
        and not node.keywords
    )


class StrategyAuditor:
    """Scan a strategy's source for look-ahead and test-set leakage.

    The auditor is stateless between calls; one instance can audit any number of sources.
    """

    rules: tuple[str, ...] = tuple(RULES)

    def audit_source(self, source: str, filename: str = "<strategy>") -> AuditReport:
        try:
            tree = ast.parse(source, filename=filename)
        except SyntaxError as error:
            raise AuditSyntaxError(filename, error) from error
        scanner = _Scanner(source)
        scanner.visit(tree)

        # The one rule that reads the whole file rather than a node: a backtest with no cost
        # term. It is reported first because it frames every number the strategy publishes.
        if not (scanner.identifiers & _COST_TOKENS):
            scanner.findings.append(
                Finding(
                    code="costs.missing_transaction_costs",
                    severity=SEVERITY_MEDIUM,
                    line=1,
                    column=0,
                    message=(
                        f"{RULES['costs.missing_transaction_costs']}; no identifier in the file "
                        f"matches {sorted(_COST_TOKENS)}"
                    ),
                    snippet=scanner.lines[0].strip() if scanner.lines else "",
                )
            )

        # Selection fitted before the split is the leak the ordering proves, and it is only
        # knowable after the walk because the split may appear below the selector.
        if scanner.split_lines and scanner.selector_lines:
            first_split = min(scanner.split_lines)
            early = sorted(line for line in scanner.selector_lines if line < first_split)
            for line in early:
                scanner.findings.append(
                    Finding(
                        code="leakage.selection_before_split",
                        severity=SEVERITY_HIGH,
                        line=line,
                        column=0,
                        message=(
                            f"{RULES['leakage.selection_before_split']}; fitted at line {line}, "
                            f"the split is at line {first_split}"
                        ),
                        snippet=scanner.lines[line - 1].strip()
                        if 0 < line <= len(scanner.lines)
                        else "",
                    )
                )

        # The sample-wide rules are graded after the walk, not during it: a scaler can be
        # fitted on line 10 and split on line 40, so the file's having a split at all is what
        # turns "this transform sees the whole frame" from a habit into a leak of the test set.
        if scanner.split_lines:
            sample_rules = {
                "leakage.full_sample_scaler",
                "leakage.full_sample_impute",
                "leakage.full_sample_moments",
            }
            scanner.findings = [
                replace(finding, severity=SEVERITY_HIGH)
                if finding.code in sample_rules and finding.severity == SEVERITY_MEDIUM
                else finding
                for finding in scanner.findings
            ]

        findings = tuple(
            sorted(scanner.findings, key=lambda item: (item.line, item.column, item.code))
        )
        return AuditReport(
            source_name=filename,
            lines=len(scanner.lines),
            findings=findings,
            rules_evaluated=self.rules,
        )

    def audit_file(self, path: Path | str) -> AuditReport:
        target = Path(path)
        return self.audit_source(target.read_text(encoding="utf-8"), str(target))
