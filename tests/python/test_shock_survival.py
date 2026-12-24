# free signals: https://194-242-56-10.sslip.io/m/gh
"""The shock replay: deterministic, past-only, and the artifact the README points at.

Two properties matter more than any number in the chart. The replay must be *deterministic* --
the same frozen bytes must produce the same equity path -- and it must be *causal* -- a session's
decision may not use a session that had not happened yet. The second is tested by truncating the
tape and requiring the surviving prefix to be identical, which is the strongest form the
property takes: if any decision had peeked, the shorter tape would have decided differently.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import numpy as np
import pytest
from quantrisk.riskengine.engine import data_root
from quantrisk.service.shock import ShockTape, load_tape, replay, simulate

REPO_ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = REPO_ROOT / "benchmarks" / "shock_survival" / "results" / "shock_survival.json"
SVG = REPO_ROOT / "docs" / "assets" / "shock_survival.svg"


@pytest.fixture(scope="module")
def tape() -> ShockTape:
    return load_tape(data_root())


@pytest.fixture(scope="module")
def payload(tape: ShockTape) -> dict[str, object]:
    return replay(tape)


def test_the_committed_artifact_is_the_run_it_claims(tape, payload) -> None:
    committed = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert committed["schema"] == payload["schema"] == "quantrisk-shock-survival/1"
    assert committed["window"]["prices"] == payload["window"]["prices"]
    assert committed["window"]["implied_volatility"] == payload["window"]["implied_volatility"]
    assert committed["dates"] == payload["dates"]
    for arm in ("unprotected", "protected"):
        stored = committed["arms"][arm]
        fresh = payload["arms"][arm]
        assert stored["equity"] == fresh["equity"]
        assert stored["var99_breaches"] == fresh["var99_breaches"]
        assert stored["max_drawdown"] == pytest.approx(fresh["max_drawdown"], rel=0, abs=1e-12)
        assert stored["ruined"] == fresh["ruined"]

    # The latency block is a measurement of one run, so it is compared as a claim about itself:
    # the median must be sub-millisecond on the machine that produced the artifact, and the
    # iteration count must be the one the probe documents.
    latency = committed["latency"]
    assert latency["iterations"] >= 500
    # The README's hero prints this count; the claim is owned here rather than left to a
    # citation that the evidence freeze does not carry, because this artifact is not one of
    # the 95 frozen suite outputs. The pattern is also registered in the inventory owner table.
    pattern = r"(\d+) checks"
    printed = re.search(pattern, (REPO_ROOT / "README.md").read_text(encoding="utf-8"))
    assert printed is not None, "README no longer states the probe's iteration count"
    assert int(printed.group(1)) == latency["iterations"]
    assert 0.0 < latency["median_microseconds"] < 1000.0
    assert latency["p95_microseconds"] >= latency["median_microseconds"]


def test_the_two_arms_differ_in_survival_and_the_guard_is_what_differs(payload) -> None:
    unprotected = payload["arms"]["unprotected"]
    protected = payload["arms"]["protected"]
    assert unprotected["ruined"] is True
    assert unprotected["max_drawdown"] == pytest.approx(1.0)
    assert protected["ruined"] is False
    assert protected["max_drawdown"] < 0.35
    assert protected["final_equity"] > 0.0
    assert protected["reductions"] > 0
    assert payload["comparison"]["max_drawdown_ratio"] > 3.0


def test_truncating_the_tape_cannot_change_the_prefix(tape) -> None:
    """A decision that used tomorrow would decide differently on a tape that ends today."""
    full = simulate(tape, protected=True)
    cut = 400
    shorter = dataclasses.replace(
        tape,
        sessions=tape.sessions[:cut],
        closes=tape.closes[:cut],
        implied_volatility=tape.implied_volatility[:cut],
    )
    prefix = simulate(shorter, protected=True)
    assert prefix["equity"].size < full["equity"].size
    np.testing.assert_array_equal(prefix["equity"], full["equity"][: prefix["equity"].size])
    # Breach counts are totals, not a prefix measurement: the shorter tape simply has fewer
    # sessions to breach in. The equity path is the part that must agree element by element.
    assert prefix["var99_breaches"] <= full["var99_breaches"]


def test_the_figure_names_both_arms_and_is_not_a_placeholder() -> None:
    text = SVG.read_text(encoding="utf-8")
    assert "<svg" in text
    assert len(text) > 20_000
    assert "No guard" in text
    assert "Guard:" in text
