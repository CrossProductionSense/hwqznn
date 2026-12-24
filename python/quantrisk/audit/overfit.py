# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""The statistical half: how good the best of N trials can look when there is nothing there.

A backtest search is a multiple-comparison problem. Run enough configurations and the best one
will clear a Sharpe t-test whether or not any of them has an edge; the test that ignores the
search is the one that publishes the winner.

Two corrections are implemented here, both from Bailey and Lopez de Prado:

* the **Probabilistic Sharpe Ratio** (PSR) asks for the probability that the true Sharpe ratio
  exceeds a benchmark, given the sample's length, skewness and kurtosis -- so a short, fat-tailed
  track record is discounted rather than rewarded;
* the **Deflated Sharpe Ratio** (DSR) replaces the benchmark with the Sharpe ratio the best of N
  trials would be *expected* to reach under the null, so the search itself is priced in.

A third correction answers the multiplicity across strategies rather than within one: the
**Benjamini-Hochberg** step-up controls the false-discovery rate over the family of trials and
returns an adjusted p-value per trial.

**One convention, stated once.** Sharpe ratios here are *per observation* (daily, if the input
is daily), not annualised, because the PSR's square-root-of-n term is only correct at the
sampling frequency of the returns. The annualised figure is reported beside it for a reader,
never used in a test. Returns are taken as given: the functions neither subtract a risk-free
rate nor infer one, so a caller who wants an excess-return Sharpe subtracts it first.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist

#: Euler-Mascheroni constant, the coefficient on the second order statistic in the expected
#: maximum of N standard normals (Bailey & Lopez de Prado, eq. 5).
EULER_MASCHERONI = 0.5772156649015329

PASS = "PASS"
OVERFIT_REJECTED = "OVERFIT_REJECTED"

_NORMAL = NormalDist()


def _as_floats(values: Sequence[float]) -> list[float]:
    series = [float(value) for value in values]
    if not series:
        raise ValueError("a return series cannot be empty")
    return series


def _moments(values: Sequence[float]) -> tuple[float, float, float, float]:
    """Mean, sample standard deviation, skewness and kurtosis of a return series.

    Skewness and kurtosis are the *population* moments (the m3/m2**1.5 and m4/m2**2 forms), which
    is the convention the PSR denominator is written in; the standard deviation uses n-1 because
    the Sharpe ratio in the numerator is a sample estimate.
    """
    series = _as_floats(values)
    count = len(series)
    if count < 2:
        raise ValueError("a Sharpe ratio needs at least two observations")
    mean = math.fsum(series) / count
    centred = [value - mean for value in series]
    m2 = math.fsum(item * item for item in centred) / count
    if m2 <= 0.0:
        raise ValueError("the return series has zero variance, so no Sharpe ratio exists")
    m3 = math.fsum(item**3 for item in centred) / count
    m4 = math.fsum(item**4 for item in centred) / count
    deviation = math.sqrt(math.fsum(item * item for item in centred) / (count - 1))
    return mean, deviation, m3 / m2**1.5, m4 / (m2 * m2)


def sharpe_ratio(values: Sequence[float], *, annualization: float | None = None) -> float:
    """The per-observation Sharpe ratio, or its annualised form when a factor is given."""
    mean, deviation, _, _ = _moments(values)
    ratio = mean / deviation
    return ratio if annualization is None else ratio * math.sqrt(annualization)


def _psr_from_ratio(
    ratio: float, count: int, skewness: float, kurtosis: float, benchmark: float
) -> float:
    """The PSR for a ratio whose moments are already known, so DSR can reuse them."""
    denominator = 1.0 - skewness * ratio + (kurtosis - 1.0) / 4.0 * ratio * ratio
    if denominator <= 0.0:
        raise ValueError(
            "the moment correction is not positive: the series' skew and kurtosis make the "
            "Sharpe ratio's sampling variance undefined"
        )
    statistic = (ratio - benchmark) * math.sqrt(count - 1) / math.sqrt(denominator)
    return _NORMAL.cdf(statistic)


def probabilistic_sharpe_ratio(values: Sequence[float], benchmark: float = 0.0) -> float:
    """P(true Sharpe > benchmark), given the sample's length, skewness and kurtosis."""
    mean, deviation, skewness, kurtosis = _moments(values)
    return _psr_from_ratio(mean / deviation, len(values), skewness, kurtosis, benchmark)


def expected_maximum_sharpe(trial_sharpes: Sequence[float]) -> float:
    """The Sharpe ratio the best of N trials is expected to reach under the null.

    ``E[max] ~ sqrt(V) * ((1 - gamma) * Z^-1(1 - 1/N) + gamma * Z^-1(1 - 1/(N e)))``, with V the
    variance of the trial Sharpe ratios and gamma the Euler-Mascheroni constant. A single trial
    has nothing to deflate and returns zero.
    """
    sharpes = [float(value) for value in trial_sharpes]
    if len(sharpes) < 2:
        return 0.0
    mean = math.fsum(sharpes) / len(sharpes)
    variance = math.fsum((value - mean) ** 2 for value in sharpes) / (len(sharpes) - 1)
    if variance <= 0.0:
        return 0.0
    count = len(sharpes)
    first = _NORMAL.inv_cdf(1.0 - 1.0 / count)
    second = _NORMAL.inv_cdf(1.0 - 1.0 / (count * math.e))
    return math.sqrt(variance) * ((1.0 - EULER_MASCHERONI) * first + EULER_MASCHERONI * second)


def deflated_sharpe_ratio(
    values: Sequence[float], trial_sharpes: Sequence[float]
) -> tuple[float, float]:
    """The DSR and the deflated benchmark it was measured against."""
    mean, deviation, skewness, kurtosis = _moments(values)
    ratio = mean / deviation
    benchmark = expected_maximum_sharpe(trial_sharpes)
    dsr = _psr_from_ratio(ratio, len(values), skewness, kurtosis, benchmark)
    return dsr, benchmark


def benjamini_hochberg(
    p_values: Sequence[float], *, q: float = 0.05
) -> tuple[tuple[bool, ...], tuple[float, ...]]:
    """Step-up FDR control: which hypotheses are rejected, and each one's adjusted p-value.

    The adjusted value is ``min_{j >= i} p_(j) * m / j`` over the ascending order, which is the
    smallest FDR at which that hypothesis would be rejected; it is therefore monotone in i even
    when the raw p-values are not.
    """
    if not 0.0 < q < 1.0:
        raise ValueError("q must lie strictly inside (0, 1)")
    raw = [float(value) for value in p_values]
    if any(not 0.0 <= value <= 1.0 for value in raw):
        raise ValueError("every p-value must lie in [0, 1]")
    count = len(raw)
    if count == 0:
        return (), ()
    order = sorted(range(count), key=lambda index: raw[index])
    adjusted = [0.0] * count
    running = 1.0
    for rank in range(count, 0, -1):
        index = order[rank - 1]
        running = min(running, raw[index] * count / rank)
        adjusted[index] = min(1.0, running)
    cutoff = next(
        (rank for rank in range(count, 0, -1) if raw[order[rank - 1]] <= rank / count * q),
        0,
    )
    rejected = [False] * count
    for rank in range(cutoff):
        rejected[order[rank]] = True
    return tuple(rejected), tuple(adjusted)


@dataclass(frozen=True)
class OverfitReport:
    """The statistics behind the verdict, so a reader can disagree with it."""

    observations: int
    trials: int
    sharpe: float
    sharpe_annualized: float
    skewness: float
    kurtosis: float
    psr: float
    deflated_benchmark: float
    dsr: float
    bh_adjusted_p: float
    bh_critical_p: float
    rejected_trials: int
    verdict: str
    reasons: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "observations": self.observations,
            "trials": self.trials,
            "sharpe": self.sharpe,
            "sharpe_annualized": self.sharpe_annualized,
            "skewness": self.skewness,
            "kurtosis": self.kurtosis,
            "psr": self.psr,
            "deflated_sharpe_threshold": self.deflated_benchmark,
            "dsr": self.dsr,
            "bh_adjusted_p": self.bh_adjusted_p,
            "bh_critical_p": self.bh_critical_p,
            "rejected_trials": self.rejected_trials,
            "verdict": self.verdict,
            "reasons": list(self.reasons),
        }


class OverfitTester:
    """Decide whether a selected strategy's Sharpe ratio survives its own search.

    ``returns`` is the selected strategy's realised series; ``trials`` is every series the search
    scored, and it must contain ``returns`` exactly -- a search whose winner cannot be located in
    its own family is not a family the correction can price, so that is an error rather than a
    guess.
    """

    def __init__(
        self,
        *,
        confidence: float = 0.95,
        false_discovery_rate: float = 0.05,
        annualization: float = 252.0,
    ) -> None:
        if not 0.5 < confidence < 1.0:
            raise ValueError("confidence must lie strictly inside (0.5, 1)")
        if not 0.0 < false_discovery_rate < 1.0:
            raise ValueError("false_discovery_rate must lie strictly inside (0, 1)")
        if annualization <= 0.0:
            raise ValueError("annualization must be positive")
        self.confidence = confidence
        self.false_discovery_rate = false_discovery_rate
        self.annualization = annualization

    def evaluate(
        self, returns: Sequence[float], trials: Sequence[Sequence[float]]
    ) -> OverfitReport:
        selected = _as_floats(returns)
        family = [_as_floats(series) for series in trials]
        if not family:
            raise ValueError("the trial family cannot be empty")
        position = next(
            (
                index
                for index, series in enumerate(family)
                if len(series) == len(selected) and series == selected
            ),
            None,
        )
        if position is None:
            raise ValueError(
                "the selected series is not one of the trials: the deflation would price a "
                "search that never produced this result"
            )

        mean, deviation, skewness, kurtosis = _moments(selected)
        ratio = mean / deviation
        psr = _psr_from_ratio(ratio, len(selected), skewness, kurtosis, 0.0)
        trial_sharpes = []
        trial_p_values = []
        for series in family:
            trial_mean, trial_deviation, trial_skew, trial_kurt = _moments(series)
            trial_ratio = trial_mean / trial_deviation
            trial_sharpes.append(trial_ratio)
            trial_p_values.append(
                1.0 - _psr_from_ratio(trial_ratio, len(series), trial_skew, trial_kurt, 0.0)
            )
        dsr, benchmark = deflated_sharpe_ratio(selected, trial_sharpes)
        rejected, adjusted = benjamini_hochberg(trial_p_values, q=self.false_discovery_rate)
        rank = (
            sorted(range(len(trial_p_values)), key=lambda index: trial_p_values[index]).index(
                position
            )
            + 1
        )

        reasons: list[str] = []
        if dsr < self.confidence:
            reasons.append(
                f"DSR {dsr:.4f} is below the {self.confidence:.2f} confidence bar: the best of "
                f"{len(family)} trials was expected to reach a Sharpe of "
                f"{benchmark:.4f} per observation, and this one reached {ratio:.4f}"
            )
        if adjusted[position] >= self.false_discovery_rate:
            reasons.append(
                f"BH-adjusted p {adjusted[position]:.4f} does not clear the "
                f"{self.false_discovery_rate:.2f} false-discovery rate"
            )
        verdict = PASS if not reasons else OVERFIT_REJECTED
        return OverfitReport(
            observations=len(selected),
            trials=len(family),
            sharpe=ratio,
            sharpe_annualized=ratio * math.sqrt(self.annualization),
            skewness=skewness,
            kurtosis=kurtosis,
            psr=psr,
            deflated_benchmark=benchmark,
            dsr=dsr,
            bh_adjusted_p=adjusted[position],
            bh_critical_p=self.false_discovery_rate * rank / len(family),
            rejected_trials=sum(rejected),
            verdict=verdict,
            reasons=tuple(reasons),
        )
