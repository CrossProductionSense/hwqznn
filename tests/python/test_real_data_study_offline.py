# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""The real-data study must run with no network, no key, and no drift.

`experiments/real_data_risk_study/` is the first part of this project that reasons about
actual markets, which makes it the part where a silent network dependency or a quietly
changed estimand would do the most reputational damage. These tests are the reason it
cannot: the fixtures are committed and self-verifying, the experiment is run with sockets
disabled, and the two claims most easily gotten wrong — that a labelled arm means what its
label says, and that a question the data cannot answer is refused rather than proxied — are
asserted directly.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import quantrisk
from quantrisk.data import fixtures
from quantrisk.experiments.evidence import VOLATILE_KEYS

REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE = "quantrisk.experiments.real_data_risk_study"
ARTIFACT = (
    REPO_ROOT / "experiments" / "real_data_risk_study" / "results" / "real_data_risk_study.json"
)


def _replay(directory: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run the study where it cannot overwrite frozen evidence.

    The study writes to the root it is given: `--out` names a temporary repository root and the
    artifact lands at the registry's path beneath it. Before Phase 3.3 absorbed this study there was
    no way to say that, so the tests copied `run.py` into a temporary directory and executed the
    copy -- which was a workaround for the same defect the move removes, because the script resolved
    its own output beside itself. It matters what this avoids: the first version of these tests
    executed the script in the repository, and a normal `pytest` run therefore rewrote a committed
    artifact on every invocation -- new timestamp, new provenance block, tree left dirty, and the
    evidence manifest reporting VOLATILE for a file nothing had deliberately regenerated. A test
    that mutates the evidence it is meant to verify is not a test of reproducibility, it is a source
    of variation.
    """
    command = [sys.executable, "-m", MODULE, "--out", str(directory)]
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
        env=env,
    )


HISTORY_SERIES = ("DGS10", "T10YIE", "VIXCLS")
WINDOW = "2014-01-01_2026-09-26"


def test_the_long_history_fixtures_exist_and_verify_themselves() -> None:
    for series_id in HISTORY_SERIES:
        fixture = fixtures.load(f"fred_{series_id}_{WINDOW}")
        assert fixture.provenance.verify(fixture.data), f"{series_id} does not match its hash"
        assert "used_by" in fixture.provenance.extra
        assert fixture.provenance.extra["used_by"] == "experiments/real_data_risk_study"
        rows = [line for line in fixture.text().splitlines()[1:] if line.strip()]
        assert len(rows) > 3_000, f"{series_id} has only {len(rows)} observations"


def test_no_fixture_claims_a_contactless_user_agent_was_enough() -> None:
    """Every long-history record must say it came from the current revision.

    The look-ahead exposure is the interesting thing about this dataset, so an artifact
    that omitted it would be the one way the provenance could mislead by omission.
    """
    for series_id in HISTORY_SERIES:
        fixture = fixtures.load(f"fred_{series_id}_{WINDOW}")
        note = fixture.provenance.note.lower()
        assert "current revision" in note
        assert "vintage" in note


def test_the_experiment_runs_with_sockets_disabled(tmp_path: Path) -> None:
    """Offline is a property of the code, not a promise in a comment.

    The child blocks `socket.socket` before importing anything, so a network call added
    later fails here rather than passing CI until the source site rate-limits it.
    """
    # Blocking `socket.socket` itself breaks `ssl`, which subclasses it at import time in a
    # fresh interpreter. `getaddrinfo` is where a name becomes an address and nothing
    # inherits from it, so refusing it closes every outbound path without collateral.
    #
    # It is installed as `sitecustomize` rather than exec'd around the module, because the block has
    # to be in place before the interpreter imports `quantrisk` at all -- `-m` gives the module a
    # real `__file__`, so the reason that made a copy necessary is gone, and the reason this one is
    # not.
    startup = tmp_path / "sitecustomize.py"
    startup.write_text(
        "import socket, urllib.request\n"
        "class Blocked(RuntimeError):\n"
        "    pass\n"
        "def _deny(*args, **kwargs):\n"
        "    raise Blocked('a socket was opened')\n"
        "socket.getaddrinfo = _deny\n"
        "socket.create_connection = _deny\n"
        "urllib.request.urlopen = _deny\n",
        encoding="utf-8",
    )
    environment = {"PYTHONPATH": str(tmp_path), "PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    completed = _replay(tmp_path, env=environment)
    assert "a socket was opened" not in completed.stderr, completed.stderr[-2000:]
    assert completed.returncode == 0, completed.stderr[-3000:]


#: Relative slack allowed between a committed result and a fresh run of it, on another platform.
#:
#: Measured, not guessed: the Linux runner's first fresh run of this study disagreed with the
#: macOS-committed artifact by at most 1.3e-14 relative (0.0006136533643794436 against
#: 0.0006136533643794354 in `mean_realised_variance`; 1.669464392772778 against
#: 1.6694643927727641 in `mean_effective_assets`; 3796.595675506823 against
#: 3796.595675506824 in the iid bootstrap standard error), while every integer, every boolean and
#: the whole covariance ranking matched exactly. That is `docs/limitations.md` #59 — the platform
#: libm owns the last one or two digits — reappearing here because the study chains differences,
#: exponentials and quantile interpolations across 586 windows. So the slack sits two orders of
#: magnitude above the observed spread and six below anything a reader would call a different
#: number, and it is applied to floats only: counts, verdicts and rankings must still match bit
#: for bit.
CROSS_PLATFORM_RELATIVE_SLACK = 1e-12


#: The fields a re-run is allowed to disagree on, read from the digest's own set rather than
#: restated here: the docstring below has always claimed "the same rule as the evidence
#: manifest's content digest", and the list it kept was a shorter one -- which is how
#: `test_a_fresh_run_reproduces_the_committed_artifact_exactly` went red on absorption 14 for the
#: single reason that `command` is volatile by declaration and Phase 3.3 rewrites it. `oracles` is
#: the one key this test waives that `VOLATILE_KEYS` does not: finding V2-23 names that gap, and
#: P3.5 settles which side moves. Until then the waiver lives here, where it is said out loud.
RUNTIME_FIELDS = VOLATILE_KEYS | {"oracles"}


def _results_only(payload: dict) -> dict:
    """Strip the fields that legitimately differ between runs.

    Same rule as the evidence manifest's content digest -- read from it, so the two cannot drift:
    a re-run changes when it ran, from which revision, on which machine, how long the clock said
    it took, and which command the registry says produces it.
    """
    stripped = {key: value for key, value in payload.items() if key not in RUNTIME_FIELDS}
    return json.loads(json.dumps(stripped))


def _assert_results_agree(fresh: object, committed: object, path: str = "") -> None:
    """Every number agrees within the platform slack; every non-number agrees exactly."""
    if isinstance(committed, bool) or isinstance(fresh, bool):
        if fresh != committed:
            raise AssertionError(f"{path}: {fresh!r} != {committed!r} (a verdict changed)")
        return
    if isinstance(committed, (int,)) and isinstance(fresh, int):
        if fresh != committed:
            raise AssertionError(f"{path}: {fresh} != {committed} (a count changed)")
        return
    if isinstance(committed, float) and isinstance(fresh, (int, float)):
        # Relative, with an absolute floor only for the two cases where a magnitude of zero makes
        # a ratio meaningless: 0.0 against 0.0 must be equal, and 0.0 against something tiny is
        # already caught by the first branch.
        scale = max(abs(committed), abs(fresh))
        slack = CROSS_PLATFORM_RELATIVE_SLACK * scale if scale else 0.0
        if abs(fresh - committed) > slack:
            raise AssertionError(
                f"{path}: {fresh!r} differs from the committed {committed!r} by more than "
                f"{CROSS_PLATFORM_RELATIVE_SLACK:.0e} relative — that is a changed result, "
                "not the platform's last digits"
            )
        return
    if isinstance(committed, dict) and isinstance(fresh, dict):
        assert set(fresh) == set(committed), (
            f"{path}: keys differ — only in fresh: {sorted(set(fresh) - set(committed))}, "
            f"only in committed: {sorted(set(committed) - set(fresh))}"
        )
        for key in committed:
            _assert_results_agree(fresh[key], committed[key], f"{path}/{key}")
        return
    if isinstance(committed, list) and isinstance(fresh, list):
        assert len(fresh) == len(committed), f"{path}: lengths differ"
        for index, (left, right) in enumerate(zip(fresh, committed, strict=True)):
            _assert_results_agree(left, right, f"{path}[{index}]")
        return
    assert fresh == committed, f"{path}: {fresh!r} != {committed!r}"


def test_a_fresh_run_reproduces_the_committed_artifact_exactly(tmp_path: Path) -> None:
    """Re-running must reproduce every number, or the artifact is a dated accident.

    This is the reproducibility claim of the whole project applied to the one experiment that
    reasons about real markets, where a silent dependence on when it ran would be most damaging.
    Integers, verdicts and rankings are compared bit for bit. Floats get the platform slack
    documented on `CROSS_PLATFORM_RELATIVE_SLACK`, because the first version of this test demanded
    exact equality and the Linux runner immediately failed it over 1e-14 differences in the last
    digits -- `docs/limitations.md` #59, re-learned the expensive way. Nothing here is sampled from
    a live source, so the only legitimate variation left is which libm computed it.
    """
    committed = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    before = ARTIFACT.read_bytes()
    completed = _replay(tmp_path)
    assert completed.returncode == 0, completed.stderr[-3000:]
    fresh = json.loads(
        (
            tmp_path / "experiments/real_data_risk_study/results/real_data_risk_study.json"
        ).read_text()
    )
    _assert_results_agree(_results_only(fresh), _results_only(committed))
    # The committed artifact is the evidence; a test that regenerated it would make the next
    # assertion below about the test rather than about the experiment.
    assert ARTIFACT.read_bytes() == before, "the test run modified a committed artifact"


def test_headline_finding_gaussian_99_miscalibrates_on_real_data() -> None:
    """The point of the study, encoded so a regression in either direction is noticed.

    Phase 5 predicted on synthetic t(3) data that a Gaussian fit would over-reject at 99 %.
    Real data must show the same failure or the synthetic result is not evidence about
    anything; and the historical estimator must *not* fail, or the finding is just "all
    estimators are bad", which is not what was measured.
    """
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    per = payload["A_estimator_validity"]["per_estimator"]
    gaussian_99 = next(r for r in per["gaussian"] if r["confidence"] == 0.99)
    historical_99 = next(r for r in per["historical"] if r["confidence"] == 0.99)

    assert gaussian_99["realised_violation_rate"] > gaussian_99["nominal_violation_rate"]
    assert not gaussian_99["covers_nominal"], (
        "the Gaussian 99 % interval now covers nominal; the headline finding has changed "
        "and every document quoting it must be re-checked"
    )
    assert historical_99["covers_nominal"], "the historical estimator's calibration claim broke"
    assert historical_99["realised_violation_rate"] < gaussian_99["realised_violation_rate"], (
        "historical is no longer closer to nominal than gaussian on real data"
    )


def test_the_sensitivity_arm_labelled_as_documented_is_the_documented_book() -> None:
    """The label has to mean the thing.

    The first version of `exposure_sensitivity` scaled raw factor moves by unit weights and
    called the result "as documented", while question A scaled them by EXPOSURES. The two
    disagreed by a factor of two and the figure looked like it confirmed the headline.
    """
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    per = payload["A_estimator_validity"]["per_estimator"]
    for estimator in ("historical", "gaussian"):
        reference = next(r for r in per[estimator] if r["confidence"] == 0.99)
        arm = payload["exposure_sensitivity"]["as_documented"]["headline"][f"{estimator}_99%"]
        assert arm == reference["realised_violation_rate"], (
            f"the as_documented arm disagrees with question A for {estimator}"
        )


def test_uniform_rescaling_cannot_change_a_violation_rate() -> None:
    """VaR is positively homogeneous, so a uniformly scaled book cannot re-violate.

    Asserted rather than observed because the alternative is publishing three identical
    rows under the heading "sensitivity", which invites a reader to conclude the result is
    exposure-dependent when nothing was varied.
    """
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    arms = payload["exposure_sensitivity"]
    for estimator in ("historical", "gaussian"):
        base = arms["as_documented"]["headline"][f"{estimator}_99%"]
        for label in ("half_documented", "double_documented"):
            assert arms[label]["headline"][f"{estimator}_99%"] == base


def test_headline_scalars_are_the_rows_and_blocks_they_cite() -> None:
    """The suite aggregates this artifact through `headline`, so that block is load-bearing.

    It is written as references to the objects below it, and a reference can still point at
    the wrong row -- a 95 % rate under a 99 % label would be exactly the kind of silent
    mislabelling this study already caught once in `exposure_sensitivity`. Re-derive each
    scalar from its source here instead of trusting the naming.
    """
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    headline = payload["headline"]
    per = payload["A_estimator_validity"]["per_estimator"]
    gaussian_99 = next(r for r in per["gaussian"] if r["confidence"] == 0.99)
    historical_99 = next(r for r in per["historical"] if r["confidence"] == 0.99)

    assert headline["evaluation_rows"] == payload["A_estimator_validity"]["evaluation_rows"]
    assert headline["gaussian_99_realised_violation_rate"] == gaussian_99["realised_violation_rate"]
    assert (
        headline["gaussian_99_exact_interval_excludes_nominal"]
        is not (gaussian_99["covers_nominal"])
    )
    assert (
        headline["historical_99_realised_violation_rate"]
        == historical_99["realised_violation_rate"]
    )
    assert headline["violations"] == payload["B_coverage_tests"]["violations"]
    for test_name in (
        "kupiec",
        "christoffersen_independence",
        "christoffersen_conditional_coverage",
    ):
        assert headline[f"{test_name}_p_value"] == payload["B_coverage_tests"][test_name]["p_value"]
    assert headline["run_test_z"] == payload["B_clustering_evidence"]["run_test_z"]
    assert (
        headline["block_over_iid_bootstrap_se_ratio"]
        == payload["C_bootstrap_standard_errors"]["block_over_iid"]
    )
    assert (
        headline["covariance_ranking_best_to_worst"]
        == payload["D_covariance"]["ranked_best_to_worst_by_realised_variance"]
    )


def test_questions_the_data_cannot_answer_are_refused_not_proxied() -> None:
    """The two refusals are the part of this study a reviewer should trust most."""
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    refused = {entry["question"] for entry in payload["refusals"]}
    assert len(refused) == 3
    coverage = next(q for q in refused if "coverage" in q)
    entry = next(e for e in payload["refusals"] if e["question"] == coverage)
    assert "circular" in entry["refused"] or "by construction" in entry["refused"]
    assert "artifact" in entry["refused"], "the discarded 1.000 measurement must be named"


def test_the_study_uses_no_oracle_for_its_risk_numbers() -> None:
    """SciPy supplies the interval arithmetic only; every risk number is ours."""
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert "none used" in payload["oracles"]["tool"]
    assert payload["environment"]["quantrisk_version"] == quantrisk.version()


def test_look_ahead_exposure_is_stated_rather_than_denied() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert "current revision" in payload["look_ahead"]["residual_exposure"]
    assert "ALFRED" in payload["look_ahead"]["residual_exposure"]
