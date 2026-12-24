"""The anti-fake-alpha engine both halves: what the source sees, and what the search paid for.

The audit tests are written as source strings rather than fixture files because the claim is
about a *line number*, and a fixture whose line numbers drift with formatting would make the
test pass while the report pointed at the wrong row. The statistical tests pin the two
properties that matter: the closed form, and the direction the correction moves in when the
search gets wider.
"""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import pytest
from quantrisk.audit import (
    AuditSyntaxError,
    OverfitTester,
    StrategyAuditor,
    benjamini_hochberg,
    probabilistic_sharpe_ratio,
    sharpe_ratio,
)

LEAKY = """\
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

frame = pd.read_csv("signal.csv")
frame["forward"] = frame["close"].shift(-1)
frame["centred"] = frame["close"].rolling(5, center=True).mean()
frame["filled"] = frame["volume"].bfill()
features = frame[["close", "centred"]]
scaled = StandardScaler().fit_transform(features)
train_x, test_x, train_y, test_y = train_test_split(scaled, frame["forward"])
"""


def test_the_report_names_the_line_a_negative_shift_sits_on() -> None:
    report = StrategyAuditor().audit_source(LEAKY, "leaky.py")

    shift = next(item for item in report.findings if item.code == "lookahead.negative_shift")
    assert shift.line == 6
    assert shift.severity == "high"
    assert "shift(-1)" in shift.snippet
    assert "t+1" in shift.message

    centred = next(item for item in report.findings if item.code == "lookahead.centered_window")
    assert centred.line == 7

    filled = next(item for item in report.findings if item.code == "lookahead.backward_fill")
    assert filled.line == 8


def test_a_whole_sample_scaler_is_a_leak_only_when_a_split_makes_it_one() -> None:
    """The same line is a defect with a split in the file and a habit without one.

    Grading it high in both directions would be a false positive on an unsupervised pipeline;
    grading it medium in both would be a false negative on the case that actually inflates a
    backtest. The file's own structure decides which, and both branches are asserted here.
    """
    with_split = """\
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
scaled = StandardScaler().fit_transform(frame)
a, b, c, d = train_test_split(scaled, labels)
"""
    without_split = """\
from sklearn.preprocessing import StandardScaler
scaled = StandardScaler().fit_transform(frame)
"""
    leaky = StrategyAuditor().audit_source(with_split, "with_split.py")
    habit = StrategyAuditor().audit_source(without_split, "without_split.py")
    assert leaky.counts["high"] >= 1
    scaler_only = [item for item in habit.findings if item.code.startswith("leakage.")]
    assert [item.code for item in scaler_only] == ["leakage.full_sample_scaler"]
    assert scaler_only[0].severity == "medium"
    assert habit.verdict == "SUSPECT"


def test_selection_before_the_split_is_read_from_the_order_of_the_ast() -> None:
    """A selector fitted above the split chose its features on rows the test set also holds."""
    before = """\
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.model_selection import train_test_split
best = SelectKBest(f_classif, k=3).fit(features, labels)
train_x, test_x, train_y, test_y = train_test_split(features, labels)
"""
    after = """\
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.model_selection import train_test_split
train_x, test_x, train_y, test_y = train_test_split(features, labels)
best = SelectKBest(f_classif, k=3).fit(train_x, train_y)
"""
    flagged = StrategyAuditor().audit_source(before, "before.py")
    ordered = StrategyAuditor().audit_source(after, "after.py")
    assert [item.code for item in flagged.findings if "selection" in item.code] == [
        "leakage.selection_before_split"
    ]
    selection = next(item for item in flagged.findings if "selection" in item.code)
    assert "fitted at line 3" in selection.message
    assert not [item for item in ordered.findings if "selection" in item.code]


def test_a_backtest_that_models_its_costs_is_not_flagged_for_their_absence() -> None:
    honest = """\
def backtest(prices, commission=0.0005, slippage=0.0002):
    signal = prices.pct_change().shift(1)
    return signal * prices.pct_change() - commission - slippage
"""
    report = StrategyAuditor().audit_source(honest, "honest.py")
    assert report.verdict == "CLEAN"
    assert report.findings == ()
    assert set(report.rules_evaluated) >= {
        "lookahead.negative_shift",
        "costs.missing_transaction_costs",
    }

    free_lunch = """\
def backtest(prices):
    signal = prices.pct_change().shift(1)
    return signal * prices.pct_change()
"""
    flagged = StrategyAuditor().audit_source(free_lunch, "free.py")
    assert [item.code for item in flagged.findings] == ["costs.missing_transaction_costs"]
    assert flagged.findings[0].severity == "medium"
    assert flagged.verdict == "SUSPECT"


def test_a_source_that_does_not_parse_is_refused_with_its_position() -> None:
    with pytest.raises(AuditSyntaxError) as caught:
        StrategyAuditor().audit_source("def broken(:\n    pass\n", "broken.py")
    assert "broken.py" in str(caught.value)
    assert caught.value.error.lineno == 1


def test_the_probabilistic_sharpe_ratio_matches_its_closed_form() -> None:
    """PSR is a normal probability; this recomputes it independently with `statistics`."""
    returns = [0.001, -0.002, 0.003, 0.0015, -0.0005, 0.002, 0.0002, -0.001, 0.0025, 0.0008]
    mean = sum(returns) / len(returns)
    centred = [value - mean for value in returns]
    variance = sum(item * item for item in centred) / (len(returns) - 1)
    deviation = math.sqrt(variance)
    ratio = mean / deviation
    m2 = sum(item * item for item in centred) / len(returns)
    skew = sum(item**3 for item in centred) / len(returns) / m2**1.5
    kurt = sum(item**4 for item in centred) / len(returns) / m2**2
    denominator = 1.0 - skew * ratio + (kurt - 1.0) / 4.0 * ratio**2
    expected = NormalDist().cdf(ratio * math.sqrt(len(returns) - 1) / math.sqrt(denominator))

    assert probabilistic_sharpe_ratio(returns) == pytest.approx(expected, rel=1e-12)
    assert sharpe_ratio(returns) == pytest.approx(ratio, rel=1e-12)
    assert sharpe_ratio(returns, annualization=252.0) == pytest.approx(
        ratio * math.sqrt(252.0), rel=1e-12
    )


def test_the_deflated_benchmark_rises_and_the_dsr_falls_as_the_search_widens() -> None:
    generator = np.random.default_rng(20261207)
    winner = generator.normal(0.0009, 0.01, 400)
    narrow = [winner, generator.normal(0.0, 0.01, 400)]
    wide = [winner] + [generator.normal(0.0, 0.01, 400) for _ in range(199)]

    two = OverfitTester().evaluate(winner, narrow)
    two_hundred = OverfitTester().evaluate(winner, wide)

    assert two.deflated_benchmark < two_hundred.deflated_benchmark
    assert two.dsr > two_hundred.dsr
    assert two_hundred.trials == 200
    assert two_hundred.bh_adjusted_p >= two.bh_adjusted_p


def test_benjamini_hochberg_matches_the_step_up_definition() -> None:
    raw = [0.001, 0.008, 0.039, 0.041, 0.06, 0.5]
    rejected, adjusted = benjamini_hochberg(raw, q=0.05)

    # With m = 6 and q = 0.05 the thresholds are 0.0083, 0.0167, 0.025, 0.0333, 0.0417, 0.05;
    # the largest i with p_(i) <= i/m*q is i = 2 (0.039 > 0.025), so the first two are rejected.
    assert rejected == (True, True, False, False, False, False)
    assert adjusted == pytest.approx((0.006, 0.024, 0.0615, 0.0615, 0.072, 0.5), rel=1e-9)
    # Adjusted p-values are monotone in the raw order's ranks, so a later raw p can never look
    # better than an earlier one once the step-up has been applied.
    ranked = sorted(range(len(raw)), key=lambda index: raw[index])
    assert all(adjusted[ranked[i]] <= adjusted[ranked[i + 1]] for i in range(len(raw) - 1))


def test_a_noise_search_is_rejected_and_a_real_edge_survives_the_search() -> None:
    generator = np.random.default_rng(7)
    noise = [generator.normal(0.0, 0.01, 500) for _ in range(200)]
    best = max(range(len(noise)), key=lambda index: noise[index].mean() / noise[index].std())
    rejected = OverfitTester().evaluate(noise[best], noise)
    assert rejected.verdict == "OVERFIT_REJECTED"
    assert rejected.dsr < 0.95
    assert rejected.reasons

    # The edge has to be large to survive its own 200-trial search: a per-observation Sharpe of
    # 0.22 clears the deflated benchmark of about 0.126, and one of 0.15 does not.
    edge = generator.normal(0.0022, 0.01, 500)
    family = [edge, *noise[1:]]
    passed = OverfitTester().evaluate(edge, family)
    assert passed.verdict == "PASS", passed.reasons
    assert passed.dsr >= 0.95
    assert passed.bh_adjusted_p < 0.05
    assert passed.sharpe_annualized > passed.sharpe


def test_a_search_that_cannot_find_its_own_winner_is_refused() -> None:
    winner = [0.01, -0.005, 0.002, 0.003, 0.0, -0.001, 0.002, 0.001]
    other = [0.0, 0.001, -0.001, 0.002, 0.0, 0.001, -0.002, 0.0]
    with pytest.raises(ValueError) as caught:
        OverfitTester().evaluate(winner, [other])
    assert "not one of the trials" in str(caught.value)
