# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""The evidence tooling is project code too, so it gets tested like project code.

Every artifact in `experiments/` and `benchmarks/` carries the output of these
helpers. If `environment()` dropped a field, `sha256_file` disagreed with the
standard hash, or the manifest leaked machine-specific paths, the frozen evidence
chain of Phase 10 would be quietly unverifiable.
"""

from __future__ import annotations

import ast
import csv
import dataclasses
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import quantrisk
import yaml
from quantrisk.experiments.evidence import content_digest
from quantrisk.experiments.metadata import (
    REPO_ROOT,
    artifact_manifest,
    describe_provenance,
    environment,
    git_availability,
    package_versions,
    parse_porcelain_status,
    repo_relative,
    sha256_file,
    working_tree_state,
)
from quantrisk.experiments.registry import CATEGORIES, TASKS_BY_ID


def test_parse_porcelain_status_reports_paths_not_status_prefixes() -> None:
    stdout = (
        " M python/quantrisk/__init__.py\n"
        "M  CMakeLists.txt\n"
        "?? cpp/src/risk/measures.cpp\n"
        "R  old/name.hpp -> new/name.hpp\n"
        "D  removed/file.cpp\n"
        "\n"
    )
    assert parse_porcelain_status(stdout) == [
        "CMakeLists.txt",
        "cpp/src/risk/measures.cpp",
        "new/name.hpp",
        "python/quantrisk/__init__.py",
        "removed/file.cpp",
    ]


def test_parse_porcelain_status_is_empty_for_a_clean_tree() -> None:
    assert parse_porcelain_status("") == []
    assert parse_porcelain_status("\n") == []
    assert parse_porcelain_status("  \n") == []


def test_environment_carries_every_fact_the_protocol_requires() -> None:
    facts = environment()
    required = {
        "generated_at_utc",
        "quantrisk_version",
        "git_commit",
        "working_tree_dirty",
        "uncommitted_paths",
        "provenance",
        "cpp_compiler",
        "cpp_arch",
        "cpp_os",
        "cpp_build_type",
        "cpp_standard",
        "cpp_flags",
        "python_platform",
        "python_machine",
        "packages",
    }
    assert required <= set(facts), required - set(facts)
    assert facts["quantrisk_version"] == quantrisk.version()
    assert facts["packages"]["quantrisk"] == quantrisk.version()
    assert facts["packages"]["python"]
    assert "C++20" in facts["cpp_standard"]
    assert facts["provenance"]


def test_provenance_states_which_commit_the_numbers_belong_to() -> None:
    # The configure-time stamp is not the code that ran, so each of the four
    # reachable situations has to be described differently rather than one
    # confident sentence being reused for all of them.
    assert "git is unavailable" in describe_provenance(None, "abc", None)
    dirty = describe_provenance("abc", "abc", True)
    assert "uncommitted" in dirty and "abc" in dirty
    stale = describe_provenance("abc", "xyz", False)
    assert "rebuild" in stale and "xyz" in stale and "abc" in stale
    clean = describe_provenance("abc", "abc", False)
    assert "clean working tree at abc" in clean and "rebuild" not in clean


def test_environment_distinguishes_run_time_head_from_the_binary_stamp() -> None:
    facts = environment()
    assert facts["binary_git_commit"] == quantrisk.build_metadata()["git_commit"]
    # Both are 12-character abbreviations, so a comparison is meaningful.
    assert len(facts["git_commit"]) in (7, 12, len("unknown")) or facts["git_commit"] == "unknown"


def test_uncommitted_paths_are_relative_and_never_escape_the_repository() -> None:
    state = working_tree_state()
    for path in state["uncommitted_paths"]:
        assert not path.startswith("/")
        assert not path.startswith("..")


def test_an_absent_git_reports_which_kind_of_absence_it_is(tmp_path: Path, monkeypatch) -> None:
    """V2-14: `None` is the right value for a field and the wrong answer to the reader's question.

    Off-repo -- which is every installed user, and was the state the first clean-venv probe of
    `tools/verify_installed_surface.py` ran in -- `working_tree_state()` returned
    `{"working_tree_dirty": None, "uncommitted_paths": []}`. A reader holding that artifact could
    not tell "git refused" from "git said clean", and the empty path list looks like an answer. So
    the absence now carries the condition that produced it, and this pins both directions: a
    directory outside any work tree names that, and this checkout still reports a decided value with
    no absence attached.
    """
    here = working_tree_state()
    answered = git_availability()
    monkeypatch.setattr("quantrisk.experiments.metadata.REPO_ROOT", tmp_path)
    state = working_tree_state()
    assert state["working_tree_dirty"] is None
    assert state["uncommitted_paths"] == []
    reason = state["git_unavailable_because"]
    assert "not a Git work tree" in reason, reason

    assert here["working_tree_dirty"] in (True, False), here
    assert "git_unavailable_because" not in here
    assert answered == "git answers"


def test_sha256_file_matches_the_standard_hash_of_the_same_bytes(tmp_path: Path) -> None:
    payload = bytes(range(256)) * 40
    target = tmp_path / "payload.bin"
    target.write_bytes(payload)
    assert sha256_file(target) == hashlib.sha256(payload).hexdigest()
    assert sha256_file(str(target)) == hashlib.sha256(payload).hexdigest()


def test_sha256_file_of_an_empty_file_is_the_empty_digest(tmp_path: Path) -> None:
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    assert sha256_file(empty) == hashlib.sha256(b"").hexdigest()


def test_sha256_file_reports_a_missing_file_instead_of_hashing_nothing(
    tmp_path: Path,
) -> None:
    with pytest.raises(OSError):
        sha256_file(tmp_path / "absent.bin")


def test_manifest_is_repo_relative_and_carries_sizes(tmp_path: Path) -> None:
    inside = REPO_ROOT / "tests" / "python" / "test_artifact_metadata.py"
    entries = artifact_manifest([inside, tmp_path / "absent.txt"])
    assert len(entries) == 1, "absent files must be skipped, not hashed"
    assert entries[0]["path"] == "tests/python/test_artifact_metadata.py"
    assert not entries[0]["path"].startswith("/")
    assert entries[0]["bytes"] == str(inside.stat().st_size)
    assert entries[0]["sha256"] == hashlib.sha256(inside.read_bytes()).hexdigest()


def test_repo_relative_keeps_repository_paths_short(tmp_path: Path) -> None:
    assert repo_relative(REPO_ROOT / "README.md") == "README.md"
    # Anything outside the repository has no relative form to report, so it is
    # returned as the absolute path rather than a fabricated `../..` climb.
    outside = tmp_path / "elsewhere.csv"
    assert repo_relative(outside) == str(outside.resolve())


def test_package_versions_records_the_running_interpreter() -> None:
    versions = package_versions()
    assert versions["python"] == sys.version.split()[0]
    assert versions["quantrisk"] == quantrisk.version()


SUITE = REPO_ROOT / "tools" / "run_benchmark_suite.py"

#: Every layout a runnable unit can live at: the two the repository uses today and the two
#: Phase 3.3 absorbs into. Kept beside the loader so both sides of the parity guards read alike.
RUNNABLE_UNIT_PATTERNS = (
    "experiments/*/run.py",
    "benchmarks/*/*.py",
    "python/quantrisk/experiments/*/__main__.py",
    "python/quantrisk/benchmarks/*/*.py",
)


def _aggregate(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """Run the suite in aggregate-only mode, writing outside the tracked tree.

    `--no-run` is what makes this affordable in CI: no benchmark executes, so the test
    costs milliseconds and still covers the whole claim that matters — that every headline
    number the summary publishes can still be found at the key path it names. When a
    benchmark script renames a field, this is what fails, rather than the summary quietly
    losing a row.
    """
    return subprocess.run(
        [sys.executable, str(SUITE), "--no-run", "--out", str(tmp_path)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_suite_aggregates_every_member_from_the_artifacts_on_disk(tmp_path: Path) -> None:
    completed = _aggregate(tmp_path)
    assert completed.returncode == 0, completed.stderr[-4000:]
    assert "0 failed, 0 skipped" in completed.stdout, completed.stdout
    for name in ("suite_run.json", "suite_headline.csv", "suite_summary.md"):
        assert (tmp_path / name).exists(), f"{name} was not written"
    assert (tmp_path / "validation_envelope.png").stat().st_size > 1000


def test_suite_run_json_records_a_member_for_each_registered_script(tmp_path: Path) -> None:
    completed = _aggregate(tmp_path)
    assert completed.returncode == 0, completed.stderr[-4000:]
    suite = json.loads((tmp_path / "suite_run.json").read_text(encoding="utf-8"))
    keys = [member["key"] for member in suite["members"]]
    assert len(keys) == len(set(keys)) == suite["totals"]["members"]
    kinds = {member["kind"] for member in suite["members"]}
    assert kinds == {"correctness_benchmark", "performance_benchmark", "statistical_experiment"}
    for member in suite["members"]:
        assert Path(REPO_ROOT / member["script"]).exists()
        assert Path(REPO_ROOT / member["artifact"]).exists()
        assert member["metrics"], f"{member['key']} publishes nothing"
        assert member["artifact_sha256"] == sha256_file(REPO_ROOT / member["artifact"])


def test_the_suite_member_list_carries_no_path_of_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D3 makes the registry the only place a task's path is written, so the suite may hold none.

    Finding V2-03's mechanism is one path typed into two files: the member list and every study
    both named `experiments/<task>/run.py`, and the copy is what a move forgets. Comparing the two
    lists for equality would pass forever for a hand-copied pair, so the guard is structural
    instead -- a member stores no source, artifact or category of its own -- and it is shown able
    to fail by making the registry disagree and watching the member follow it.
    """
    module = _load_suite_module()
    stored = {field.name for field in dataclasses.fields(module.Member)}
    copied = sorted(stored & {"script", "artifact", "kind"})
    assert not copied, f"the member list still stores its own {copied}"
    member = next(each for each in module.MEMBERS if each.key == "stress_testing")
    probe = dataclasses.replace(
        TASKS_BY_ID["stress_testing"],
        source="probe/moved.py",
        artifact="probe/moved.json",
        category="performance_benchmark",
    )
    monkeypatch.setitem(module.TASKS_BY_ID, "stress_testing", probe)
    assert member.script == "probe/moved.py"
    assert member.artifact == "probe/moved.json"
    assert member.kind == "performance_benchmark"


def test_every_registry_task_is_aggregated_by_exactly_one_member(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A task the suite does not read publishes no headline number, and silence used to hide it.

    The member list and the registry now describe the same work by construction, so what this
    guards is not a stale string but a missing row: a study absorbed into the package with no
    member entry keeps its artifact on disk and appears nowhere in `suite_summary.md`. Both
    directions are compared, and the sides are computed independently -- the keys are read off the
    runner's objects, the ids off the installed package.
    """
    members = _load_suite_members()
    keys = [member.key for member in members]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    assert not duplicates, f"a member key appears more than once: {duplicates}"
    registry_ids = sorted(TASKS_BY_ID)
    assert sorted(keys) == registry_ids, (
        f"members with no registry entry: {sorted(set(keys) - set(registry_ids))}; "
        f"registry tasks with no member: {sorted(set(registry_ids) - set(keys))}"
    )
    assert {member.kind for member in members} == set(CATEGORIES), (
        "the suite groups a category the registry does not declare, so a row would land in no "
        "section of the summary"
    )

    # V4-06. The comparison above reads the *declared* member tuple. Nothing compared the artifact a
    # run writes, so a job that wrote eighteen members while its log said nineteen kept every gate
    # green -- the census was a by-product of a job, not a reading. This asks the same two-way
    # question of the product: the artifact's keys against the registry, its statuses against
    # `passed`, and its totals against the list they describe.
    from tools.inventory_orphan_code import with_extras_census

    reading = with_extras_census()
    assert reading["available"], reading
    assert reading["gap"] == 0, f"the suite artifact and the registry disagree: {reading}"

    # V5-02, F4. The comparison above asks whether the artifact's members are the registry's. This
    # asks the other question the two CI vantages made visible: which commit does the artifact say
    # its numbers belong to, and can that claim be checked? A file cannot carry the SHA of the
    # commit that contains it, so the committed artifact is expected to name an earlier revision
    # and attribute the difference; a fresh one is expected to name the tip. The forged copy is the
    # proof that the reading reddens rather than only printing, which is what `gap: 0` from two
    # vantages without a comparison could not do.
    from tools import inventory_orphan_code as collector
    from tools.inventory_orphan_code import artifact_revision

    revision = artifact_revision()
    assert revision["available"], revision
    assert revision["gap"] == 0, f"the artifact's revision claim does not hold: {revision}"
    assert revision["tip_being_verified"], revision
    assert revision["vantage"], revision

    forged_payload = json.loads(collector.BENCHMARK_SUITE_RUN.read_text(encoding="utf-8"))
    forged_payload["repository"]["git_commit"] = "deadbeefdead"
    forged = tmp_path / "suite_run.json"
    forged.write_text(json.dumps(forged_payload), encoding="utf-8")
    monkeypatch.setattr(collector, "BENCHMARK_SUITE_RUN", forged)
    forged_reading = artifact_revision()
    assert forged_reading["gap"] > 0, (
        "the revision reading accepted a commit this repository does not hold and that the "
        f"artifact's own provenance does not name: {forged_reading}"
    )

    # V7 H1. The deadbeef forgery proves that a *nonexistent* revision reddens. V6 pinned the
    # committed artifact to 17df062040b8 in prose, and nothing checked that decision: a different
    # real commit with a provenance rewritten to match it passed every V5 check. Both sides of the
    # declaration are now forged. A committed file cannot carry the SHA of the commit that
    # contains it, so matches_tip is necessarily false here and the pin always applies; the
    # benchmark job's fresh artifact is the one exempt vantage, not a way around the check.
    assert revision["pinned_revision"] == "17df062040b8", revision
    assert revision["pin_holds"] is True, revision
    original_ceilings = collector.CEILINGS_PATH
    committed_path = collector.REPO_ROOT / revision["artifact"]

    other_revision = "bb914624801bbddeee091914bd42bc39ad4f7d9d"
    payload = json.loads(forged.read_text(encoding="utf-8"))
    payload["repository"]["git_commit"] = other_revision
    payload["repository"]["provenance"] = (
        f"ran from {other_revision[:12]} plus the uncommitted changes listed in "
        "uncommitted_paths; the extension binary was configured at af7595749188"
    )
    forged.write_text(json.dumps(payload), encoding="utf-8")
    drifted = artifact_revision()
    assert drifted["gap"] >= 1, f"the artifact moved off its pin without a refusal: {drifted}"
    assert drifted["pin_holds"] is False, drifted
    assert any("pins it to" in problem for problem in drifted["problems"]), drifted

    monkeypatch.setattr(collector, "BENCHMARK_SUITE_RUN", committed_path)
    ceilings_payload = json.loads(original_ceilings.read_text(encoding="utf-8"))
    row = next(
        item for item in ceilings_payload["ceilings"] if item["key"] == "artifact_revision_gap"
    )
    forged_ceilings = tmp_path / "refactor_ceilings.json"
    row["pinned_revision"] = "deadbeefdead"
    forged_ceilings.write_text(json.dumps(ceilings_payload), encoding="utf-8")
    monkeypatch.setattr(collector, "CEILINGS_PATH", forged_ceilings)
    wrong_pin = artifact_revision()
    assert wrong_pin["gap"] > 0 and wrong_pin["pin_holds"] is False, wrong_pin
    assert any("pins it to" in problem for problem in wrong_pin["problems"]), wrong_pin

    del row["pinned_revision"]
    forged_ceilings.write_text(json.dumps(ceilings_payload), encoding="utf-8")
    missing_pin = artifact_revision()
    assert missing_pin["gap"] > 0 and missing_pin["pinned_revision"] is None, missing_pin
    assert any("no usable pinned_revision" in p for p in missing_pin["problems"]), missing_pin

    monkeypatch.setattr(collector, "CEILINGS_PATH", original_ceilings)
    fresh_payload = json.loads(committed_path.read_text(encoding="utf-8"))
    fresh_payload["repository"]["git_commit"] = revision["tip_being_verified"]
    fresh_payload["repository"]["provenance"] = (
        f"ran from {revision['tip_being_verified'][:12]} plus the uncommitted changes listed "
        "in uncommitted_paths; the extension binary was configured at af7595749188"
    )
    fresh = tmp_path / "fresh_suite_run.json"
    fresh.write_text(json.dumps(fresh_payload), encoding="utf-8")
    monkeypatch.setattr(collector, "BENCHMARK_SUITE_RUN", fresh)
    fresh_reading = artifact_revision()
    assert fresh_reading["matches_tip"] is True, fresh_reading
    assert fresh_reading["gap"] == 0, (
        f"the pin check would fail a green benchmark job's fresh upload: {fresh_reading}"
    )
    assert fresh_reading["pin_holds"] is None, fresh_reading
    assert "not applicable" in fresh_reading["pin_check"], fresh_reading


def test_suite_headline_csv_is_machine_readable_and_points_at_its_source(
    tmp_path: Path,
) -> None:
    completed = _aggregate(tmp_path)
    assert completed.returncode == 0, completed.stderr[-4000:]
    with (tmp_path / "suite_headline.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    for row in rows:
        # Re-walk the key path here, independently of the runner's own `dig`. If the two
        # ever disagree, the published number is not the number the artifact holds.
        node: object = json.loads((REPO_ROOT / row["artifact"]).read_text(encoding="utf-8"))
        for key in row["source_keys"].split(" / "):
            assert isinstance(node, dict) and key in node, f"{row['member']}: {key} missing"
            node = node[key]
        assert json.dumps(node, sort_keys=True) == row["value_json"], row
        assert json.loads(row["value_json"]) == node


def test_unknown_member_is_an_error_rather_than_an_empty_run(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, str(SUITE), "--no-run", "--only", "not_a_member", "--out", str(tmp_path)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 2
    assert "unknown member" in completed.stderr
    assert not (tmp_path / "suite_run.json").exists()


def _numbered_limitation_entries() -> int:
    text = (REPO_ROOT / "docs" / "limitations.md").read_text(encoding="utf-8")
    numbers = [int(m.group(1)) for m in re.finditer(r"^(\d+)\. \*\*", text, flags=re.M)]
    assert numbers == list(range(1, len(numbers) + 1)), "limitation numbering has a gap"
    return len(numbers)


def _folded_document(relative: str) -> str:
    """A document with its line breaks folded to single spaces.

    Prose re-wraps and a claim is one statement, so a pattern written with a literal space is blind
    to the occurrence the file happens to split. The claim inventory reads this view, and a spelling
    it marks owned has to be a spelling its owner guard can actually see --
    `docs/reproducibility.md` carried `204 tests under` / `CTest either way` unpoliced since a later
    edit moved that break.
    """
    return " ".join((REPO_ROOT / relative).read_text(encoding="utf-8").split())


def test_the_documents_that_count_python_tests_count_the_ones_that_exist() -> None:
    """A test count is the third number this repository restates in prose and gets stale.

    `docs/integrity_audit.md` records `v1.0.0` quoting both 330 and 319 for the same tag while
    the runner printed a third number, so this closes it the way the limitation count was
    closed: re-collect the suite in a subprocess and compare. Collect-only, because the
    subprocess must not run the 342 benchmarks it would otherwise be counting.

    The CI figure is not asserted here — reproducing it would mean uninstalling the oracles
    from inside the test session — but it is quoted from the runner's own log, and
    `docs/limitations.md` #63 explains why the two numbers differ.

    A later change to that pair exposed a fourth failure mode: only the half belonging to the
    current environment is compared with `total`, so a stale with-oracles figure is invisible on a
    runner without the extra. Every restatement within a document, and the pair across all five
    documents, must now agree as well. That is a comparison neither environment can be blind to,
    and it is what keeps both plant samples observable on either side of the split.
    """
    total = _collect_in_this_environment()

    # Both environments are documented, and each one checks its own figure. The CI
    # `build-and-test` lane installs without the `oracles` extra, four oracle-gated modules
    # collapse into four skip records instead of the 69 cases they hold, and the run collects
    # 284 rather than 353 -- so a guard that asserted only the with-oracles number would either
    # fail on the runner or have to be told to ignore it, which is how the two figures drifted
    # apart in the first place.
    with_oracles = r"(\d+)\s+pytest\s+tests\s+with\s+the\s+`oracles`\s+extra"
    without_oracles = r"collects\s+(\d+)\s+tests\s+without\s+it"
    # Two further forms restate the same pair -- a then/now table row and a comment on the offline
    # reproduction command -- and neither used to be checked, which is how `388` and `319` survived
    # in `docs/interview_defense.md` after the headline above them had moved. They are checked
    # against the document's own two figures rather than against this run's total: each belongs to
    # one environment, so comparing either to `total` would go red on the CI lane for the right
    # reason.
    #
    # A third round of the same lesson: Q11 restates the pair as "386 Python tests with the
    # validation oracles installed — 295 without them", which no pattern above matched, so the
    # sentence kept a count two releases behind while its own document's headline was current. A
    # restatement guards only in the wording it recognises, so these two phrasings are now policed
    # too rather than left to whichever reader notices the disagreement between two sentences.
    table_pair = r"198\s*/\s*(\d+)\s+now"
    command_count = r"python -m pytest -q\s+#\s+(\d+)\s+Python tests"
    oracle_prose = r"(\d+)\s+Python tests with the validation oracles installed"
    offline_prose = r"[—-]\s*(\d+)\s+without them"
    documents = ("docs/interview_defense.md", "docs/limitations.md", "docs/reproducibility.md")
    stated: dict[str, tuple[int, int]] = {}
    for name in documents:
        # Fold the document's line breaks before searching it. A claim is one statement and prose
        # re-wraps it: `... the 69 cases they` / `hold ...` is invisible to a pattern written with a
        # literal space, and the reading of `docs/reproducibility.md`'s C++ count had been silently
        # unpoliced since a later edit moved that break (finding 70). The claim inventory reads the
        # same folded view, so a span it calls owned is a span these comparisons actually see.
        text = _folded_document(name)
        high = re.search(with_oracles, text)
        low = re.search(without_oracles, text)
        assert high and low, f"{name} does not state both Python test counts"
        # Only one half of the pair is measurable in a given environment, so a guard that
        # compared just that half with `total` would be blind to the other one on a CI lane
        # without the oracles. Every restatement inside a document, and every document's pair,
        # is therefore checked against the first one as well -- a comparison any environment
        # can make. This is what keeps the high figure checkable on the runner, not just on a
        # workstation that happens to have the extras installed.
        for value in re.findall(with_oracles, text):
            assert value == high.group(1), (
                f"{name} states the with-oracles total as {value} in one place and "
                f"{high.group(1)} in another"
            )
        for value in re.findall(without_oracles, text):
            assert value == low.group(1), (
                f"{name} states the offline total as {value} in one place and "
                f"{low.group(1)} in another"
            )
        stated[name] = (int(high.group(1)), int(low.group(1)))
        for pattern, expected, label in (
            (table_pair, high.group(1), "the with-oracles table row"),
            (command_count, low.group(1), "the offline command comment"),
            (oracle_prose, high.group(1), "the with-oracles prose figure"),
            (offline_prose, low.group(1), "the without-oracles prose figure"),
        ):
            for value in re.findall(pattern, text):
                assert value == expected, (
                    f"{name} states {label} as {value} while its headline says {expected}"
                )
        # Two more restatements of the same pair, both found by the inventory rather than by
        # reading. The rehearsal sheet gives the difference the four oracle-gated modules make
        # ("the 69 cases they hold") and the right-hand half of its own provenance row
        # ("`v1.0.0`, 204 / 507 now"), and neither pattern above reaches either, so a re-freeze
        # that moves 507 would leave both behind beside a headline that had been synced.
        case_gap = r"(?:instead of|rather than) the (\d+) cases they\s+hold"
        now_pair = r"`v1\.0\.0`, \d+ / (\d+) now"
        for pattern, expected, label in (
            (
                case_gap,
                int(high.group(1)) - int(low.group(1)),
                "the cases the four oracle-gated modules hold",
            ),
            (now_pair, high.group(1), "the with-oracles half of the provenance row"),
        ):
            for value in re.findall(pattern, text):
                assert int(value) == int(expected), (
                    f"{name} states {label} as {value}, while its own headline pair is "
                    f"{high.group(1)} with the oracles and {low.group(1)} without "
                    f"(the difference is {expected})"
                )
        documented = int(high.group(1)) if _oracles_present() else int(low.group(1))
        assert documented == total, (
            f"{name} says {documented} for this environment; pytest collects {total}. "
            f"oracles present: {_oracles_present()}"
        )

    # The report gives the same pair in LaTeX prose -- "460 pytest tests with the validation oracles
    # installed, 391 collected without them" -- where none of the patterns above reaches it. It said
    # 411 and 342 until this phase read it, two releases after both numbers stopped being true.
    report = (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    tex_high = re.search(
        r"(\d+)\s+pytest\s+tests\s+with\s+the\s+validation\s+oracles\s+installed", report
    )
    tex_low = re.search(r"(\d+)\s+collected\s+without\s+them", report)
    assert tex_high and tex_low, "the report no longer states both Python test counts"
    stated["paper/technical_report.tex"] = (int(tex_high.group(1)), int(tex_low.group(1)))
    assert len({pair[0] for pair in stated.values()}) == 1, (
        f"the documents disagree on the with-oracles total: {stated}"
    )
    assert len({pair[1] for pair in stated.values()}) == 1, (
        f"the documents disagree on the offline total: {stated}"
    )
    tex_documented = int(tex_high.group(1)) if _oracles_present() else int(tex_low.group(1))
    assert tex_documented == total, (
        f"the report says {tex_documented} for this environment; pytest collects {total}. "
        f"oracles present: {_oracles_present()}"
    )

    # The sheet's behavioural spelled count (#95) is not a total: it claims exactly one test
    # re-executes the published benchmark script. The suite is the producer, and a second test
    # taking up the same trick is the failure this catches rather than a fact somebody has to
    # retype. The predicate is the spawn shape rather than the flag, because a guard's own source
    # has to name the flag it searches for: a file that merely mentions it in a comment would be
    # counted by the file doing the counting.
    flag = '"--quick"'
    interpreter = "sys.executable"
    sheet_text = _folded_document("docs/interview_defense.md")

    def re_executes_the_script(text: str) -> bool:
        return any(flag in line and interpreter in line for line in text.splitlines())

    re_runners = sorted(
        path.name
        for path in (REPO_ROOT / "tests" / "python").glob("*.py")
        if re_executes_the_script(path.read_text(encoding="utf-8"))
    )
    assert re_runners, "no test re-executes the published benchmark script, so the count is zero"
    found = re.search(r"(\w+) tests? re-executes? the published benchmark script", sheet_text)
    assert found, "the sheet no longer counts the test that re-executes the benchmark script"
    assert _as_int(found.group(1)) == len(re_runners), (
        f"the sheet reads {found.group(1)!r} test re-executing the published script while "
        f"{re_runners} spawn it"
    )


def _declared_layout(text: str) -> list[str]:
    """The paths named in `docs/architecture.md` §5's fenced block, brace groups expanded."""
    block = re.search(r"## 5\..*?```text\n(.*?)```", text, flags=re.S)
    assert block, "architecture.md no longer carries the §5 layout block in the expected form"
    paths: list[str] = []
    # Newlines separate items in the block; the middot separates the items written on one line. A
    # brace group may itself be wrapped across lines, so those continuations are rejoined first.
    lines: list[str] = []
    for raw in block.group(1).splitlines():
        if lines and lines[-1].count("{") > lines[-1].count("}"):
            lines[-1] = f"{lines[-1]} {raw.strip()}"
        else:
            lines.append(raw.strip())
    for line in lines:
        for token in line.split("\u00b7"):
            token = token.split("(")[0].strip()  # prose aside, not a path
            if not token:
                continue
            brace = re.match(r"^(.*)\{([^}]*)\}(.*)$", token)
            if brace:
                head, choices, tail = brace.groups()
                # A wrapped brace list gains a space at the join, so each member is trimmed.
                paths += [f"{head}{choice.strip()}{tail}" for choice in choices.split(",")]
            else:
                paths.append(token)
    return [path.strip().rstrip("/") for path in paths if path.strip()]


def test_documents_that_count_the_paper_chapters_agree_with_the_source() -> None:
    r"""The technical report's chapter count is restated in six documents, and two had it wrong.

    `paper/technical_report.tex` has twelve numbered `\section` commands plus an unnumbered
    artifact index, and the index is the kind of thing a person counts as a chapter: two release
    notes claimed thirteen. A count of a document's own structure is the same class of claim as a
    count of the limitations register, so it is derived rather than typed.
    """
    source = (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    total = len(re.findall(r"^\\section\{", source, flags=re.M))
    claims = {
        "README.md": r"(\d+|\w+)\s+chapters",
        "docs/release_notes_v1.0.0.md": r"(\d+|\w+) chapters",
        "docs/release_notes_v1.1.0.md": r"(\d+|\w+) chapters",
        "docs/release_notes_v1.2.0.md": r"(\d+|\w+) chapters",
        "docs/release_notes_v1.3.0.md": r"(\d+|\w+) chapters",
        "docs/release_notes_v1.4.0.md": r"(\d+|\w+) chapters",
    }
    for name, pattern in claims.items():
        text = _folded_document(name)
        found = re.findall(pattern, text)
        assert found, f"{name} no longer states a chapter count"
        values = [int(word) if word.isdigit() else SPELLED_NUMBERS[word.lower()] for word in found]
        assert all(value == total for value in values), (
            f"{name} says {values}; technical_report.tex has {total} numbered sections"
        )


def test_every_path_the_architecture_document_declares_exists() -> None:
    """`docs/architecture.md` describes the tree, so every path it prints has to be in it.

    The document claimed a `python/quantrisk/analytics/` package for several phases. Nothing like
    that ever existed: the facades are one module per domain, and the layer table named the same
    phantom directory. A prose file that lists paths makes claims of the kind an artifact does,
    and this is the check that was missing when the layout drifted from the target.

    That check read one direction only -- declared, therefore present -- which is the shape that
    cannot see an omission. §5's block is headed "as it actually is" and had not been re-derived
    since two shipped subpackages (`benchmarks`, `verification`) and four top-level modules (`api`,
    `checkout`, `cli`, `_reexport`) joined the tree, so the document understated the package it
    documents and nothing objected. The second half below closes that: every tracked subpackage and
    every tracked top-level module of `python/quantrisk` has to be named by the block. `__init__.py`
    is the one exemption, because the directory above it is the declaration its names live under.
    """
    text = (REPO_ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    declared = _declared_layout(text)
    assert len(declared) >= 25, (
        f"the parser found only {len(declared)} paths; the block changed shape"
    )
    missing = [path for path in declared if not (REPO_ROOT / path).exists()]
    assert not missing, f"architecture.md §5 declares paths that are not in the tree: {missing}"
    assert "python/quantrisk/analytics" not in " ".join(declared), (
        "the phantom package is back in the layout the document presents as fact"
    )

    package = "python/quantrisk"
    # The block writes modules with their extension (`.../risk.py`) and directories with a trailing
    # slash, which the parser strips; both spellings are normalised to a bare name before comparing.
    listed = {item[: -len(".py")] if item.endswith(".py") else item for item in declared}
    tracked = subprocess.run(
        ["git", "ls-files", "--", f"{package}/*"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert tracked.returncode == 0, tracked.stderr[-300:]
    shipped = set()
    for line in tracked.stdout.splitlines():
        parts = line.split("/")
        if len(parts) < 3 or parts[2] in ("__pycache__", "__init__.py"):
            continue
        if len(parts) == 3 and parts[2].endswith(".py"):
            shipped.add(f"{package}/{parts[2][: -len('.py')]}")
        elif len(parts) > 3:
            shipped.add(f"{package}/{parts[2]}")
    undeclared = sorted(name for name in shipped if name not in listed)
    assert not undeclared, (
        f"the tree holds {undeclared}, which §5 presents as the layout without naming it: the half "
        "above passes on any omission, because a path the document never claims is never looked for"
    )


def test_shipped_modules_reach_each_other_by_import_name_not_by_lookup() -> None:
    r"""V2 P4.3: a dependency you cannot see is a dependency you cannot type, lint or move.

    Three studies used `importlib.import_module` to reach a sibling, and `fifth_order_crossing_map`
    then bound `quantrisk = P18.quantrisk` -- rebinding the package's own name to another module's
    global. Both forms were residue of the layout P3.3 dissolved, when a study lived at
    `experiments/<task>/run.py` and had to be loaded rather than imported. The shadow was not
    cosmetic: it was load-bearing (`quantrisk.pricing...` resolved only through it), and it made the
    type checker blind -- with the alias, `P18.TOLERANCE` is `Any`, so the comparison
    `distances[order] <= TOLERANCE` passed mypy; importing the module instead typed the constant as
    the `float | None` it is and surfaced a real narrowing error on the comparison at that line. The
    three files now use `import quantrisk.experiments.<sibling> as <handle>`, the form
    `fourth_order_crossing_map` already used.

    Walked from disk, not from `git ls-files`: the plant that proves this guard writes a file
    nothing tracks, which is the same reason §5's census compares a walk against the index.
    """
    dynamic = []
    shadowed = []
    for path in sorted((REPO_ROOT / "python" / "quantrisk").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative = path.relative_to(REPO_ROOT)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "import_module"
            ):
                dynamic.append(f"{relative}:{node.lineno}")
        for node in tree.body:
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "quantrisk":
                    shadowed.append(f"{relative}:{node.lineno}")
    assert not dynamic, f"modules loaded by name, invisible to imports and typing: {dynamic}"
    assert not shadowed, (
        f"the package name rebound to another module's global, invisible to the checker: {shadowed}"
    )


def test_the_layout_parser_does_not_pass_on_nothing() -> None:
    """Negative control: a bogus path inside the block has to be reported, not skipped.

    Without this the guard could go quiet on a parsing change -- which is how a stale path
    survived in the document in the first place.
    """
    text = (REPO_ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    needle = "pyproject.toml \u00b7 README.md"
    assert text.count(needle) == 1, (
        "the \u00a75 block changed shape and this probe needs a new anchor"
    )
    tampered = text.replace(
        needle, "pyproject.toml \u00b7 python/quantrisk/analytics/ \u00b7 README.md", 1
    )
    declared = _declared_layout(tampered)
    assert "python/quantrisk/analytics" in declared, "the parser did not expand the injected path"
    assert not (REPO_ROOT / "python/quantrisk/analytics").exists()


def test_every_analysis_note_is_guarded_against_the_numbers_it_quotes() -> None:
    """`docs/analysis/` is where this repository states results, so it needs an owner per figure.

    Phase 12 shipped its note without one and Phase 13 shipped its note *with* one; the difference
    showed. When the guard for the second note was written, the first note's crossing figures turned
    out to be stale by four decimals, and a headline fitted slope in the same paragraph was not
    computed by anything in the tree at all (audit finding 32, limitation #77). A new note therefore
    has to appear in the source of a test that reads it, which is what this ratchet enforces: the
    named file is the contract, and adding prose without a reader fails here rather than in review.
    """
    notes = sorted(path.name for path in (REPO_ROOT / "docs" / "analysis").glob("*.md"))
    assert len(notes) >= 2, f"expected the two worked analyses, found {notes}"
    sources = {
        path.name: path.read_text(encoding="utf-8")
        for path in (REPO_ROOT / "tests" / "python").glob("test_*.py")
    }
    unguarded = [name for name in notes if not any(name in source for source in sources.values())]
    assert not unguarded, f"analysis notes with no test that reads them: {unguarded}"


def test_documents_that_count_the_limitations_agree_with_the_file() -> None:
    """`docs/limitations.md` is cited by count in seven other documents.

    A count repeated by hand in five places is a fact with five chances to go stale, and it
    does: adding Phase 10's entries left every one of them reading "55". This test makes the
    file the single source, so the next entry added without updating the prose fails here
    rather than shipping a wrong number in the README.

    `CITATION.cff` joined for the release, and it is the case this docstring was written
    about: its abstract carried `55` through four releases while the register passed a
    hundred, because the file is a *published asset* -- uploaded to the release page -- and
    nothing read it. A number nobody can disagree with is not a claim, it is a guess that
    reads well.

    `docs/release_notes_v1.0.0.md` and `docs/integrity_audit.md` are deliberately *not* in
    this set. They are records of a revision, and their counts were true of `v1.0.0`; forcing
    them to track a moving file would rewrite the historical claim to keep a test green, which
    is the opposite of what an evidence document is for. They state the revision they describe.
    """
    total = _numbered_limitation_entries()
    claims = {
        "README.md": r"carries (\d+) numbered entries",
        "docs/validation_matrix.md": r"The (\d+) numbered limitations",
        # The citation file's abstract, which ships as a release asset.
        "CITATION.cff": r"and (\d+) numbered limitations record",
        "docs/interview_defense.md": [
            r"has all (\d+)\s*\n?numbered entries",
            # The sheet's own claim-provenance table repeats the register's size as a parenthetical,
            # and it was three phases behind the sentence above it: the prose read 94 while the cell
            # read 84. Found by the inventory, not by reading (limitation #89's prediction).
            r"docs/limitations\.md` \((\d+) entries\)",
        ],
        "paper/technical_report.tex": [
            r"(?:contains|holds) (\d+) numbered entries",
            # The abstract states the same register's size in its own words, four pages from the
            # section that cites it. Finding 55's mechanism, one phrasing at a time: the guard
            # compared the section sentence while the abstract kept shipping `v1.0.0`'s number.
            r"(\d+)\s+recorded\s+limitations",
        ],
        # A release note is a living document about the current file, not a record of a past
        # revision: it quoted the count while the count moved. #76 was found by exactly that lag.
        "docs/release_notes_v1.3.0.md": r"all \*\*(\d+) entries\*\*",
        # ... and the same holds for the note that records #77's third case.
        "docs/release_notes_v1.4.0.md": r"carries (\d+) numbered entries",
    }
    for name, expected in claims.items():
        text = _folded_document(name)
        patterns = expected if isinstance(expected, list) else [expected]
        found = [value for pattern in patterns for value in re.findall(pattern, text)]
        assert found, f"{name} no longer states the limitation count in the expected form"
        for pattern in patterns:
            assert re.search(pattern, text), f"{name} no longer matches {pattern!r}"
        assert all(int(value) == total for value in found), (
            f"{name} says {found}, docs/limitations.md has {total}"
        )


# The numeral table, generated from its parts to every value below one hundred (#97). A flat dict
# had to stop somewhere, and it stopped at twenty-six -- exactly the matrix's row count -- so the
# first prose count above the ceiling was invisible to the inventory and a `KeyError` to any guard
# that read it. Phase 43 hit that wall writing `forty-three report files` and fell back to digits;
# the generation below retires the fallback. The compounds are hyphenated per the corpus's own
# style (`twenty-two committed files`), which is what the spelled rule matches, and the first tens
# are absent because nothing says `ten-three`.
_SPELLED_ONES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_SPELLED_TEENS = (
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_SPELLED_TENS = (
    "",
    "",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
)

SPELLED_NUMBERS = {
    **{word: value for value, word in enumerate(_SPELLED_ONES)},
    **{word: 10 + value for value, word in enumerate(_SPELLED_TEENS)},
    **{
        (_SPELLED_TENS[tens] if ones == 0 else f"{_SPELLED_TENS[tens]}-{_SPELLED_ONES[ones]}"): 10
        * tens
        + ones
        for tens in range(2, 10)
        for ones in range(0, 10)
    },
}


def _as_int(token: str) -> int:
    """`12` and `twelve` are the same claim about the same registry."""
    if token.isdigit():
        return int(token)
    return SPELLED_NUMBERS[token.lower()]


ORACLE_MODULES = ("QuantLib", "pypfopt", "cvxpy", "sklearn")


def _oracles_present() -> bool:
    """Whether this environment installed the `oracles` extra.

    The test count is a property of the environment (limitation #63), so a guard about that
    number has to know which environment it is running in. Importing the optional packages is
    the only honest way to ask.
    """
    import importlib.util

    return all(importlib.util.find_spec(module) is not None for module in ORACLE_MODULES)


def _collect_in_this_environment() -> int:
    """What pytest collects here, measured by a child that shares this process's oracle lever.

    The guard compares a document's figure for *this* environment with a collection run, and the
    collection happens in a subprocess because the parent must not execute the suite. A bare
    subprocess sees site-packages rather than the parent's import state, so under
    `tools/measure_offline_collection.py`'s simulation the parent correctly concluded the oracles
    were missing while the child collected the with-oracles figure -- measured on 2026-10-07 as
    `1 failed, 415 passed, 4 skipped` in a blocked child, where the CI lane prints no failure. The
    block is therefore handed down: absent modules are absent in the child too, which is what the
    runner's lane actually looks like.
    """
    import importlib.util

    blocked = [
        module
        for module in ORACLE_MODULES
        if importlib.util.find_spec(module) is None  # absent, or blocked by a probe
    ]
    argv = (
        ["-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
        if not blocked
        else [
            "-c",
            "import sys\n"
            + "".join(f"sys.modules[{name!r}] = None\n" for name in blocked)
            + "import pytest\n"
            + "raise SystemExit(pytest.main(['--collect-only', '-q',"
            + " '-p', 'no:cacheprovider']))",
        ]
    )
    completed = subprocess.run(
        [sys.executable, *argv],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    collected = re.search(r"^(\d+) tests? collected", completed.stdout, flags=re.M)
    assert collected, (
        f"could not read a test count out of pytest: {(completed.stdout + completed.stderr)[-500:]}"
    )
    return int(collected.group(1))


def _load_suite_module() -> Any:
    """The suite's own module, so a guard can read its objects rather than grep its text.

    Imported, not loaded by path: `tools` is a package and the test run has the repository root on
    `sys.path`, so the guard reads the very objects the runner uses -- the `sys.modules` dance a
    path load needed for the module's `@dataclass` classes is gone with the path.
    """
    return importlib.import_module("tools.run_benchmark_suite")


def _load_suite_members() -> list[Any]:
    """The runner's member tuple, read from the live objects.

    Read rather than grepped because the thing being asserted is the count of Python objects the
    runner holds.
    """
    return list(_load_suite_module().MEMBERS)


def test_every_experiment_and_benchmark_script_on_disk_is_a_suite_member() -> None:
    """A script nobody registers is invisible, so absence itself has to be an assertion.

    `docs/integrity_audit.md` keeps this on its open list for one reason: a runnable unit that
    arrives with no member entry produces no output anywhere, and nothing disagrees with anything
    -- the fourteen published numbers stay as true as they were before the fifteenth experiment
    existed. The other direction is policed by
    `test_suite_run_json_records_a_member_for_each_registered_script`, which fails on a member whose
    file is gone; the unprovable half was this one, disk to registry.

    Every layout the repository uses or is moving to is walked, because Phase 3.3 relocates one
    study at a time and a guard that knew only the old location would go red on the first move and
    invite deletion. The floor is part of the check, not decoration, and each pattern reports its
    own count: a glob that silently narrowed would otherwise compare two shortlists and pass
    (finding V2-09).
    """
    found = {
        pattern: sorted(
            str(path.relative_to(REPO_ROOT)) for path in REPO_ROOT.glob(pattern) if path.is_file()
        )
        for pattern in RUNNABLE_UNIT_PATTERNS
    }
    on_disk = {path for paths in found.values() for path in paths}
    registered = {member.script for member in _load_suite_members()}
    print("discovered per pattern: " + ", ".join(f"{k}={len(v)}" for k, v in found.items()))
    assert len(on_disk) >= 15, f"discovery found only {len(on_disk)}: {sorted(found)}"
    assert on_disk == registered, (
        f"on disk but not registered: {sorted(on_disk - registered)}; "
        f"registered but not on disk: {sorted(registered - on_disk)}"
    )


def test_the_suite_records_a_pasteable_command_with_no_machine_path(tmp_path: Path) -> None:
    """The roll-up is evidence now, so it names its own invocation like the others do.

    `--out` is the argument that would break this: argv is the caller's, and a caller who
    passed an absolute output directory would have their own path written into a committed
    artifact and hashed by the manifest as if it were part of the evidence. The recorded
    command is rebuilt from the parsed flags instead, with the output directory made
    repo-relative. Both directions are asserted, because the safe case (an in-repo `--out`,
    which is the only one that can ever be committed) and the harmless-but-still-absolute case
    (an out-of-repo `--out`, which `repo_relative` necessarily leaves alone) are different
    branches, and a test that only exercised the second would pass while the first leaked.
    """
    in_repo = REPO_ROOT / "build" / "suite-command-test"
    first = subprocess.run(
        [sys.executable, str(SUITE), "--no-run", "--require-all", "--out", str(in_repo)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert first.returncode == 0, first.stderr[-4000:]
    command = json.loads((in_repo / "suite_run.json").read_text(encoding="utf-8"))["command"]

    assert command.startswith("uv run python -m tools.run_benchmark_suite")
    assert "--no-run" in command and "--require-all" in command
    assert f"--out {repo_relative(in_repo)}" in command, (
        f"--out was not made repo-relative: {command}"
    )
    assert str(Path.home()) not in command
    assert (in_repo / "suite_summary.md").read_text(encoding="utf-8").count(f"`{command}`") == 1
    shutil.rmtree(in_repo)

    outside = _aggregate(tmp_path)
    assert outside.returncode == 0, outside.stderr[-4000:]
    outside_command = json.loads((tmp_path / "suite_run.json").read_text(encoding="utf-8"))[
        "command"
    ]
    # An output directory outside the repository cannot be expressed relative to it, so the
    # path stays absolute. That is not a leak: nothing under /private/var is ever committed.
    assert str(Path.home()) not in outside_command


def test_the_manifest_hashes_every_experiment_results_directory() -> None:
    """A new experiment escapes the evidence freeze silently, because the list is kept by hand.

    `tools/build_evidence_manifest.py` walks the directories it names, and Phase 18 added
    `experiments/second_book_crossing_map/` without naming it there. The verifier then read back
    `83 OK / 0 MISSING / 0 on disk but not in the manifest` -- three true statements about the list
    it walks, and blind to the directory that is not in it. Every README, matrix and paper number
    traces to files like these, so the tree owns the list and the frozen manifest has to cover it.
    """
    manifest = json.loads((REPO_ROOT / "evidence" / "manifest.json").read_text(encoding="utf-8"))
    covered = {str(Path(entry["path"]).parent) for entry in manifest["artifacts"]}
    on_disk = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "experiments").glob("*/results")
        if path.is_dir()
    )
    assert on_disk, "no experiment results directories found; the tree's shape changed"
    missing = [directory for directory in on_disk if directory not in covered]
    assert not missing, f"evidence/manifest.json hashes none of: {missing}"


def test_the_frozen_suite_roll_up_records_the_command_that_made_it() -> None:
    """The committed aggregate must describe itself the way the README quotes it.

    `docs/reproducibility.md` says the frozen suite ran with `--require-all`, and that flag is
    the difference between "12/12 executed" and "12 rows, some of them skipped". If the
    artifact on disk was made without it, the document is describing a run that did not happen.
    """
    suite = json.loads(
        (REPO_ROOT / "benchmarks" / "suite" / "results" / "suite_run.json").read_text(
            encoding="utf-8"
        )
    )
    command = suite["command"]
    assert "--require-all" in command, f"the frozen suite was run without it: {command!r}"
    assert "--out" not in command, (
        "the frozen aggregate was written somewhere other than RESULTS_DIR"
    )
    assert "--no-run" not in command, "the frozen aggregate was read off disk, not executed"
    assert suite["totals"]["members"] == len(_load_suite_members())
    assert suite["totals"]["skipped"] == 0


def test_documents_that_count_the_suite_members_agree_with_the_registry() -> None:
    """The suite's member count is quoted in six documents, and the registry owns it.

    `tools/run_benchmark_suite.py` registers members by hand (limitation #58), so the only
    thing that turns "we run everything" into a checkable claim is a reader counting the
    registry. Six documents count it for that reader, and a count repeated by hand is a fact
    with six chances to go stale — which is how `docs/reproducibility.md` came to say that
    four members skip without the `oracles` extra when the registry already had five with a
    `requires` clause. Assert against the registry itself, including the per-kind breakdown
    the README prints and the skippable count the reproducibility note prints.
    """
    members = _load_suite_members()
    total = len(members)
    by_kind = {
        "correctness benchmarks": sum(1 for m in members if m.kind == "correctness_benchmark"),
        "statistical experiments": sum(1 for m in members if m.kind == "statistical_experiment"),
        "performance benchmark": sum(1 for m in members if m.kind == "performance_benchmark"),
    }
    skippable = sum(1 for m in members if m.requires)

    claims = {
        "README.md": r"runs\s+all\s+(\w+)\s+members",
        "docs/limitations.md": r"so\s+all\s+(\w+)\s+members\s+execute\s+against\s+live\s+oracles",
        "docs/reproducibility.md": r"all\s+(\d+)\s+members",
        "docs/validation_matrix.md": r"all\s+(\d+)\s+members",
        ".github/workflows/ci.yml": r"re-executes\s+all\s+(\w+)\s+members",
    }
    for name, pattern in claims.items():
        text = _folded_document(name)
        found = re.search(pattern, text)
        assert found, f"{name} no longer states the suite member count in the expected form"
        assert _as_int(found.group(1)) == total, (
            f"{name} says {found.group(1)!r}, the registry has {total} members"
        )

    # The sheet restates the sweep's own count as N/N executed; both halves must be the registry,
    # which is what makes the slash reading a claim about the same registry rather than arithmetic.
    sheet = _folded_document("docs/interview_defense.md")
    paired = re.search(r"(\d+)/(\d+) benchmark-suite members executed", sheet)
    assert paired, "the sheet no longer restates the sweep as N/N benchmark-suite members executed"
    assert (int(paired.group(1)), int(paired.group(2))) == (total, total), (
        f"the sheet says {paired.group(1)}/{paired.group(2)} members executed; the registry has "
        f"{total}"
    )

    readme = _folded_document("README.md")
    breakdown = re.search(
        r"(\w+)\s+correctness\s+benchmarks,\s+(\w+)\s+statistical\s+experiments,\s+"
        r"(\w+)\s+performance\s+benchmark",
        readme,
    )
    assert breakdown, "README no longer breaks the suite down by kind"
    assert _as_int(breakdown.group(1)) == by_kind["correctness benchmarks"]
    assert _as_int(breakdown.group(2)) == by_kind["statistical experiments"]
    assert _as_int(breakdown.group(3)) == by_kind["performance benchmark"]
    assert sum(by_kind.values()) == total, "a member kind is not one of the three the suite claims"

    reproducibility = _folded_document("docs/reproducibility.md")
    skips = re.search(r"(\w+)\s+of\s+the\s+(\w+)\s+members\s+report\s+`skipped`", reproducibility)
    assert skips, "docs/reproducibility.md no longer states how many members need oracles"
    assert _as_int(skips.group(1)) == skippable, (
        f"the note says {skips.group(1)} members skip without the extra; "
        f"{skippable} have a `requires` clause"
    )
    assert _as_int(skips.group(2)) == total

    # The front page's reason for passing `--require-all` names the same population in its own
    # words, and had named four since the commit that first shipped the sentence declared five.
    skipping = re.search(r"quietly skipping (\w+) members", readme)
    assert skipping, "README.md no longer states how many members would skip without --require-all"
    assert _as_int(skipping.group(1)) == skippable, (
        f"README says {skipping.group(1)!r} members skip quietly, {skippable} registry members "
        "declare an oracle in `requires`"
    )

    defense = (REPO_ROOT / "docs" / "interview_defense.md").read_text(encoding="utf-8")
    executed = re.search(r"(\d+)/(\d+)\s+benchmark-suite\s+members\s+executed", defense)
    assert executed and int(executed.group(2)) == total, (
        "interview_defense.md counts a different suite than the registry has"
    )

    # The report's headline paragraph states the same number in its own words, and had drifted to
    # fourteen while the registry was already at sixteen: a count the prose owns but no reader
    # compares is a count that goes stale twice.
    report = (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    tex_members = re.search(r"(\d+)\s+benchmark-suite\s+members\s+execute", report)
    assert tex_members, "the report no longer states the suite member count"
    assert int(tex_members.group(1)) == total, (
        f"technical_report.tex says {tex_members.group(1)} members, the registry has {total}"
    )


def test_the_readme_experiment_count_agrees_with_the_experiments_on_disk() -> None:
    """The front page's list of what was measured is a count of directories, not of sentences.

    It had fallen three rows behind: the prose said eight experiments while the table under it
    listed nine, and twelve scripts existed. Two documents restating one fact and neither owning it
    is the failure this file exists to close, so both the sentence and the rows are derived from the
    study directories on disk -- in whichever layout each study currently sits, because Phase 3.3
    relocates them one at a time and a guard that knew only the old location would read the first
    move as a lost experiment.
    """
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"^## Experiments$(.*?)^## ", readme, flags=re.M | re.S)
    assert section, "README.md no longer carries the experiments section in the counted form"
    listed = re.findall(r"^\| `([a-z0-9_]+)` \|", section.group(1), flags=re.M)
    assert listed, "no rows were read out of the experiments table"
    assert len(set(listed)) == len(listed), f"a row is listed twice: {listed}"
    root_level = (REPO_ROOT / "experiments").glob("*/run.py")
    in_package = (REPO_ROOT / "python/quantrisk/experiments").glob("*/__main__.py")
    named = {path.parent.name for path in root_level} | {path.parent.name for path in in_package}
    on_disk = sorted(named)
    assert sorted(listed) == on_disk, (
        f"README lists {len(listed)} experiments and the tree has {len(on_disk)}; "
        f"only one side names {sorted(set(listed) ^ set(on_disk))}"
    )
    claim = re.search(r"(\w+) experiments, each answering", section.group(1))
    assert claim, "README.md no longer states the experiment count"
    assert _as_int(claim.group(1)) == len(on_disk), (
        f"README.md says {claim.group(1)!r} experiments, the tree has {len(on_disk)} scripts"
    )


def test_no_committed_artifact_leaks_a_machine_specific_path() -> None:
    """Frozen evidence must name its inputs as repository paths, not as this machine's.

    The generating command recorded in each artifact comes from `sys.argv[0]`, so it is
    whatever the caller happened to pass. Running the suite with absolute script paths put
    `/Users/<name>/QuantRisk++/benchmarks/...` into `pricing_vs_quantlib.json` — a username in
    a public artifact, and one the manifest then hashed as if it were evidence.
    """
    home = str(Path.home())
    offenders: list[str] = []
    patterns = (
        "benchmarks/**/*.json",
        "benchmarks/**/*.csv",
        "experiments/**/*.json",
        "experiments/**/*.csv",
        "evidence/**/*.json",
    )
    for pattern in patterns:
        for path in REPO_ROOT.glob(pattern):
            text = path.read_text(encoding="utf-8", errors="ignore")
            if str(REPO_ROOT) in text or home in text or "/Users/" in text or "/home/" in text:
                offenders.append(repo_relative(path))
    assert not offenders, f"machine-specific paths in: {sorted(offenders)}"


def test_content_digest_ignores_run_metadata_but_not_results(tmp_path: Path) -> None:
    """The whole point of the content hash is that the two kinds of change are not confused.

    A re-run must not look like tampering, and tampering must not look like a re-run. Both
    directions are asserted here, because a filter that strips too much would pass the first
    test and silently fail the second.
    """
    original = {
        "generated_at_utc": "2026-09-27T00:00:00+00:00",
        "git_commit": "abcdef123456",
        "environment": {"cpp_compiler": "AppleClang 21.0.0"},
        "worst_relative_error": 3.46e-11,
        "rows": [{"scenario": "atm_call", "error": 1e-13}, {"scenario": "otm", "error": 2e-13}],
    }
    rerun = {
        **original,
        "generated_at_utc": "2026-09-27T09:30:00+00:00",
        "git_commit": "999999ffff00",
        "environment": {"cpp_compiler": "GNU 14.2.0"},
    }
    tampered = {**original, "worst_relative_error": 1.0}

    def digest(payload: dict[str, object], name: str) -> str | None:
        path = tmp_path / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return content_digest(path)

    base = digest(original, "a.json")
    assert base == digest(rerun, "b.json"), "a re-run must not read as a content change"
    assert base != digest(tampered, "c.json"), "a changed result must not read as a re-run"


def test_content_digest_treats_wall_clock_csv_columns_as_volatile(tmp_path: Path) -> None:
    header = "scenario,error,mean_runtime_seconds\n"
    kept = tmp_path / "kept.csv"
    moved = tmp_path / "moved.csv"
    tampered = tmp_path / "tampered.csv"
    kept.write_text(header + "atm_call,1e-13,0.004322\n", encoding="utf-8")
    moved.write_text(header + "atm_call,1e-13,0.036184\n", encoding="utf-8")
    tampered.write_text(header + "atm_call,9.99,0.004322\n", encoding="utf-8")
    assert content_digest(kept) == content_digest(moved)
    assert content_digest(kept) != content_digest(tampered)


def test_manifest_records_both_a_byte_hash_and_a_content_hash(tmp_path: Path) -> None:
    """`--strict` is only meaningful if the manifest carries the content digest to compare to.

    V2-08's half of the same claim: the entries with no content digest are the ones a re-run moves
    on bytes alone, so the ceilings file has to declare them, and a declaration nobody compares with
    the manifest is a second number to believe. Both sides are read here and both are printed on
    failure, because the register's 18 and the digest report's 18 were different sets that happened
    to share a count, and a count is the one shape of agreement that proves nothing.
    """
    payload = json.loads((REPO_ROOT / "evidence" / "manifest.json").read_text(encoding="utf-8"))
    assert payload["artifacts"], "the manifest lists nothing"
    byte_only = Counter(
        Path(entry["path"]).suffix
        for entry in payload["artifacts"]
        if entry.get("content_sha256") is None
    )
    for entry in payload["artifacts"]:
        assert "sha256" in entry
        path = REPO_ROOT / entry["path"]
        if path.suffix in {".json", ".csv"}:
            assert entry["content_sha256"], f"{entry['path']} has no content digest"
        else:
            assert entry["content_sha256"] is None, "binary evidence has no canonical form"

    declared = json.loads(CEILINGS.read_text(encoding="utf-8"))["byte_only_evidence"]
    declared_by_extension = dict(declared["declared_by_extension"])
    assert byte_only, "no entry lacks a content digest, so this guard would certify an empty set"
    assert dict(byte_only) == declared_by_extension, (
        f"the manifest holds no content digest for {dict(byte_only)} by extension, while "
        f"tools/refactor_ceilings.json declares {declared_by_extension} -- the lane's L1 exemption "
        "list and the evidence it exempts have stopped agreeing"
    )


MATRIX_DOCUMENTS = {
    "README.md": r"is the full table . (\w+(?:-\w+)?) rows over",
    "docs/validation_matrix.md": r"It has (\w+(?:-\w+)?) rows rather than twelve",
}


def test_documents_that_count_the_validation_matrix_rows_agree_with_the_table() -> None:
    """The matrix is the project's answer to "what is validated", and two documents count it.

    Rows are counted from the table itself rather than from any summary, because a row is a
    component-and-oracle pairing rather than a component: twelve components produce more rows than
    twelve, and the difference is precisely the content (a component validated two ways gets two
    rows so that one row can admit it has no oracle). Prose that repeats the row count is repeating
    a fact about the file, so the file owns it.
    """
    table = (REPO_ROOT / "docs" / "validation_matrix.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| \d+[a-z]? \|", table, flags=re.M)
    for name, pattern in MATRIX_DOCUMENTS.items():
        found = re.search(pattern, (REPO_ROOT / name).read_text(encoding="utf-8"))
        assert found, f"{name} no longer states the validation-matrix row count"
        assert _as_int(found.group(1)) == len(rows), (
            f"{name} says {found.group(1)!r} rows, docs/validation_matrix.md has {len(rows)}"
        )


def test_the_validation_matrix_numbers_its_rows_once_and_in_order() -> None:
    """Row *labels* are cited by other documents, so a duplicated number is a broken pointer.

    The sibling test above counts rows, and counting cannot see a duplicate: two rows numbered 13
    still make eighteen rows, and the phase that shipped that pair also shipped a prose reference
    to "row 14" that pointed at the wrong table entry. Uniqueness and an unbroken sequence are
    therefore separate facts, and the sequence has to be checked on the numeric prefix because
    lettered sub-rows (`4b`, `9b`) are deliberate: they exist so a component can carry one row with
    an oracle and one that admits it has none.
    """
    table = (REPO_ROOT / "docs" / "validation_matrix.md").read_text(encoding="utf-8")
    labels = [match.group(1) for match in re.finditer(r"^\| (\d+[a-z]?) \|", table, flags=re.M)]
    assert labels, "no rows found; the table's shape changed"
    duplicates = sorted({label for label in labels if labels.count(label) > 1})
    assert not duplicates, f"validation_matrix.md numbers more than one row {duplicates}"
    bases = sorted({int(label.rstrip("abcdefghijklmnopqrstuvwxyz")) for label in labels})
    assert bases == list(range(1, len(bases) + 1)), f"row numbers skip: {bases}"
    for reference in re.finditer(r"row (\d+)\b", table):
        target = reference.group(1)
        assert any(label.rstrip("abcdefghijklmnopqrstuvwxyz") == target for label in labels), (
            f"the matrix cites row {target}, which it does not contain"
        )


def test_the_validation_matrix_heading_counts_its_own_caveat_paragraphs() -> None:
    """ "N rows that need the prose to be honest" is a count of the paragraphs under it.

    A heading like that is the same kind of fact as a row total, and it rotted once already: the
    section carried three paragraphs under a heading that said four. Deriving it from the body is
    the only way the number stays true without someone remembering to recount.
    """
    table = (REPO_ROOT / "docs" / "validation_matrix.md").read_text(encoding="utf-8")
    match = re.search(
        r"^## (\w+) rows that need the prose to be honest$(.*?)^## ", table, flags=re.M | re.S
    )
    assert match, "the caveat section's heading no longer matches the counted form"
    paragraphs = len(re.findall(r"^\*\*[^*\n]+\*\*", match.group(2), flags=re.M))
    assert _as_int(match.group(1)) == paragraphs, (
        f"the heading says {match.group(1)} rows and the section has {paragraphs} paragraphs"
    )


def test_documents_that_count_their_own_enumerations_agree_with_their_lists() -> None:
    """The counts the living documents state about their own lists are counted from those lists.

    The spelled inventory exists because a digit-only reader cannot see these, and widening it found
    one stale on arrival: Phase 11 wrote "Three rows in the full matrix are the ones to interrogate"
    over three rows, Phase 12 added a fourth -- the stress-map bound -- under the same sentence, and
    25 phases of green gates passed it. The same paragraph cited "Row 14" for a bound the matrix
    numbers 15, so the front page pointed a reader at another row while quoting the right status.
    Neither number is retyped now: each is counted from the items under it, every row label the list
    cites has to exist in the matrix it cites, and the two restatements elsewhere are compared with
    the same derivation rather than with each other.

    The rehearsal sheet adds the inline shape: its counts enumerate inside one paragraph rather than
    down a bulleted list, so the producer is the paragraph's own `(1)` / `(2)` markers and the two
    `Xxx route:` labels, read over the span the claim sits in. Scoping matters -- `(1)` and `(2)`
    recur in other answers on the same page, and a document-wide count would have credited the
    sheet's claim from a neighbouring paragraph.
    """
    matrix = (REPO_ROOT / "docs" / "validation_matrix.md").read_text(encoding="utf-8")
    labels = {match.group(1) for match in re.finditer(r"^\| (\d+[a-z]?) \|", matrix, flags=re.M)}
    assert labels, "the matrix no longer numbers its rows, so no citation can be checked"
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    def bulleted(text: str, lead: str, marker: re.Pattern[str]) -> tuple[str, list[str]]:
        """The spelled count `lead` states and the list of items that immediately follows it.

        A bullet's continuation is indented, so only a non-indented line ends the list; stopping at
        the first line that is not an item would read a four-bullet list as one.
        """
        found = re.search(lead, text)
        assert found, f"{lead!r} no longer introduces a countable list"
        listed: list[str] = []
        for line in text[found.end() :].split("\n"):
            if marker.match(line):
                listed.append(line)
            elif listed and line.strip() and not line.startswith((" ", "\t")):
                break
        assert listed, f"nothing follows {lead!r}, so the count it states has no producer"
        return found.group(1), listed

    row_item = re.compile(r"^- \*\*Row (\d+[a-z]?)\b")
    stated, rows = bulleted(
        readme,
        r"(\w+) rows in the full matrix are the ones",
        row_item,
    )
    assert _as_int(stated) == len(rows), (
        f"README says {stated!r} rows are the ones to interrogate and lists {len(rows)}"
    )
    cited = [row_item.match(line).group(1) for line in rows]
    assert len(set(cited)) == len(cited), f"a row is enumerated twice in README: {cited}"
    outside = sorted(set(cited) - labels)
    assert not outside, (
        f"README interrogates matrix rows {outside}, which the table does not number"
    )

    stated, entries = bulleted(
        readme,
        r"and (\w+) entries matter more than the rest",
        re.compile(r"^- \*\*[^*\n]+\*\*"),
    )
    assert _as_int(stated) == len(entries), (
        f"README says {stated!r} limitations matter most and lists {len(entries)}"
    )

    artifacts = {
        entry["path"] for entry in json.loads(MANIFEST.read_text(encoding="utf-8"))["artifacts"]
    }
    reproducibility = (REPO_ROOT / "docs" / "reproducibility.md").read_text(encoding="utf-8")
    lead = re.search(r"(\w+) artifacts carry wall-clock columns", reproducibility)
    assert lead, "docs/reproducibility.md no longer enumerates the wall-clock artifacts"
    low, high = _paragraph_span(reproducibility, lead.start())
    named = [
        match.group(1)
        for match in re.finditer(r"`([\w./-]+\.(?:json|csv))`", reproducibility[low:high])
        if match.group(1) in artifacts
    ]
    assert named, "the timing paragraph names no artifact the evidence freeze carries"
    assert _as_int(lead.group(1)) == len(named), (
        f"the note says {lead.group(1)!r} artifacts carry wall-clock columns and names {len(named)}"
    )

    for restatement in (
        r"for (\w+) files its wall-clock columns",
        r"The (\w+) artifacts that do move",
    ):
        found = re.search(restatement, _folded_document("README.md"))
        assert found, f"README.md no longer restates the wall-clock count as {restatement!r}"
        assert _as_int(found.group(1)) == len(named), (
            f"README restates {found.group(1)!r} against the {len(named)} artifacts the timing "
            "paragraph names"
        )

    sheet = (REPO_ROOT / "docs" / "interview_defense.md").read_text(encoding="utf-8")

    def paragraph_containing(pattern: str) -> tuple[str, re.Match[str]]:
        """The folded paragraph that carries `pattern`, and the match itself.

        An answer's enumeration is one markdown paragraph; the next `(1)` on the page belongs to a
        different answer, so the producer has to be the paragraph the claim lives in.
        """
        found = re.search(pattern, sheet)
        assert found, f"the sheet no longer states a count as {pattern!r}"
        low, high = _paragraph_span(sheet, found.start())
        return " ".join(sheet[low:high].split()), found

    paragraph, stated = paragraph_containing(r"(\w+) equivalent routes to the same statement")
    routes = re.findall(r"[A-Za-z]+ route:", paragraph)
    assert routes, "the paragraph that counts the routes names none of them"
    assert _as_int(stated.group(1)) == len(routes), (
        f"the sheet says {stated.group(1)!r} routes to the statement and names {routes}"
    )

    paragraph, stated = paragraph_containing(r"The (\w+) cases I would be pushed on")
    markers = [int(item) for item in re.findall(r"\((\d+)\)", paragraph)]
    assert markers, "the paragraph that counts the cases numbers none of them"
    assert markers == list(range(1, _as_int(stated.group(1)) + 1)), (
        f"the sheet says {stated.group(1)!r} cases and numbers them {markers}"
    )


FOURTH_ORDER_MAP = (
    REPO_ROOT / "experiments/fourth_order_crossing_map/results/fourth_order_crossing_map.json"
)
SECOND_BOOK_MAP = (
    REPO_ROOT / "experiments/second_book_crossing_map/results/second_book_crossing_map.json"
)


def test_documents_that_count_the_crossing_maps_shape_agree_with_the_frozen_artifacts() -> None:
    """Five spelled counts in the rehearsal sheet are fields the crossing artifacts already publish.

    #95's remaining group is prose, and prose is where a number outlives its measurement: the sheet
    says `four rays`, `the twelve columns`, `five books` twice and `that book's two radii`, and
    every one of those is a figure a frozen artifact prints in its own `headline`. Phase 38 put the
    spelled reader beside the digits it could already read; this is the half that compares the words
    with a producer rather than with another document. The radii sentence is read twice on purpose
    -- the count of radius families, and the pair of values quoted beside it -- because a stale
    *value* in a sentence about how many values there are would otherwise pass as prose.
    """
    fourth = json.loads(FOURTH_ORDER_MAP.read_text(encoding="utf-8"))["headline"]
    second = json.loads(SECOND_BOOK_MAP.read_text(encoding="utf-8"))["headline"]
    sheet = _folded_document("docs/interview_defense.md")

    expected: dict[str, int] = {
        r"along (\w+) rays scaled down": fourth["rays_number_of"],
        r"across the (\w+) columns, the cubic finds": fourth["columns_swept"],
        r"the same quantity on (\w+) books": second["books_measured"],
        r"The (\w+) books were chosen to span": second["books_measured"],
        r"that book's (\w+) radii come back at": len(
            [key for key in second if key.startswith("radii_")]
        ),
    }
    for spelling, count in expected.items():
        found = re.search(spelling, sheet)
        assert found, f"the sheet no longer states the count as {spelling!r}"
        assert _as_int(found.group(1)) == count, (
            f"{spelling!r} reads {found.group(1)!r} where the frozen crossing artifacts publish "
            f"{count}"
        )

    quoted = re.search(r"radii come back at (\d+\.\d+) and (\d+\.\d+)", sheet)
    assert quoted, "the radii sentence no longer quotes the pair it means"
    published = [second["published_control_cubic"], second["published_control_quartic"]]
    assert [float(quoted.group(1)), float(quoted.group(2))] == published, (
        f"the sheet quotes {quoted.groups()} where the artifact's control publishes {published}"
    )


TWO_FACTOR_BOUND = REPO_ROOT / "experiments/two_factor_error_bound/results/two_factor_bound.json"
DERIVATION = REPO_ROOT / "python/quantrisk/verification/fifth_order_partials.py"
PARTIALS_TEST = REPO_ROOT / "tests/python/test_fifth_order_partials.py"


def _literal_list(source: str, name: str) -> list[ast.expr]:
    """The elements of a module-level `name = [...]` or `name: T = (...)` literal."""
    for node in ast.walk(ast.parse(source)):
        value = None
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            value, targets = node.value, list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            value, targets = node.value, [node.target]
        if value is None or not isinstance(value, (ast.List, ast.Tuple)):
            continue
        for target in targets:
            if isinstance(target, ast.Name) and target.id == name:
                return list(value.elts)
    raise AssertionError(f"`{name}` is no longer a module-level list or tuple literal")


def _pattern_is_owned_by(pattern: str, owner: str, holder: str) -> None:
    """The named guard must really search with this pattern, read as syntax.

    Crediting used to be `pattern in holder_source`, which is vacuous when the holder is the file
    that holds the table -- which is every entry: the pattern's presence was the table's own doing,
    so an invented pattern, one no guard searches with, was indistinguishable from a real one, and
    so was an entry naming a guard that does not exist. The check walks the holder's syntax and
    demands the pattern be a string constant of the named function's body, or of a module-level
    structure that body reads. Finding 82's mechanism, one level up: a substring test over a corpus
    that contains the tester counts the tester.
    """
    tree = ast.parse((REPO_ROOT / holder).read_text(encoding="utf-8"))
    function = next(
        (node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == owner),
        None,
    )
    assert function is not None, (
        f"{owner} is not a module-level function of {holder}: the entry names a guard that "
        "does not exist"
    )
    # The named function's body, plus the bodies of the same-file helpers it calls: a guard that
    # delegates its searching to a private reader (the fifth-order suite's `_quoted_identity_floor`)
    # still owns what the helper searches with, and the closure is what says so. Module-level
    # structures the body reads are covered below, by Load-name.
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    scope, queue = [function], [function]
    while queue:
        current = queue.pop()
        for call in ast.walk(current):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
                continue
            callee = functions.get(call.func.id)
            if callee is not None and callee not in scope:
                scope.append(callee)
                queue.append(callee)
    body = [
        node.value
        for reached in scope
        for node in ast.walk(reached)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    if any(pattern in constant for constant in body):
        return
    referenced = {
        node.id
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    for node in tree.body:
        targets, value = [], None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        if value is None:
            continue
        names = {target.id for target in targets if isinstance(target, ast.Name)}
        if not names & referenced:
            continue
        constants = [
            found.value
            for found in ast.walk(value)
            if isinstance(found, ast.Constant) and isinstance(found.value, str)
        ]
        if any(pattern in constant for constant in constants):
            return
    raise AssertionError(
        f"{owner} never searches with {pattern!r}: the credit polices nothing "
        "(the old substring check passed this because the table sits in the holder's file)"
    )


def _guard_syntax(function_name: str) -> ast.FunctionDef:
    """One function's syntax, read from this module's own source.

    The rollout pin needs a call's keywords, and keywords are structure: the same question asked by
    searching text would match the four call sites that *do* read spelled claims and report the
    fifth's absence as a presence.
    """
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == function_name:
            return node
    raise AssertionError(f"`{function_name}` is no longer a module-level function of this file")


def _elements_of(node: ast.expr) -> list[ast.expr]:
    """The members of a list or tuple literal node, so a nesting level can be counted."""
    assert isinstance(node, (ast.List, ast.Tuple)), f"not a sequence literal: {type(node).__name__}"
    return list(node.elts)


def _string_arguments(call: ast.AST) -> list[str]:
    return [
        argument.value
        for argument in getattr(call, "args", [])
        if isinstance(argument, ast.Constant) and isinstance(argument.value, str)
    ]


def _part_b_grid(source: str) -> int:
    """The number of markets the derivation's part B iterates, read from its own loop."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.For) or not isinstance(node.target, ast.Tuple):
            continue
        iterable = node.iter
        if isinstance(iterable, ast.Tuple) and all(
            isinstance(row, ast.Tuple) for row in iterable.elts
        ):
            return len(iterable.elts)
    raise AssertionError("no loop over a literal tuple of market tuples survives in the script")


def test_documents_that_count_the_studies_grids_agree_with_their_producers() -> None:
    """Four spelled counts in the validation matrix say how wide a study swept, and the study says.

    The matrix is prose-dense in a different way from the rehearsal sheet: its numerals describe the
    *shape of a run* -- how many rays a slope was fitted along, how many markets a nested
    differentiation was evaluated at, how many partials a difference route reads. Each of those is a
    structure the tree already carries: the two-factor artifact publishes its own ray block, the
    derivation script's part B iterates a literal grid, and the fifth-order test names its fields
    and its parents. The last two are counted with `ast` rather than by searching text, because a
    count of a Python literal read as a substring also counts the file that reads it (finding 82).

    This guard is what found the phase's stale claim: the matrix said "the five fields reached by
    difference routes" where the module defines six fields and five distinct fourth-order parents --
    the sentence's denominator was the parents', not the fields'. The prose now says both numbers,
    and both are compared with the structure they name.
    """
    two_factor = json.loads(TWO_FACTOR_BOUND.read_text(encoding="utf-8"))["asymptotics"]
    derivation = DERIVATION.read_text(encoding="utf-8")
    partials = PARTIALS_TEST.read_text(encoding="utf-8")
    fields = len(_literal_list(derivation, "FIELDS"))
    parents: set[str] = set()
    for group in _literal_list(partials, "PARENTS"):
        for route in _elements_of(group):
            reader = _elements_of(route)[0]
            parents.update(_string_arguments(reader) or [getattr(reader, "id", "")])
    parents.discard("")
    matrix = _folded_document("docs/validation_matrix.md")
    expected: dict[str, int] = {
        r"on (\w+) rays, 3\.0 on a pure-spot ray": len(two_factor),
        r"nested differentiation at [0-9.e-]+ on (\w+) markets": _part_b_grid(derivation),
        r"the (\w+) fields reached by": fields,
        r"across (\w+) fourth-order partials": len(parents),
    }
    for spelling, count in expected.items():
        assert count > 0, f"{spelling!r} compares against an empty producer"
        found = re.search(spelling, matrix)
        assert found, f"the matrix no longer states the count as {spelling!r}"
        assert _as_int(found.group(1)) == count, (
            f"{spelling!r} reads {found.group(1)!r} where the study's own structure carries {count}"
        )


def test_the_report_counts_what_the_studies_and_the_gates_have() -> None:
    """Fourteen spelled counts in the report say how wide a study was or how big a gate is.

    The report's artifact index and its study sections are the last place #95's rollout reaches, and
    they are where the Phase 42 lesson pays: reading them found two counts that had quietly gone
    false -- the fixture count, which the data directory outgrew by three, and the artifact index's
    report count, which was written when the directory held ten files and now holds forty-three --
    plus one arithmetic claim whose two spelled numbers had to agree with each other and did not
    (the suite had grown by seven members from twelve, not six). Each is owned here against the
    thing it counts, and the two Python-source producers are read with `ast`, per finding 82. The
    report-file count is written in digits on purpose: `forty-three` is past the numeral table's
    ceiling (#97), and owning a count the table cannot resolve would trade a stale sentence for a
    KeyError.

    The members sentence is owned as a *relation*, not as a constant: the guard reads both spelled
    numbers from the sentence and requires the second to be the registry minus the first, so the
    sentence stays true as the suite grows and no phase ever retypes the twelve.
    """
    restrike = json.loads(
        (REPO_ROOT / "experiments/restrike_gamma_map/results/restrike_gamma_map.json").read_text(
            encoding="utf-8"
        )
    )["asymptotics"]
    two_factor = json.loads(TWO_FACTOR_BOUND.read_text(encoding="utf-8"))["asymptotics"]
    fourth = json.loads(FOURTH_ORDER_MAP.read_text(encoding="utf-8"))["headline"]
    second = json.loads(SECOND_BOOK_MAP.read_text(encoding="utf-8"))["headline"]
    fifth = json.loads(
        (
            REPO_ROOT / "experiments/fifth_order_crossing_map/results/fifth_order_crossing_map.json"
        ).read_text(encoding="utf-8")
    )["headline"]
    stress = json.loads(
        (REPO_ROOT / "experiments/stress_testing/results/stress_testing_study.json").read_text(
            encoding="utf-8"
        )
    )["ranking"]
    refusals = json.loads(
        (
            REPO_ROOT / "experiments/real_data_risk_study/results/real_data_risk_study.json"
        ).read_text(encoding="utf-8")
    )["refusals"]
    stress_data_files = [
        entry["path"]
        for entry in json.loads(MANIFEST.read_text(encoding="utf-8"))["artifacts"]
        if "stress_testing" in entry["path"] and not entry["path"].endswith(".png")
    ]
    fixtures = [
        path
        for path in (REPO_ROOT / "data" / "fixtures").iterdir()
        if path.is_file() and not path.name.endswith(".provenance.json")
    ]
    reports = list((REPO_ROOT / "docs" / "phase_reports").glob("*.md"))
    provenance_cases = sum(
        1
        for node in ast.walk(
            ast.parse((REPO_ROOT / "python/quantrisk/experiments/metadata.py").read_text("utf-8"))
        )
        if isinstance(node, ast.FunctionDef) and node.name == "describe_provenance"
        for statement in ast.walk(node)
        if isinstance(statement, ast.Return)
    )
    validate_checks = sum(
        1
        for node in ast.walk(ast.parse((REPO_ROOT / "python/quantrisk/cli.py").read_text("utf-8")))
        if isinstance(node, ast.FunctionDef) and node.name == "command_validate"
        for call in ast.walk(node)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "_record"
    )
    suite_members = len(
        _literal_list(
            (REPO_ROOT / "tools/run_benchmark_suite.py").read_text(encoding="utf-8"), "MEMBERS"
        )
    )
    report = _tex_inventory_text()[1].replace("{,}", ",")

    pairs: list[tuple[str, int]] = [
        (r"of each of (\w+) rays the error", len(restrike)),
        (r"windows for the (\w+) joint rays", len(two_factor)),
        (r"across the (\w+) columns it finds", fourth["columns_swept"]),
        (
            r"that ladder's (\w+) radii come back at",
            len([key for key in second if key.startswith("radii_")]),
        ),
        (r"on all (\w+) books, and its worst", second["books_measured"]),
        (r"re-measures it on (\w+) further books", second["books_measured"] - 1),
        (r"rule on the same (\w+) books", fifth["books_measured"]),
        (r"(\w+) books were built by the Phase", next(iter(stress.values()))["books"]),
        (r"of (\w+) named scenarios", len(stress)),
        (r"all (\w+) stress artifacts are", len(stress_data_files)),
        (r"differs for the (\w+) reachable cases", provenance_cases),
        (r"checks (\w+) identities", validate_checks),
        (r"runs (\w+) identity checks", validate_checks),
        (r"(\w+) questions are refused", len(refusals)),
        (r"(\w+) committed fixtures of real responses", len(fixtures)),
        (r"(?<![A-Za-z\d#.-])(\w+(?:-\w+)?) report files, one per phase", len(reports)),
    ]
    for spelling, count in pairs:
        assert count > 0, f"{spelling!r} compares against an empty producer"
        found = re.search(spelling, report)
        assert found, f"the report no longer states the count as {spelling!r}"
        assert _as_int(found.group(1)) == count, (
            f"{spelling!r} reads {found.group(1)!r} where the tree carries {count}"
        )

    # The one relation: both numbers come out of the sentence, and the second must be the suite's
    # growth from the first, so the sentence cannot drift one member at a time.
    members = re.search(r"said (\w+) members.*?grown by (\w+) members since", report, re.S)
    assert members, "the report no longer relates the suite's growth to its quoted past"
    original, grown = _as_int(members.group(1)), _as_int(members.group(2))
    assert grown == suite_members - original, (
        f"the report says the suite grew by {grown} members from {original}, while the registry "
        f"carries {suite_members}"
    )


def test_documents_that_count_the_cpp_tests_agree_with_the_build() -> None:
    """The C++ totals are quoted in six places and changed under everyone this phase.

    Counted from CTest's own list rather than from a document, and skipped only where nothing
    has been built: in CI the lane that runs pytest runs immediately after the build, so the check
    is live there, which is where a stale count would otherwise survive. Only living documents are
    checked -- `docs/release_notes_v1.0.0.md` and the phase reports record the count at their own
    revision, and forcing them to track a moving binary would rewrite history to keep a test green.
    """
    build_dirs = sorted((REPO_ROOT / "build").glob("*")) if (REPO_ROOT / "build").is_dir() else []
    ctest = next(
        (
            directory / "CTestTestfile.cmake"
            for directory in build_dirs
            if (directory / "CTestTestfile.cmake").is_file()
        ),
        None,
    )
    if ctest is None:  # pragma: no cover - depends on whether the tree has been built
        pytest.skip("no CMake build directory; the C++ totals cannot be counted")
    listed = subprocess.run(
        ["ctest", "--test-dir", str(ctest.parent), "-N"],
        capture_output=True,
        text=True,
        check=False,
    )
    counted = re.findall(r"^\s*Test +#", listed.stdout, flags=re.M)
    assert counted, f"ctest -N produced no test list: {listed.stdout[:300]!r}"
    total = len(counted)

    claims = {
        "README.md": r"# (\d+) C\+\+ tests",
        "docs/interview_defense.md": [
            r"(\d+) C\+\+ tests under CTest",
            # The same total in the slash pair of the sheet's provenance row, "`v1.0.0`, 204 / 507
            # now", which the spelling above does not reach. Found by the inventory (#89).
            r"`v1\.0\.0`, (\d+) / \d+ now",
        ],
        "docs/reproducibility.md": [
            r"# (\d+) C\+\+ tests",
            # The same file states the count a second way, three paragraphs below the command that
            # annotates it -- "204 tests under CTest either way" -- and only the first spelling was
            # compared. That is Phase 27's abstract defect inside a document this phase began
            # inventorying, found by the inventory rather than by reading.
            r"(\d+) tests under CTest",
        ],
        # The report's headline paragraph stated its own CTest total for four releases beside a
        # section that stated a different one, and no pattern above reached it.
        "paper/technical_report.tex": r"The suite is (\d+) CTest entries",
    }
    for name, expected in claims.items():
        patterns = expected if isinstance(expected, list) else [expected]
        text = _folded_document(name)
        for pattern in patterns:
            assert re.search(pattern, text), (
                f"{name} no longer states the C++ test count as {pattern!r}, so that spelling "
                f"is unpoliced while still sitting in this guard's list"
            )
        found = [value for pattern in patterns for value in re.findall(pattern, text)]
        assert found, f"{name} no longer states the C++ test count"
        assert all(int(value) == total for value in found), (
            f"{name} says {found}, CTest lists {total}"
        )


def _cpp_test_binary() -> Path | None:
    """The built Catch2 binary, or None where nothing has been compiled.

    Located by glob rather than by preset name, because `dev` locally and `ci` on the runner are
    the same artifact under different directories, and the CTest guard already finds its build
    tree the same way.
    """
    builds = sorted((REPO_ROOT / "build").glob("*")) if (REPO_ROOT / "build").is_dir() else []
    for directory in builds:
        candidate = directory / "quantrisk_tests"
        if candidate.is_file():
            return candidate
    return None


def _source_test_case_count() -> int:
    """`TEST_CASE(` at the start of a line in `tests/cpp/*.cpp`.

    Line-anchored, because a `TEST_CASE` inside a comment or a string would otherwise be counted;
    the count exists to be compared with the binary's own, so a disagreement is a clue rather than
    a verdict about the source style.
    """
    total = 0
    for path in sorted((REPO_ROOT / "tests" / "cpp").glob("*.cpp")):
        total += len(re.findall(r"^\s*TEST_CASE\(", path.read_text(encoding="utf-8"), flags=re.M))
    return total


def test_documents_that_count_the_cpp_assertions_count_the_binarys_own() -> None:
    """`548,368 assertions in 203 test cases` was prose with no owner in four places.

    Finding 49 named this residue: CTest lists tests, not assertions, and the C++ count guard
    already owns the 204 entries, so the two numbers no guard reached were the assertion total
    and the Catch2-case total. This reads both producers. The binary runs `--verbosity quiet` and
    prints `All tests passed (N assertions in M test cases)`; the source is counted by its own
    `TEST_CASE(` blocks and required to agree with the binary's M, which is what turns "the
    documents quote the compiled suite" into "the documents quote the compiled suite, and the
    compiled suite is the source they describe".

    The CTest entry count is deliberately not asserted here -- finding 49's one-number-one-owner
    rule -- and skipping happens only where nothing has been built. In CI the lane that runs pytest
    runs immediately after `cmake --build`, so the check is live there, which is where a stale
    total would otherwise survive.
    """
    binary = _cpp_test_binary()
    if binary is None:  # pragma: no cover - depends on whether the tree has been built
        pytest.skip("no built Catch2 binary; the assertion total cannot be measured")
    run = subprocess.run(
        [str(binary), "--verbosity", "quiet"], capture_output=True, text=True, check=False
    )
    assert run.returncode == 0, run.stdout[-400:] + run.stderr[-400:]
    summary = re.search(r"All tests passed \(([\d,]+) assertions in (\d+) test cases\)", run.stdout)
    assert summary, f"no Catch2 summary line in {run.stdout[-400:]!r}"
    assertions = int(summary.group(1).replace(",", ""))
    cases = int(summary.group(2))

    sourced = _source_test_case_count()
    assert sourced == cases, (
        f"tests/cpp declares {sourced} TEST_CASE blocks and the binary reports {cases}; the two "
        f"producers disagree, so neither number is quotable by a document yet"
    )

    claims = {
        "README.md": r"C\+\+ tests, ([\d,]+) assertions",
        "docs/reproducibility.md": r"C\+\+ tests, ([\d,]+) assertions",
        "docs/interview_defense.md": [
            r"CTest \(([\d,]+) assertions in (\d+) Catch2",
            r"Today that is \d+ C\+\+ tests \(([\d,]+) assertions in (\d+) cases\)",
        ],
        "paper/technical_report.tex": r"([\d{},]+) assertions in (\d+) Catch2 cases",
    }
    for name, patterns in claims.items():
        text = _folded_document(name)
        groups = patterns if isinstance(patterns, list) else [patterns]
        for pattern in groups:
            found = re.findall(pattern, text)
            assert found, f"{name} no longer states the C++ assertion total as {pattern!r}"
            for row in found:
                cells = row if isinstance(row, tuple) else (row, str(cases))
                quoted = int(cells[0].replace("{,}", "").replace(",", ""))
                assert quoted == assertions, (
                    f"{name} quotes {cells[0]} assertions, binary {assertions}"
                )
                assert int(cells[1]) == cases, f"{name} quotes {cells[1]} cases, binary {cases}"


# ---------------------------------------------------------------------------------------------
# The rehearsal brief's question set, counted from `PROJECT_SPEC.md`.
#
# #89 predicted exactly this finding: a document outside the inventory restates a producer in its
# own spelling and nothing asks it. The sheet's opening line says its question set is "22 questions
# in four groups, reproduced here one for one and in order. Nothing added, nothing dropped." The
# brief's section carries 22 question bullets -- 25 bullets, three of which give the answer's shape
# rather than asking anything -- and the sheet has 28 `### Q` headings, because six were added as
# the work itself raised them. So the count needed a producer and the last clause was simply wrong;
# both are fixed here, in that order.

BRIEF_SECTION = "最终面试准备材料"


def _brief_question_groups() -> list[tuple[str, list[str]]]:
    """The brief's question set as (group, titles), in the order `PROJECT_SPEC.md` writes them.

    A bullet is a question when it ends in a question mark. That is the rule the section itself
    follows: its three non-question bullets -- `30秒版本`, `2分钟版本`,
    `deeper technical version` -- describe the shape of an answer, and every other bullet asks
    something.
    """
    text = (REPO_ROOT / "PROJECT_SPEC.md").read_text(encoding="utf-8")
    start = text.index(f"## {BRIEF_SECTION}")
    following = re.search(r"^## ", text[start + 3 :], re.M)
    end = start + 3 + following.start() if following else len(text)
    section = text[start + 3 : end]
    groups: list[tuple[str, list[str]]] = []
    for line in section.splitlines():
        if line.startswith("### "):
            groups.append((line[4:].strip(), []))
        elif line.startswith("- ") and line.rstrip().endswith("?") and groups:
            groups[-1][1].append(line[2:].strip())
    return groups


def test_the_rehearsal_sheet_reproduces_the_question_set_it_cites() -> None:
    """The sheet counts a question set, claims to reproduce it in order, and adds six of its own.

    Three claims in one sentence, none of them read by anything: the size of the brief's set, that
    the sheet reproduces it "one for one and in order", and that nothing was added. Counting is the
    cheap half; the order is the half that matters for a rehearsal sheet, because the numbering is
    how the answers get cited from the brief during an interview.

    The sixth, unclaimed property here is that the sheet's *added* questions never reuse a briefed
    title: a duplicate would let the same question carry two answers, one policed by this guard and
    one not.
    """
    groups = _brief_question_groups()
    briefed = [title for _, titles in groups for title in titles]
    assert briefed, "PROJECT_SPEC.md states no question bullets, so this guard checks nothing"

    text = (REPO_ROOT / "docs/interview_defense.md").read_text(encoding="utf-8")
    stated = re.search(r"(\d+) questions in four groups", text)
    assert stated, "the sheet no longer states the size of the question set it reproduces"
    assert int(stated.group(1)) == len(briefed), (
        f"the sheet cites {stated.group(1)} questions; PROJECT_SPEC.md's {BRIEF_SECTION} "
        f"section asks {len(briefed)}"
    )
    assert len(groups) == 4, f"the brief has {len(groups)} groups, not the four the sheet cites"

    sheet_groups = re.findall(r"^## \d+\. (.+)$", text, re.M)
    assert sheet_groups[: len(groups)] == [name for name, _ in groups], (
        f"the sheet's groups {sheet_groups[: len(groups)]} are not the brief's "
        f"{[name for name, _ in groups]}"
    )

    headings = re.findall(r"^### (Q(\d+))\. (.+)$", text, re.M)
    numbers = [int(row[1]) for row in headings]
    assert numbers == list(range(1, len(numbers) + 1)), (
        f"the sheet's Q labels are not consecutive from 1: {numbers}"
    )
    titles = [row[2].strip() for row in headings]
    assert titles[: len(briefed)] == briefed, (
        "the sheet does not reproduce the brief's questions one for one and in order:\n"
        + "\n".join(
            f"  Q{i + 1}: {title!r} where the brief asks {expected!r}"
            for i, (title, expected) in enumerate(zip(titles, briefed, strict=False))
            if title != expected
        )
    )
    added = titles[len(briefed) :]
    assert added, "the sheet adds no questions, so its 'plus six' clause needs rewriting"
    overlap = sorted(set(added) & set(briefed))
    assert not overlap, f"an added question repeats a briefed title: {overlap}"


# ---------------------------------------------------------------------------------------------
# The report's countable claims: every one is either compared with a producer by a named guard,
# or declared here with the reason it is a statement about the past or about a figure whose
# producer is the artifact named in the same sentence.
# ---------------------------------------------------------------------------------------------


def test_the_identity_checks_the_cli_runs_are_the_ones_the_documents_count() -> None:
    """`7 identity checks` was a shipped number no producer printed.

    README and `docs/reproducibility.md` annotate the `validate` command with its check count, and
    the report states the same quantity spelled ("it runs seven identity checks"), while nothing
    compared any of the three with the checks the CLI actually runs. That is the class findings 55
    and 57 registered for the C++ totals -- a figure several documents repeat and no producer
    prints -- and it survived here because the report's inventory read only the report.

    The producer is the entry point itself, in its JSON mode, resolved beside the running
    interpreter so the guard measures the build under test rather than a source checkout. Every
    document is then required to state what that run reports, which makes a fifth check in the CLI
    oblige three documentation edits. That is the point: the alternative is three documents
    agreeing with each other about a number nothing was asked.
    """
    script = Path(sys.executable).with_name("quantrisk")
    argv = ([str(script)] if script.exists() else [sys.executable, "-m", "quantrisk.cli"]) + [
        "validate",
        "--json",
    ]
    run = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout[-400:] + run.stderr[-400:]
    checks = json.loads(run.stdout[run.stdout.index("{") :])["checks"]
    assert checks, "the CLI reported no checks at all, so the count compared below would be vacuous"
    count = len(checks)

    spellings = {
        "README.md": r"(\d+) identity checks",
        "docs/reproducibility.md": r"(\d+) identity checks",
        "paper/technical_report.tex": r"runs (\w+) identity checks",
    }
    for name, pattern in spellings.items():
        text = _folded_document(name)
        found = re.findall(pattern, text)
        assert found, f"{name} states no identity-check count, so nothing pins it to {count}"
        for token in found:
            assert _as_int(token) == count, (
                f"{name} says {token} identity checks while the installed CLI runs {count}: {found}"
            )


_REPORT_NOUN_BODY = (
    r"artifacts?|bytes|tests?|cases|entries|rows|members|experiments|limitations|assertions"
    r"|markets|digits|checks|commands|sections|figures|pages|questions|jobs|assets|files"
    r"|modules|routes|rays|rungs|columns|books|releases|scenarios|fields|identities|steps|series"
    r"|windows|benchmarks|fixtures|oracles|versions|tags|presets|packages|observations|sides"
    r"|claims|models|criteria|radii|radius|moves|factors|orders|edges|candidates|ladders"
    r"|stencils|spreads?|runs|readings?|re-freezings?|paths?|definitions|budgets"
)
_REPORT_NOUNS = "(" + _REPORT_NOUN_BODY + ")"
# A number that is part of a word is not a claim: `(?<![A-Za-z\d])` keeps `Catch2 cases` and
# `sklearn2011}. Oracle versions` out of the inventory, which a bare lookbehind on digits let in.
# Four more exclusions, each from reading a real document with this rule (Phase 29 for the first
# two, Phase 35 for the third, Phase 40 for the fourth):
#   `#` -- a cross-reference (`docs/limitations.md` #77) is not a quantity;
#   a bare trailing period -- a list marker or the end of a sentence;
#   `.` -- a number that starts inside a longer dotted token is a slice of it, not a claim;
#   `-` -- a number after a hyphen is the second half of a compound (`Level-1 identities`,
#        `order-four radius`), which #100 recorded as the rule's own over-inclusion.
# Without them the inventory called "#77. Load moves the timings" and "on 5 of 5. Two books sit at
# the grid edge" countable claims, and read `cvxpy 1.9.3 are oracles` as 9.3 oracles and
# `quintic factor 1.000, quartic radius` as 000 radii -- an extractor that invents work for itself,
# and trains the reader to distrust the list it prints. Measured on this repository's seven
# documents, the `.` exclusion removes those two and no other claim.
# The number group keeps `{,}` (LaTeX thousands separators) and allows a decimal tail, so a bare
# trailing period is the only shape excluded.
# A percentage is a spelling of the quantity rather than a new claim kind: `32.6% spread` is a
# countable claim about spreads and the rule missed it because `%` is neither a digit nor a letter.
# Allowing `%` there does not sweep in `99 % VaR` or `100% volatility`, which have no countable
# noun after them and stay outside the inventory.
# `run` is deliberately absent while `runs` is present: in this corpus the singular fires only on
# `uv run` inside a command block, which the extractor would then report as paths-per-second
# claims (measured: `200000 uv run`), while `67 runs` and `160 runs` are real.
# The modifier slot takes an open-class word: `582 rolling windows`, `105 numbered entries`,
# `four further books`. It does not take a closed-class one, because a conjunction or preposition
# belongs to the clause around the number, not to the noun after it. Two phantoms were that shape,
# measured on 2026-10-17 over the five inventoried documents (231 hits between them): README.md's
# "the order-five-to-four piece ratio spans 0.057 to 0.588 and orders the outcome no better", which
# the slot read as a claim of 0.588 *orders*, and `docs/validation_matrix.md`'s "the ratios move by
# more than 10% between runs", read as a claim of 10 *runs*. The block is the class rather than
# those two words, because the next sentence in this register will glue a different conjunction, and
# property 8 checks every member can fail.
# The class is drawn at words that cannot modify a noun from in front in this register. `further`,
# `over`, `under`, `up`, `down`, `past`, `before`, `after` and `since` are left out of the block on
# purpose: they do double duty here -- "four further books" is a real count in the report, and
# `moves` and `books` are counted nouns in a risk vocabulary where a direction is an adjective. That
# list is also why `_CITATION_STOPWORDS` cannot be borrowed: it is a row-citation aid and
# carries `further`, `used`, `many` and `like`, so reusing it would have deleted a true claim.
# Property 8 measures the difference instead of trusting the prose.
_CLOSED_CLASS_MODIFIERS = (
    "a",
    "an",
    "and",
    "as",
    "at",
    "but",
    "between",
    "by",
    "for",
    "from",
    "in",
    "into",
    "nor",
    "of",
    "on",
    "onto",
    "or",
    "per",
    "so",
    "than",
    "the",
    "that",
    "these",
    "those",
    "to",
    "upon",
    "versus",
    "via",
    "what",
    "when",
    "where",
    "which",
    "who",
    "whom",
    "whose",
    "while",
    "with",
    "yet",
)
_MODIFIER_BLOCK = r"(?!(?:" + "|".join(_CLOSED_CLASS_MODIFIERS) + r")\s)"
# A refusal in the same slot, and #105 decided where it looks. #104's version refused a word that is
# itself on the noun list, which is what kept "60 markets spread over the plane" reading as sixty
# *markets*; but it refused "two radius definitions" and "3 path budgets" too, where the head is
# really is the head and the first is the thing counted, so the corpus carried two truncations.
# The slot cannot tell a compound head from a participle -- both are `<noun> <noun-shaped word>` --
# and the only evidence in the pattern is the head. So the block now reads two words: it refuses a
# counted noun in the modifier slot only when the word after it is one this corpus uses as a verb.
# Measured over the five inventoried texts as they stood before this change (198 phrases shipped):
# blanket refusal 198 with two
# phantoms, greedy with no refusal 200 with `60 markets spread` back, and this form 199 with neither
# truncation nor misattribution. Two wrong placements were measured too, because each looked
# plausible: refusing the head *outside* the optional group costs `one spread` and `zero spread`,
# two real claims, and a head test placed before the group kills the whole tail at that position and
# loses `60 markets` as well. Property 9 holds the four shapes apart.
_PARTICIPLE_HEADS = ("spread", "spanning")
_PARTICIPLE_HEAD_BLOCK = (
    r"(?!(?:" + _REPORT_NOUN_BODY + r")\s+(?:" + "|".join(_PARTICIPLE_HEADS) + r")\s)"
)
_CLAIM_TAIL = (
    r"\s*%?\s+"
    + _MODIFIER_BLOCK
    + r"(?:"
    + _PARTICIPLE_HEAD_BLOCK
    + r"[A-Za-z]+\.?\s+)?"
    + _REPORT_NOUNS
    + r"\b"
)
# One exclusion and one number shape, shared by the digit rule and the spelled rule below. Written
# twice they would drift, and the drift is invisible: a lookbehind loosened in only one of the two
# hands one reader a version number as a quantity while the other stays clean.
# The excluded set is letters, digits, `#`, `.` and `-`; the last is #100's fix, because a hyphen is
# what joins `order` to `four` and so let `the order-four radius` be read as a claim of four radii.
# Refusing it was measured over the six inventoried texts: exactly the five phantoms the two rules
# produce today disappear -- the report's `1 identities` twice, the matrix's `1 % steps`,
# and, where the spelled rule is not yet enabled, its `four radius`, `five crossing radius`
# and `five radius` -- and nothing is gained, because no real claim in this corpus sits
# after a hyphen. That measurement is
# the half of the change that has to be demonstrated rather than assumed; property 6 re-runs it.
# The excluded characters, with the dash written last because that is where it is a literal inside a
# character class: surgery on this string has to remove the trailing dash, not the one in `A-Z`.
_CLAIM_EXCLUDE_CHARS = r"A-Za-z\d#.-"
_CLAIM_EXCLUDE = rf"(?<![{_CLAIM_EXCLUDE_CHARS}])"
_CLAIM_DIGITS = r"\d[\d{},]*(?:\.\d+)?"
_CLAIM_NUMBER = _CLAIM_EXCLUDE + r"(" + _CLAIM_DIGITS + r")"
_REPORT_CLAIM = re.compile(_CLAIM_NUMBER + _CLAIM_TAIL, re.I)

# A count written in words is the same claim about the same quantity: `nineteen members` and
# `19 members` disagree exactly as often, and the register's own reader has resolved spelled words
# through `SPELLED_NUMBERS` since Phase 22 while the extractor could not see them (#95). The spelled
# alternatives are generated from that table rather than copied out of it, and property 5 measures
# the generation: drop one key and `twenty-two committed files` stops being a claim about twenty-two
# files at all, which no reader would notice in a diff.
# The widening is enabled per document, not globally, and that is a review decision rather than a
# convenience: measured on 2026-10-13 the five inventoried documents carry 109 spelled claims, and a
# first run that classified all of them at once would be a diff nobody can read. #95 records the
# staged rollout; `_SPELLED_DOCUMENTS` is the stage.
_SPELLED_WORDS = "|".join(sorted(SPELLED_NUMBERS, key=len, reverse=True))
_CLAIM_NUMBER_OR_WORD = (
    _CLAIM_EXCLUDE + r"((?:" + _CLAIM_DIGITS + r")|\b(?:" + _SPELLED_WORDS + r"))"
)
_SPELLED_REPORT_CLAIM = re.compile(_CLAIM_NUMBER_OR_WORD + _CLAIM_TAIL, re.I)

# `the Phase 1 consistency test` is one test named by the phase that wrote it, and `pinned in the
# Phase 2 test files` names files rather than counting them, so the number after the word is a
# label. One word, measured: across the five inventoried documents `Finding`, `Limitation`,
# `Section`, `Figure`, `Table` and bare `Q` produce no claim at all -- their numbers are either
# reached by `#` or sit before a noun that is not in the list -- so adding them here would be an
# exemption with nothing to exempt. The extractor self-test requires every entry to fire.
_LABEL_WORDS = ("Phase",)
_LABEL_BEFORE = re.compile(
    r"(?:^|\W)(?:" + "|".join(_LABEL_WORDS) + r")\s*$",
    re.I,
)


def _is_labelled(flat: str, at: int) -> bool:
    """Whether this number is the last element of a name rather than a quantity.

    Only the words before the number can matter and the pattern is anchored at its end, so the
    window is the last 60 characters rather than the prefix: scanning the prefix instead made this
    quadratic in the document's length, which the extractor self-test measured at 30 seconds.
    """
    return bool(_LABEL_BEFORE.search(flat[max(0, at - 60) : at]))


def _extract_claims(flat: str, *, spelled: bool = False) -> list[re.Match[str]]:
    """Every countable claim the rule finds, with the label shapes removed.

    Both inventories go through here, so a document cannot be read by a looser rule than the report.
    `spelled` selects the rule that also reads a numeral written in words; it is per document, and a
    document is only opted in once its claims have been classified -- see `_SPELLED_DOCUMENTS`.
    """
    rule = _SPELLED_REPORT_CLAIM if spelled else _REPORT_CLAIM
    return [match for match in rule.finditer(flat) if not _is_labelled(flat, match.start(1))]


# Pattern -> (owning test, file that holds it). Each pattern is required to occur verbatim in that
# file, so this list cannot claim an ownership some guard does not implement.
_REPORT_OWNED = {
    r"The suite is (\d+) CTest entries": (
        "test_documents_that_count_the_cpp_tests_agree_with_the_build",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+)\s+pytest\s+tests\s+with\s+the\s+validation": (
        "test_the_documents_that_count_python_tests_count_the_ones_that_exist",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+) collected without them": (
        "test_the_offline_test_count_is_measurable_before_the_runner",
        "tests/python/test_artifact_metadata.py",
    ),
    r"([\d{},]+) assertions in (\d+) Catch2 cases": (
        "test_documents_that_count_the_cpp_assertions_count_the_binarys_own",
        "tests/python/test_artifact_metadata.py",
    ),
    r"the frozen manifest hashes (\d+) artifacts": (
        "test_the_report_states_the_manifest_the_freeze_produced",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(?:contains|holds) (\d+) numbered entries": (
        "test_documents_that_count_the_limitations_agree_with_the_file",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+)\s+recorded\s+limitations": (
        "test_documents_that_count_the_limitations_agree_with_the_file",
        "tests/python/test_artifact_metadata.py",
    ),
    r"meets it at (\d+)\s+markets": (
        "test_the_derivation_command_agrees_at_the_precision_floor",
        "tests/python/test_fifth_order_partials.py",
    ),
    r"relative worst at (\d+) working digits": (
        "test_the_derivation_command_agrees_at_the_precision_floor",
        "tests/python/test_fifth_order_partials.py",
    ),
    # The report's spelled group (#95, Phase 43). The tag count's guard has read the spelled form
    # since Phase 21 -- it resolves `Nine` through the same table -- and what was missing was the
    # inventory's credit, not a producer.
    r"(\w+)\s+release tags exist": (
        "test_the_report_lists_the_release_tags_the_repository_carries",
        "tests/python/test_artifact_metadata.py",
    ),
    # The report's study-and-gate shapes (#95, Phase 43), owned by the guard that reads the artifact
    # block, the manifest, the directory, or the Python structure that performs the count.
    r"of each of (\w+) rays the error": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"windows for the (\w+) joint rays": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"across the (\w+) columns it finds": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"that ladder's (\w+) radii come back at": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"on all (\w+) books, and its worst": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"re-measures it on (\w+) further books": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"rule on the same (\w+) books": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) books were built by the Phase": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"of (\w+) named scenarios": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"all (\w+) stress artifacts are": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"differs for the (\w+) reachable cases": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"checks (\w+) identities": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"runs (\w+) identity checks": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) committed fixtures of real responses": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) questions are refused": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(?<![A-Za-z\d#.-])(\w+(?:-\w+)?) report files, one per phase": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    # The one relation in the group: both spelled numbers come out of the sentence and the second is
    # the registry's growth from the first, so neither is ever retyped.
    r"said (\w+) members": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
    r"grown by (\w+) members since": (
        "test_the_report_counts_what_the_studies_and_the_gates_have",
        "tests/python/test_artifact_metadata.py",
    ),
}

# One span the owner guard compares as a block: the manifest sentence, whose seven numbers are
# checked by `test_the_report_states_the_manifest_the_freeze_produced` against
# `evidence/manifest.json`. Both anchors and every pattern are required verbatim in that guard, and
# the span is owned only while it still holds exactly as many numbers as that guard compares.
_MANIFEST_REGION = {
    "anchor": "The manifest is committed and verified:",
    "close": "offline fixtures",
    "owner": "test_the_report_states_the_manifest_the_freeze_produced",
    "holder": "tests/python/test_artifact_metadata.py",
}

_REPORT_SRC = re.compile(r"\\src\{([^}]*)\}")

# Everything else, each entry a literal phrase in the report's prose and what its numbers are a
# statement about. The guard checks each entry twice: an anchor that stops matching the document is
# stale, and an anchor that exempts nothing the other rules do not already cover is dead weight, so
# this list can neither accrete nor be padded to make a paragraph pass.
_REPORT_DECLARED: dict[str, str] = {
    "over 30 joint moves": (
        "the equality control's own move count, published in the artifact's control block and "
        "re-executed by the run rather than restated from prose"
    ),
    "at 200{,}000 paths over 250 steps": (
        "the Heston xi=0 collapse probe's path and step configuration, recorded in the model card "
        "the paragraph cites; no frozen artifact carries a Heston result (docs/limitations.md #86)"
    ),
    "combined standard errors for 20, 80 and 320 steps": (
        "the Heston step-refinement probe's rung configuration, recorded in the model card the "
        "paragraph cites; no frozen artifact carries a Heston result (docs/limitations.md #86)"
    ),
    "and variance value over": (
        "the Heston positivity probe's path configuration, in the same card as the two entries "
        "above and for the same reason (docs/limitations.md #86)"
    ),
    "Monte Carlo stress VaR at": (
        "the path count of the stress sampler's cross-check, recorded in the phase report the "
        "sentence cites; the frozen stress artifact carries the ranking and multipliers, not the "
        "Monte Carlo configuration"
    ),
    # `"Level-1 identities"` was declared here until #100: the claim it excused was the
    # extractor reading `1` out of `Level-1` as a count of identities. With a hyphen
    # excluded the claim is never raised, so the exemption would have been keeping
    # nothing -- which is what the decorative check is for, and why this is a comment.
    "convention bridge rather than derived, because the": (
        "the two written conventions of the EWMA recursion, centred at zero and centred at the "
        "target, which `docs/limitations.md` item 39 records as disagreeing whenever the mean is "
        "material; the shrinkage intensity in the same paragraph is the claim, and no artifact "
        "enumerates a convention"
    ),
    "16 later cases had never": (
        "quoted from the incident this report recounts, in that printout's own words"
    ),
    "exposed 6 failing cases": "quoted from the incident this report recounts",
    # `pinned in the Phase 2 test files` was declared here until this phase's label rule made the
    # extractor refuse it: `Phase 2` names the files rather than counting them, so the claim the
    # exemption existed for is no longer a claim. The guard reported the entry as exempting nothing.
    "310 pytest tests with no release tag": (
        "end-of-Phase-9 baseline, recorded in the phase report it cites"
    ),
    "31 CTest entries": "a past CI run quoted as history in the sentence that names it",
    "1{,}000 steps is about 1.6 GB": "a sizing estimate for a hypothetical, labelled as one",
    # The report's narrative numerals (#95, Phase 43): counts of idiom, assumption and incident that
    # no structure in the tree enumerates. Each reason names what a producer would have to be.
    "Convexity buys": (
        "an order-of-magnitude idiom about how much a second-order term dominates, read off the "
        "table beside it; the table's own ratios are the claims, and they are quoted as digits"
    ),
    "one volatility,": (
        "the fixture's composition, named in the same parenthesis as the equities and the rate it "
        "sits beside; the fixture is defined in the stress experiment's code, not counted anywhere"
    ),
    "holds only while": (
        "the bound's assumption -- one factor moving -- restated as a scope, not a measurement; "
        "the two-factor extension the next subsection takes up is what was measured"
    ),
    "Two checks say the added piece": (
        "the paragraph's own roadmap of the two arguments it then makes in full; the arguments are "
        "the claims, and each is owned where its numbers live"
    ),
    "agreement at the precision floor means": (
        "an equivalence statement -- two computations agreeing to 1e-11 are one function at that "
        "precision -- which is a reading of the agreement figures, not a count of anything"
    ),
    "comparisons by roughly": (
        "an order-of-magnitude improvement quoted from an incident; the before and after "
        "tolerances are the claims and are quoted as digits in the same sentence"
    ),
    "steepener; credit is": (
        "the register's own wording for limitation 46, restated; the register is the source and "
        "its size is owned, not this paraphrase of one entry"
    ),
    "macOS-committed artifact in the last digits of": (
        "the shape of a recorded platform disagreement -- which fields disagreed -- quoted from "
        "the incident the audit carries; no artifact counts float fields by disagreement"
    ),
    "The same bound when": (
        "a section heading naming its own subject; the section's content measures the bound, and "
        "the count of factors in the title is not a quantity the section produces"
    ),
}


# A declared anchor reaches only the words around it, because an exemption is a claim about one
# sentence. The citation rule is the one that reads a whole paragraph, since an artifact backs the
# argument rather than a single clause.
_DECLARE_RADIUS = 40


def _is_declared(flat: str, at: int, anchors: list[str]) -> bool:
    """Whether one of `anchors` sits within `_DECLARE_RADIUS` characters of this claim."""
    return any(
        found.start() - _DECLARE_RADIUS <= at < found.end() + _DECLARE_RADIUS
        for anchor in anchors
        for found in re.finditer(re.escape(anchor), flat)
    )


def _tex_inventory_text() -> tuple[str, str]:
    """The report in two aligned strings, comments blanked and soft breaks turned into spaces.

    Both are the same length, so an offset found in the flat text is an offset in the file, which is
    how the guard reports a claim's line. LaTeX reflows a sentence across physical lines, so an
    inventory read line by line would miss `8 correctness\\nbenchmarks` -- one of the seven numbers
    the manifest guard compares -- and would report the document as quieter than it is.
    """
    source = (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    masked = "\n".join(
        re.sub(r"\S", " ", line) if line.lstrip().startswith("%") else line
        for line in source.splitlines()
    )
    return masked, masked.replace("\n", " ")


def _tex_line(masked: str, offset: int) -> int:
    return 1 + masked.count("\n", 0, offset)


def _paragraph_span(masked: str, offset: int) -> tuple[int, int]:
    """The paragraph around an offset: LaTeX's own unit of one continuing argument.

    A citation belongs to the paragraph, not to a radius in characters. Reading only the nearest
    hundred characters would have called the backtesting design unowned while the sentence four
    lines later named the artifact the design was run to produce.
    """
    before = masked.rfind("\n\n", 0, offset)
    after = masked.find("\n\n", offset)
    return (0 if before < 0 else before + 2), (len(masked) if after < 0 else after)


def _cites_frozen_artifact(window: str, frozen: set[str]) -> bool:
    """Whether the paragraph names a file or directory the evidence freeze hashes.

    A citation ending in `/` names the experiment, and the freeze carries its result files, so a
    directory citation counts only when at least one frozen path lives under it.
    """
    for path in _REPORT_SRC.findall(window):
        clean = path.replace("\\_", "_")
        if clean.endswith("/"):
            if any(frozen_path.startswith(clean) for frozen_path in frozen):
                return True
        elif clean in frozen:
            return True
    return False


def _frozen_artifact_paths() -> set[str]:
    """The repo-relative paths `evidence/manifest.json` hashes -- the producers a sentence can cite.

    A number read out of one of these is not a number the report invented: the freeze carries the
    bytes it was read from, and `test_the_manifest_hashes_every_experiment_results_directory` keeps
    the freeze honest about which directories it covers.
    """
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {str(entry["path"]) for entry in manifest["artifacts"]}


def test_every_countable_claim_in_the_report_is_owned_or_declared() -> None:
    """The report stated one fact two ways, six releases apart, nothing asked what it owns.

    Finding 55 is the mechanism: `paper/technical_report.tex` printed the current artifact count in
    one paragraph and the `v1.1.0` count in another, and every guard over the document compares one
    phrasing each, so neither paragraph was compared with the other. The general form is to
    inventory each `<number> <countable noun>` claim and require each to be either (a) inside a span
    a named guard compares with its producer or (b) declared, with the reason it is not a living
    quantity. Classifying a new numeric sentence is the step missing when the stale count shipped.

    Two things keep the lists honest rather than decorative. An owned pattern must occur verbatim in
    the source of the guard named, so a claim cannot be exempted by a comparison nobody wrote. And a
    list entry that stops matching the document is reported stale, so neither list can accrete.
    """
    masked, flat = _tex_inventory_text()
    assert len(masked) == len(flat), "the inventory lost its offset alignment"
    claims = _extract_claims(flat, spelled=True)
    assert claims, "the extractor matches nothing in the report, so this guard proves nothing"

    owned: list[tuple[int, int]] = []
    for pattern, (owner, holder) in _REPORT_OWNED.items():
        _pattern_is_owned_by(pattern, owner, holder)
        hits = list(re.finditer(pattern, flat))
        assert hits, f"the owned pattern {pattern!r} matches nothing in the report any more"
        for hit in hits:
            for group in range(1, hit.lastindex + 1):
                owned.append(hit.span(group))

    region_source = (REPO_ROOT / _MANIFEST_REGION["holder"]).read_text(encoding="utf-8")
    for key in ("anchor", "close"):
        assert _MANIFEST_REGION[key] in region_source, (
            f"the manifest region is keyed on {_MANIFEST_REGION[key]!r}, which its owner "
            f"{_MANIFEST_REGION['owner']} no longer searches for"
        )
    start = flat.find(_MANIFEST_REGION["anchor"])
    assert start >= 0, "the report no longer states the manifest's size in its own words"
    close = start + flat[start:].index(_MANIFEST_REGION["close"]) + len(_MANIFEST_REGION["close"])
    # The owner reads the sentence the same way it does in its own guard: `{,}` becomes `,` before
    # the patterns are applied, because LaTeX writes the thousands separators inside braces.
    region = flat[start:close].replace("{,}", ",")
    patterns = tuple(pattern for pattern, _ in _MANIFEST_CLAIMS)
    for pattern in patterns:
        assert pattern in region_source, f"the manifest guard no longer uses {pattern!r}"
        assert re.search(pattern, region), f"the manifest sentence no longer matches {pattern!r}"
    numbers = re.findall(r"(?<![A-Za-z\d])\d[\d{},]*", region)
    assert len(numbers) == len(patterns), (
        f"the manifest sentence holds {len(numbers)} numbers but the guard compares "
        f"{len(patterns)}; the span is no longer owned as a block"
    )

    for anchor in _REPORT_DECLARED:
        assert anchor in flat, f"the declared anchor {anchor!r} is not in the report: it is stale"

    frozen = _frozen_artifact_paths()
    assert frozen, "the evidence manifest lists no artifacts, so a citation could not be matched"

    def classify(match: re.Match[str], without_anchor: str | None = None) -> str:
        """How this claim is accounted for: `region`, `owned`, `cited`, `declared`, or `unowned`.

        `without_anchor` re-runs the classification with one declared exemption withheld, which is
        how the guard knows an anchor is load-bearing rather than decorative.
        """
        at = match.start(1)
        if start <= at < close:
            return "region"
        if any(lo <= at < hi for lo, hi in owned):
            return "owned"
        anchors = [a for a in _REPORT_DECLARED if a != without_anchor]
        if _is_declared(flat, at, anchors):
            return "declared"
        low, high = _paragraph_span(masked, at)
        return "cited" if _cites_frozen_artifact(flat[low:high], frozen) else "unowned"

    verdicts = [classify(match) for match in claims]
    unowned = [
        (_tex_line(masked, m.start(1)), m.group(0), " ".join(flat[: m.start(1)].split()[-90:]))
        for m, verdict in zip(claims, verdicts, strict=True)
        if verdict == "unowned"
    ]
    assert not unowned, "the report makes countable claims nobody owns:\n" + "\n".join(
        f"  line {line}: {claim!r} near ...{context}" for line, claim, context in unowned
    )

    # A declared anchor has to be the reason at least one claim is accounted for. An exemption that
    # the citation rule or another anchor already covers is dead weight, and dead weight in an
    # exemption list is how a guard stops being able to fail.
    decorative = []
    for anchor, reason in _REPORT_DECLARED.items():
        if not any(
            verdict == "declared" and classify(match, without_anchor=anchor) == "unowned"
            for match, verdict in zip(claims, verdicts, strict=True)
        ):
            decorative.append(f"  {anchor!r}: {reason}")
    assert not decorative, "declared exemptions that exempt nothing:\n" + "\n".join(decorative)


# ---------------------------------------------------------------------------------------------
# The same inventory over the two documents that route a reader to those producers.
#
# Phase 28 registered this debt. The report's claims were inventoried while `README.md` and
# `docs/reproducibility.md` restated the same producers in their own spellings, and reading those
# two files with the rule found a stale twin on the first pass: `docs/reproducibility.md` carried
# "# 481 tests here" three lines above its own correct "494 pytest tests with the `oracles` extra",
# where the prose had been synced in Phase 23 and the command annotation had not been synced at all.
# A guard that requires the right number to be *present* cannot see a wrong number beside it; an
# inventory that requires every number to be *accounted for* can. That is the difference between the
# count guards this repository already has and this one.

_MARKDOWN_INVENTORY = (
    "README.md",
    "docs/reproducibility.md",
    "docs/interview_defense.md",
    "docs/validation_matrix.md",
)

# The documents whose spelled-numeral claims the inventory reads. Bringing one in is a phase's work:
# its owners have to carry the spelled spelling of each pattern they already own, and every residual
# claim has to answer with a reason. #95 measured 108 spelled-only claims over the five inventoried
# texts (counted as occurrences, so a phrase a document states twice counts twice); these four carry
# 63 of them -- 18 README, 10 reproducibility, 14 sheet, 21 matrix -- and the report's 45 are what
# is left. A document joins by being listed here, and the inventory guard refuses a listing whose
# claims are not all classified, so the set cannot grow quietly and cannot be decorative.
_SPELLED_DOCUMENTS = (
    "README.md",
    "docs/reproducibility.md",
    "docs/interview_defense.md",
    "docs/validation_matrix.md",
)

# #99's defect was a citation whose row number existed while its sentence described another row:
# the front page said "Row 14 is the other kind of weakness: the bound on the stress map's
# truncation error", and the bound is row 15. Existence was already policed by
# `test_the_validation_matrix_numbers_its_rows_once_and_in_order`; meaning was not. A citation
# counts as *claiming* when it puts a descriptor in apposition to the number, predicates on it, or
# possesses it -- the three shapes the README bullets and the matrix prose take. A comparison whose
# descriptor sits before the number ("the same truncations as row 19") is not this shape, and
# deciding it would need the comparing row's cells too; #99 records that as the scope boundary.
_ROW_CITATION_DOCUMENTS = (*_MARKDOWN_INVENTORY, "paper/technical_report.tex")
_CLAIMING_ROW = re.compile(r"[Rr]ow\s+(\d+[a-z]?)(?:,\s+the\s+[^,]{2,60},|\s+is\s+|\u2019s\s|'s\s)")
_CITATION_STOPWORD_TEXT = (
    "able above about after again all also an and any are as at back be because been"
    " being below between both but by can did do does done down for from further had"
    " has have he her here him his how if in into is it its itself just like made"
    " make many may me might more most much must no not now of on once or other our"
    " out over own same she should since so some such than that the their them then"
    " there these they this those through to under until up upon us use used very was"
    " we were what when where which while who whom why will with without would you"
    " your"
)
_CITATION_STOPWORDS = frozenset(_CITATION_STOPWORD_TEXT.split())


def _citation_terms(phrase: str) -> set[str]:
    """The content words a citation claims, folded to a shared stem on both sides of the comparison.

    Prose and table say the same thing in different inflections -- row 17 publishes what its cell
    calls a `published` error, and a row whose cells read `identities` is cited as an `identity`.
    Folding `ies`/`es`/`s`/`ed` on the citation *and* on the row makes those agree; the fold is
    deliberately short (no general stemmer) because a long one would match words that are not the
    same claim, and every rule here has to be readable in one pass.
    """
    terms: set[str] = set()
    for word in re.findall(r"[a-z]+", phrase.lower()):
        if len(word) < 4 or word in _CITATION_STOPWORDS:
            continue
        if word.endswith("ies"):
            word = f"{word[:-3]}y"
        elif word.endswith("es"):
            word = word[:-2]
        elif word.endswith("s"):
            word = word[:-1]
        elif word.endswith("ed") and len(word) > 4:
            word = word[:-2]
        terms.add(word)
    return terms


def _matrix_row_cells() -> dict[str, str]:
    """Each validation-matrix row's own cells as one line, keyed by the label the table gives it."""
    table = (REPO_ROOT / "docs" / "validation_matrix.md").read_text(encoding="utf-8")
    cells: dict[str, str] = {}
    for line in table.splitlines():
        found = re.match(r"^\| (\d+[a-z]?) \|", line)
        if found:
            cells[found.group(1)] = " ".join(part.strip() for part in line.split("|")[2:-1])
    return cells


# (document, row, the words the sentence claims that row is about). A phrase has to occur inside
# its own citation's window and every content word of it has to appear in the cited row's cells, so
# the list can neither invent a citation nor point one at a row it never describes. The words are
# the claim's, not the row's whole name: `the real-data arm` claims real data, and "arm" is the
# sentence's noun, not a fact about the table.
_ROW_CLAIMS: tuple[tuple[str, str, str], ...] = (
    ("README.md", "6", "Heston"),
    ("README.md", "9b", "the bootstrap interval coverage"),
    ("README.md", "13", "the real-data arm"),
    ("README.md", "15", "the bound on the stress map's truncation"),
    ("docs/validation_matrix.md", "16", "identities"),
    ("docs/validation_matrix.md", "17", "publishes"),
    ("docs/validation_matrix.md", "17", "joint-shock error is quadratic"),
    (
        "docs/validation_matrix.md",
        "22",
        "books, grid, tolerance and contiguous paired-magnitude rule",
    ),
    ("docs/validation_matrix.md", "22", "radii"),
)


def test_every_claim_about_a_validation_matrix_row_describes_that_row() -> None:
    """A sentence that says what a row is does so in words the row itself uses.

    The registry is the only hand-written part, and both of its directions are checked: an entry
    whose phrase no citation carries is stale, and a citation no entry describes is unclassified.
    That is the shape #98 left as doctrine -- a hand-typed pointer is worth nothing until something
    structural can make it fail.
    """
    cells = _matrix_row_cells()
    assert cells, "the matrix no longer parses into numbered rows, so nothing here can be compared"
    citations: list[tuple[str, str, str]] = []
    for document in _ROW_CITATION_DOCUMENTS:
        text = _folded_document(document)
        for match in _CLAIMING_ROW.finditer(text):
            citations.append(
                (document, match.group(1), text[max(0, match.start() - 40) : match.end() + 260])
            )
    assert citations, (
        "no claiming row citation exists in the inventoried texts, so this proves nothing"
    )

    phrases: dict[tuple[str, str], list[str]] = {}
    for document, row, phrase in _ROW_CLAIMS:
        phrases.setdefault((document, row), []).append(phrase)

    unclassified = [
        f"{document} row {row}: {window[:80]!r}"
        for document, row, window in citations
        if not any(phrase in window for phrase in phrases.get((document, row), ()))
    ]
    assert not unclassified, f"row claims with no registered description: {unclassified}"

    dead = [
        (document, row, phrase)
        for (document, row), items in phrases.items()
        for phrase in items
        if not any(
            (cited_document, cited_row) == (document, row) and phrase in window
            for cited_document, cited_row, window in citations
        )
    ]
    assert not dead, f"registered row claims the documents no longer make: {dead}"

    for document, row, phrase in _ROW_CLAIMS:
        assert row in cells, f"{document} cites row {row}, which the matrix does not contain"
        missing = _citation_terms(phrase) - _citation_terms(cells[row])
        assert not missing, (
            f"{document} says row {row} is about {sorted(missing)}, which its own cells never "
            f"mention: {cells[row][:120]!r}"
        )


# #102 asked for the one thing the inventory never had: sentences whose quantities are known
# independently of the rule, so the rule can be scored against them instead of only reporting what
# it found. Each entry is (document, a phrase that occurs once in it, the quantities that sentence
# really counts). The needle is not the claim: the guard takes the enclosing unit from the document,
# runs the shipped rule over that, and compares. Gold is written by reading the unit, so a rule hit
# that is not a quantity is a false positive and a quantity the rule cannot see is a miss -- both
# lists frozen below, so widening the rule has to shrink the miss list on purpose, not by accident.
_CLAIM_CORPUS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "README.md",
        "runs all nineteen members",
        (
            "nineteen members",
            "four correctness benchmarks",
            "fourteen statistical experiments",
            "one performance benchmark",
        ),
    ),
    (
        "README.md",
        "twenty-six rows over those twelve components",
        ("twenty-six rows", "twelve components"),
    ),
    ("README.md", "618 shocks tested", ("618 shocks",)),
    (
        "README.md",
        "only one arm is real",
        ("three entries", "one arm", "six experiments", "seven experiments"),
    ),
    ("README.md", "QuantLib 1.43, SciPy 1.18.1", ()),
    (
        "docs/validation_matrix.md",
        "the six partials of total order five",
        ("six partials",),
    ),
    ("docs/validation_matrix.md", "at a 1% shock", ("1% shock",)),
    (
        "docs/interview_defense.md",
        "with three estimator families planned",
        ("three estimator families",),
    ),
    ("docs/interview_defense.md", "far beyond any 95 % or 99 % level", ()),
    (
        "docs/interview_defense.md",
        "Five points cannot buy a replacement mechanism",
        ("five points",),
    ),
    (
        "docs/interview_defense.md",
        "between the two narrowest scales",
        ("two narrowest scales", "four maps"),
    ),
    (
        "paper/technical_report.tex",
        "Two Level-1 identities guard",
        ("two Level-1 identities",),
    ),
    (
        "paper/technical_report.tex",
        "gives the four calibration arms",
        ("four calibration arms",),
    ),
    (
        "paper/technical_report.tex",
        "Three validation levels are defined",
        ("three validation levels",),
    ),
    ("paper/technical_report.tex", "20{,}000 days", ("200 blocks", "20{,}000 days")),
)

# What the rule could not see, and what it saw that is not a quantity, measured
# on 2026-10-17. A ratchet, not a comment: leaving the rule alone and editing this list reds, and so
# does a rule change that silently improves or worsens recall.
# Measured by running the shipped rule over the corpus. Every entry was read in its unit first: each
# counts a real thing (618 shocks that were run, twelve components the matrix rows cover, three
# estimator families that were planned), and the rule cannot see it because the noun is not in
# `_REPORT_NOUNS` -- or, for the last entry, because a hyphenated modifier is not one of the single
# words the tail allows. The corpus is *targeted*, chosen to include known blind spots, so these 16
# are named misses and not an estimate of recall over the documents; #102 keeps that distinction.
_CLAIM_RULE_MISSES = (
    "README.md :: 618 shocks",
    "README.md :: one arm",
    "README.md :: one performance benchmark",
    "README.md :: six experiments",
    "README.md :: twelve components",
    "docs/interview_defense.md :: five points",
    "docs/interview_defense.md :: four maps",
    "docs/interview_defense.md :: three estimator families",
    "docs/interview_defense.md :: two narrowest scales",
    "docs/validation_matrix.md :: 1% shock",
    "docs/validation_matrix.md :: six partials",
    "paper/technical_report.tex :: 20{,}000 days",
    "paper/technical_report.tex :: 200 blocks",
    "paper/technical_report.tex :: four calibration arms",
    "paper/technical_report.tex :: three validation levels",
    "paper/technical_report.tex :: two level-1 identities",
)
_CLAIM_RULE_FALSE_POSITIVES: tuple[str, ...] = ()


def _corpus_sentences(document: str, needle: str) -> list[str]:
    """Every sentence of *document* that contains *needle*, which must be exactly one.

    The unit comes from the document, never from this file, so the corpus cannot assert a
    sentence the tree does not contain -- the same reason the plant list points at lines
    rather than copying them.
    """
    flat = _folded_document(document)
    sentences = [part.strip() for part in re.split(r"(?<=[.!?|])\s+", flat) if needle in part]
    assert sentences, f"{needle!r} appears in no sentence of {document}"
    assert len(sentences) == 1, f"{needle!r} spans {len(sentences)} sentences of {document}"
    return sentences


def test_the_claim_rule_is_scored_against_sentences_whose_quantities_are_known() -> None:
    """Recall and precision of the extractor, measured rather than asserted.

    #95 measured what the spelled rule finds, #100 and #101 measured two of its edges, and
    the missing piece: nothing in the tree could say how many quantities the rule *does not see*,
    because every count of them came from the rule itself. This scores the shipped rule against gold
    written by reading the sentences, and freezes the disagreement in both directions.
    """
    assert len(_CLAIM_CORPUS) >= 12, "the corpus is too small to score anything"
    extracted_all: list[str] = []
    gold_all: list[str] = []
    misses: list[str] = []
    false_positives: list[str] = []
    for document, needle, expected in _CLAIM_CORPUS:
        (sentence,) = _corpus_sentences(document, needle)
        extracted = {
            match.group(0).strip().lower() for match in _extract_claims(sentence, spelled=True)
        }
        wanted = {item.lower() for item in expected}
        extracted_all.extend(sorted(extracted))
        gold_all.extend(sorted(wanted))
        misses.extend(f"{document} :: {item}" for item in sorted(wanted - extracted))
        false_positives.extend(f"{document} :: {item}" for item in sorted(extracted - wanted))

    assert sorted(misses) == sorted(_CLAIM_RULE_MISSES), (
        f"the rule's blind spots moved: measured {sorted(misses)}, recorded "
        f"{sorted(_CLAIM_RULE_MISSES)}"
    )
    assert sorted(false_positives) == sorted(_CLAIM_RULE_FALSE_POSITIVES), (
        f"the rule's precision moved: measured {sorted(false_positives)}, recorded "
        f"{sorted(_CLAIM_RULE_FALSE_POSITIVES)}"
    )
    assert gold_all and extracted_all, (
        "the corpus produced no gold and no hits, so neither rate is a fact"
    )
    recall = (len(gold_all) - len(misses)) / len(gold_all)
    precision = (len(extracted_all) - len(false_positives)) / len(extracted_all)
    assert 0.0 < recall <= 1.0 and 0.0 < precision <= 1.0, (recall, precision)


# The unbiased half of #102. The frame is every unit in the five inventoried texts that is longer
# than 25 characters and contains a number token -- measured 1,016 units on 2026-10-17 -- and the
# sample is every 42nd of them in document order from index 0, which is 25 units. The frame is built
# from the documents each run, so a reworded sentence moves the sample and this guard says so rather
# than quietly scoring a stale annotation.
_CLAIM_SAMPLE_STEP = 42
_CLAIM_SAMPLE_FRAME_MIN = 26
_CLAIM_SAMPLE_NUMBER = re.compile(
    r"(?<![A-Za-z\d])\d[\d{},]*(?:\.\d+)?\b"
    r"|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
    r"|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)\b",
    re.I,
)
# The frame indices the gold below was written against, frozen. Annotating a moving sample twice is
# how a measurement becomes a rumour.
_CLAIM_SAMPLE_INDICES = (0, 42, 84, 126, 168, 210, 252, 294, 336, 378, 420, 462, 504, 546, 588)
_CLAIM_SAMPLE_INDICES += (630, 672, 714, 756, 798, 840, 882, 924, 966, 1008)

# Gold, by frame index: the count phrases each sampled unit really asserts, written as the unit
# writes them. Fifteen of the 25 units hold no quantity at all -- a version string, a tolerance
# (`10^-12`), a line range, a limitation reference (`(22)`), an HTTP status pair (`301 then 404`)
# and a LaTeX derivation -- and they are in the sample because the frame took them, not because
# they were chosen. The sample was re-read on 2026-12-06 after the README grew: the units moved,
# so every annotation below was rewritten against the text now on disk rather than carried over.
_CLAIM_SAMPLE_GOLD: dict[int, tuple[str, ...]] = {
    42: ("Three levels",),
    84: ("2 of 5 books", "5 books", "5 of 5", "three orders"),
    126: ("216 tests",),
    252: ("2 min",),
    294: ("30 s",),
    420: ("four rays",),
    714: ("Three scenarios",),
    798: ("28 scenario/book combinations",),
    882: ("60 markets", "60 working digits"),
    1008: ("Six requests",),
}

# Re-read on 2026-12-08 after the README's platform hero moved the frame. The annotations above
# were written by reading every sampled unit on disk, not by copying the extractor's own hits.
# Seven of the fourteen gold phrases are outside the rule's shape; the other seven are hit, so
# the sample still measures precision as well as recall.
_CLAIM_SAMPLE_MISSES = (
    "42 README.md :: three levels",
    "84 README.md :: 2 of 5 books",
    "84 README.md :: 5 of 5",
    "252 docs/interview_defense.md :: 2 min",
    "294 docs/interview_defense.md :: 30 s",
    "798 paper/technical_report.tex :: 28 scenario/book combinations",
    "1008 paper/technical_report.tex :: six requests",
)
_CLAIM_SAMPLE_FALSE_POSITIVES: tuple[str, ...] = ()


def _claim_sample() -> list[tuple[int, str, str]]:
    """The (frame index, document, unit) triples the unbiased sample is drawn from."""
    units: list[tuple[int, str, str]] = []
    index = 0
    for document in _ROW_CITATION_DOCUMENTS:
        for part in re.split(r"(?<=[.!?|])\s+", _folded_document(document)):
            part = part.strip()
            if len(part) < _CLAIM_SAMPLE_FRAME_MIN or not _CLAIM_SAMPLE_NUMBER.search(part):
                continue
            units.append((index, document, part))
            index += 1
    return units


def test_the_claim_rules_recall_and_precision_are_estimated_on_a_sample() -> None:
    """Recall and precision on a sample the rule did not pick, so the numbers can be extrapolated.

    The targeted corpus says *which* quantities the rule misses; it cannot say how many, because its
    units were chosen to contain known misses. This draws every 42nd unit of the frame that
    contains a number, scores the shipped extractor against gold written by reading those units, and
    freezes the disagreement both ways.
    """
    frame = _claim_sample()
    indices = [index for index, _, _ in frame]
    assert len(frame) >= 500, f"the frame holds {len(frame)} units, so a 25-unit sample is noisy"
    assert [i for i in indices if i % _CLAIM_SAMPLE_STEP == 0] == list(_CLAIM_SAMPLE_INDICES), (
        "the sampled units moved with the documents: re-annotate the gold, do not edit this assert "
        "to make it pass"
    )
    sampled = {i: (doc, part) for i, doc, part in frame if i % _CLAIM_SAMPLE_STEP == 0}

    gold_total = 0
    misses: list[str] = []
    false_positives: list[str] = []
    for index, (document, part) in sorted(sampled.items()):
        extracted = {m.group(0).strip().lower() for m in _extract_claims(part, spelled=True)}
        wanted = {item.lower() for item in _CLAIM_SAMPLE_GOLD.get(index, ())}
        gold_total += len(wanted)
        misses.extend(f"{index} {document} :: {item}" for item in sorted(wanted - extracted))
        false_positives.extend(
            f"{index} {document} :: {item}" for item in sorted(extracted - wanted)
        )

    assert gold_total >= 8, f"the sample holds {gold_total} gold quantities -- too few to score"
    assert sorted(misses) == sorted(_CLAIM_SAMPLE_MISSES), f"sampled recall moved: {sorted(misses)}"
    assert sorted(false_positives) == sorted(_CLAIM_SAMPLE_FALSE_POSITIVES), (
        f"sampled precision moved: {sorted(false_positives)}"
    )


# The census #101 asked for. Phase 49 scored the rule on a systematic sample and could report recall
# but not precision, because the 25 sampled units produced exactly one extraction, and a
# denominator of one is not a rate. A document is small enough to enumerate: every hit the rule
# prints in it is then either a quantity someone has read and confirmed or a named phantom, and the
# ratio of the two lists
# is a precision measurement with a real denominator. README.md is the first document censused;
# `_PRECISION_PENDING` names the rest, with each one's hit count measured below so the backlog is a
# quantity rather than a vagueness -- #101's exact complaint about the report's declared exemptions.
# Gold is the extracted spelling of each real count, lowercased, read from the document in the same
# view the ownership inventory uses so the two guards always describe the same hits.
_CENSUS_README_GOLD = (
    "600 checks",
    "7 identity checks",
    "twenty-six rows",
    "160 runs",
    "four rows",
    "nineteen members",
    "four correctness benchmarks",
    "fourteen statistical experiments",
    "fourteen experiments",
    "582 rolling windows",
    "three coverage tests",
    "three questions",
    "five books",
    "5 books",
    "three orders",
    "two books",
    "six books",
    "three files",
    "three artifacts",
    "107 numbered entries",
    "three entries",
    "seven experiments",
    "565,398 assertions",
    "seven ci jobs",
    "six members",
)
# Measured empty on 2026-10-17, after the modifier slot stopped accepting a closed-class word. It
# is not empty by construction: before that fix this document printed `0.588 and orders`, a hit the
# rule invented by reading the conjunction in "spans 0.057 to 0.588 and orders the outcome" as an
# adjective ahead of the noun `orders`. A list that can only be empty is a list that cannot be
# checked, so the load-bearing half lives in
# `test_the_claim_extractor_reads_percentages_and_refuses_labels`: reopening the slot returns
# exactly the two phantoms the corpus was measured to hold.
_CENSUS_README_PHANTOMS: tuple[str, ...] = ()
# The next two documents in the queue, censused on 2026-10-17 by reading every hit in its sentence.
# The criterion a hit has to meet to be gold is stated because the earlier phases implied it: the
# number must *measure* the noun the phrase names -- either as a count of them (`19 members`,
# `two radii`) or as their value (`32.6% spread`, `0.15 cubic radius`, `35,143,688 paths/s`, where
# `/s` is a unit rather than a second thing counted). A hit is a phantom when the noun is not what
# the number measures at all: the conjunction that glued a clause end to a verb (README's
# `0.588 and orders`), and now a second shape -- `two radius` here, from "two radius
# definitions were wrong", where the number counts *definitions* and the rule reached for
# `radius` because `definitions` is not on the noun list. #104's collision refusal cannot catch
# that one: there is no modifier to refuse, and choosing the later noun needs to know it is a
# head noun rather than a verb, which is the part of English the register names as out of reach.
_CENSUS_REPRO_GOLD = (
    "12 artifacts",
    "19 members",
    "20.8% spread",
    "216 tests",
    "32.6% spread",
    "565,398 assertions",
    "654 pytest tests",
    "7 identity checks",
    "four modules",
    "nineteen members",
    "one artifact",
    "one reading",
    "six orders",
    "six releases",
    "three artifacts",
    "twenty-three committed files",
    "twenty-three readings",
    "two digits",
    "585 tests",
)
_CENSUS_REPRO_PHANTOMS: tuple[str, ...] = ()
_CENSUS_SHEET_GOLD = (
    "0.15 cubic radius",
    "0.46 reading",
    "1,000 paths",
    "10,000 paths",
    "100,000 antithetic paths",
    "107 entries",
    "107 numbered entries",
    "18,816 rows",
    "20,000,000 terminal paths",
    "200,000 paths",
    "215 cases",
    "21,130,162 paths",
    "22 questions",
    "30 joint moves",
    "330 python tests",
    "341 python tests",
    "35,143,688 paths",
    "4 scenarios",
    "4,453,163 paths",
    "45,982,736 paths",
    "492 rows",
    "5 books",
    "654 pytest tests",
    "654 python tests",
    "565,398 assertions",
    "69 cases",
    "80,258,165 paths",
    "five books",
    "four rays",
    "one test",
    "twelve columns",
    "twenty-three re-freezings",
    "two cases",
    "two columns",
    "two equivalent routes",
    "two radii",
    "two radius definitions",
    "two tests",
    "two versions",
    "585 tests",
)
# Empty from Phase 56: the sheet's one phantom, `two radius`, was the truncation #105 named, and the
# head-conditioned refusal reads it whole as `two radius definitions`, a count of rejected designs
# the sentence does make. Measured 19 of 19 on `docs/reproducibility.md`, 40 of 40 on this sheet.
_CENSUS_SHEET_PHANTOMS: tuple[str, ...] = ()
# The last two documents in the queue, and the reason #105 stays open rather than being fixed.
# The matrix's 31 phrases all measure the noun they name -- including `60 markets`, the reading
# Phase 51's collision refusal produced, which is the first time a fix here has been checked by
# a later enumeration rather than by the guard that shipped it. The report's 84 include one
# truncation of the same shape as the sheet's: `3 path`, from "40 seeds $\times$ 3 path budgets
# $\times$ 4 scenarios", where the head noun `budgets` is not on the list. Both phantoms are
# named rather than reworded away.
_CENSUS_MATRIX_GOLD = (
    "107 numbered limitations",
    "12 columns",
    "160 runs",
    "18,816 grid rows",
    "18,816 rows",
    "19 members",
    "2 books",
    "30 joint moves",
    "5 books",
    "5 curated cases",
    "50 steps",
    "60 columns",
    "60 markets",
    "five books",
    "five curated cases",
    "five prior books",
    "five prior radii",
    "five rows",
    "four joint rays",
    "four markets",
    "four rays",
    "six books",
    "six fields",
    "three fred series",
    "three orders",
    "three unmoved books",
    "twenty-six rows",
    "two factors",
    "two routes",
    "two rows",
    "two vanna routes",
)
_CENSUS_MATRIX_PHANTOMS: tuple[str, ...] = ()
_CENSUS_REPORT_GOLD = (
    "107 numbered entries",
    "107 recorded limitations",
    "10{,}000 observations",
    "11 failing assertions",
    "12 cases",
    "16 later cases",
    "16 offline fixtures",
    "190 ctest entries",
    "1{,}000 steps",
    "200 steps",
    "200{,}000 paths",
    "216 ctest entries",
    "20{,}000 paths",
    "25 rows",
    "250 observations",
    "250 scenarios",
    "250 steps",
    "3 path budgets",
    "30 joint moves",
    "31 ctest entries",
    "310 pytest tests",
    "320 steps",
    "373 solved windows",
    "3{,}177 aligned observations",
    "4 scenarios",
    "400{,}000 paths",
    "41 pytest tests",
    "492 rows",
    "50 steps",
    "565{,}398 assertions",
    "654 pytest tests",
    "582 windows",
    "6 failing cases",
    "60 markets",
    "60 working digits",
    "600 monthly observations",
    "67 runs",
    "7{,}209{,}433 bytes",
    "8 assets",
    "8 correctness benchmarks",
    "800 steps",
    "95 artifacts",
    "eight float fields",
    "five books",
    "five earlier radii",
    "four books",
    "four files",
    "four further books",
    "four joint rays",
    "four reachable cases",
    "four stress artifacts",
    "one credit spread",
    "one factor moves",
    "one spread",
    "seven identities",
    "seven identity checks",
    "seven members",
    "seven named scenarios",
    "seven orders",
    "seven scenarios",
    "six books",
    "six readings",
    "sixteen committed fixtures",
    "sixty report files",
    "eleven release tags",
    "three coverage tests",
    "three fred series",
    "three persistent series",
    "three questions",
    "three rays",
    "three readings",
    "three rows",
    "three scenarios",
    "three swept columns",
    "twelve columns",
    "twelve members",
    "twenty-three committed re-freezings",
    "two barrier rows",
    "two checks",
    "two definitions",
    "two factors",
    "two orders",
    "two radii",
    "two sides",
    "zero spread",
)
# Empty from Phase 56, and this is the entry's reversal condition met by measurement rather than by
# argument. #105 recorded that the blanket collision refusal repaired `60 markets` at the cost of
# two truncations, and that the greedy alternative bought those two back and lost the markets again.
# The head-conditioned block wins both: `3 path budgets` and `two radius definitions` read whole,
# `60 markets` still lands on the markets, and `one spread` and `zero spread` survive -- which each
# wrong placement destroyed. What remains is the cost #105 named and the census now covers: a
# participle absent from `_PARTICIPLE_HEADS` produces a phantom silently, and only this enumeration
# notices.
_CENSUS_REPORT_PHANTOMS: tuple[str, ...] = ()
_PRECISION_CENSUS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "README.md": (_CENSUS_README_GOLD, _CENSUS_README_PHANTOMS),
    "docs/reproducibility.md": (_CENSUS_REPRO_GOLD, _CENSUS_REPRO_PHANTOMS),
    "docs/interview_defense.md": (_CENSUS_SHEET_GOLD, _CENSUS_SHEET_PHANTOMS),
    "docs/validation_matrix.md": (_CENSUS_MATRIX_GOLD, _CENSUS_MATRIX_PHANTOMS),
    "paper/technical_report.tex": (_CENSUS_REPORT_GOLD, _CENSUS_REPORT_PHANTOMS),
}
# Empty by choice, not by deletion: the partition assert below is what makes a newly inventoried
# document a decision instead of an omission, and the pending half of it is only ever non-empty
# while the queue runs. Enumerated 2026-10-18, after #105's repair: 199 distinct phrases across
# the five texts, 199 quantities and no phantom left to name. The queue ran 2026-10-17 at 198
# phrases, 196 quantities and two phantoms, both of them #105's compound-head shape.
_PRECISION_PENDING: tuple[str, ...] = ()


def _census_hits(document: str) -> set[str]:
    """Every claim the shipped rule extracts from *document*, in the view the inventory reads.

    Markdown goes through the masked text the inventory classifies claims in, so a count inside an
    HTML comment is not a claim here either; the report goes through the same folding its own
    inventory uses.
    """
    if document in _MARKDOWN_INVENTORY:
        flat = _markdown_inventory_text(document)[1]
    else:
        flat = _folded_document(document)
    return {match.group(0).strip().lower() for match in _extract_claims(flat, spelled=True)}


def test_the_claims_a_document_prints_are_a_census_and_not_a_sample() -> None:
    """Per-document precision: every hit the rule prints is a real count or a named phantom.

    Recall says what the rule cannot see and precision says what it should not have seen. Phase 48
    measured the first on a targeted corpus and Phase 49 put an unbiased denominator under it; the
    second has only ever been hand-judged claim by claim (#101), and one document small enough to
    enumerate in full turns the judgement into a census -- 24 real counts and 1 phantom in README.md
    on 2026-10-17, which is a 96% precision reading nobody had.

    All five inventoried texts are censused, in the readings after #105's repair: README.md 24 of
    24 (it printed 25 with one phantom before Phase 50 refused the conjunction),
    `docs/reproducibility.md` 19 of 19, the rehearsal sheet 40 of 40,
    `docs/validation_matrix.md` 31 of 31, and the report 85 of 85. Across the five, **199 of 199**
    distinct phrases are quantities and the phantom lists are empty -- the two truncations that
    were left, `two radius` and `3 path`, are read whole as `two radius definitions` and `3 path
    budgets` now. The denominator is distinct phrases, not occurrences: `527 pytest tests` printed
    twice in one document is one entry, and a rate written `paths/s` measures the noun it names.
    """
    assert set(_PRECISION_CENSUS) | set(_PRECISION_PENDING) == set(_ROW_CITATION_DOCUMENTS), (
        "an inventoried document is neither censused nor pending: "
        f"{sorted(set(_ROW_CITATION_DOCUMENTS) - set(_PRECISION_CENSUS) - set(_PRECISION_PENDING))}"
    )
    assert not set(_PRECISION_CENSUS) & set(_PRECISION_PENDING), (
        f"{sorted(set(_PRECISION_CENSUS) & set(_PRECISION_PENDING))} is both censused and pending"
    )

    for document, (gold, phantoms) in _PRECISION_CENSUS.items():
        hits = _census_hits(document)
        assert gold, f"{document} has no gold list, so its census asserts nothing"
        assert not set(gold) & set(phantoms), (
            f"{document} calls {sorted(set(gold) & set(phantoms))} both a quantity and a phantom"
        )
        assert set(gold) <= hits, (
            f"{document} no longer prints these real counts, so the census is scoring a document "
            f"that is not on disk: {sorted(set(gold) - hits)}"
        )
        measured_phantoms = sorted(hits - set(gold))
        assert measured_phantoms == sorted(phantoms), (
            f"{document}'s precision census moved: the rule prints "
            f"{sorted(set(hits) - set(gold))} as hits that are not quantities, and the recorded "
            f"phantom list is {sorted(phantoms)} -- a new phantom names a defect in the rule, "
            "and a phantom that has stopped firing means the rule changed and this list was not "
            "told"
        )
        precision = len(gold) / len(hits)
        assert len(hits) >= 15, (
            f"{document} yields {len(hits)} hits, too few for the ratio to be a measurement"
        )
        assert 0.0 < precision <= 1.0, (precision, len(gold), len(hits))

    # The pending side of the queue is a number, not an admission: each document's hit count is what
    # its census will have to read, so the backlog grows visibly when the rule widens.
    for document in _PRECISION_PENDING:
        hits = _census_hits(document)
        assert hits, f"{document} is pending a census but the rule prints no claims in it at all"


_MD_BACKTICK = re.compile(r"`([^`\n]+)`")


def _markdown_inventory_text(relative: str) -> tuple[str, str]:
    """A markdown document as (masked, flat), offset-aligned the way the tex inventory is.

    Only HTML comments are blanked. A fenced code block is not a comment: the command annotations in
    these two documents are where most of their countable claims live, and skipping the blocks would
    read the files as quieter than they are -- which is how the stale count survived a decade of
    green gates.
    """
    source = (REPO_ROOT / relative).read_text(encoding="utf-8")
    masked = re.sub(r"<!--.*?-->", lambda match: " " * len(match.group(0)), source, flags=re.S)
    return masked, masked.replace("\n", " ")


def _markdown_claim_window(masked: str, at: int) -> tuple[int, int]:
    """The paragraph around a claim, except inside a table, where a row is the unit.

    Markdown reflows a paragraph across physical lines the way LaTeX does, so `_paragraph_span`
    carries over. A table does not: each row describes a different artifact, and letting one row's
    citation excuse the block would rate a findings table as safely as repeating the path in every
    row -- and the findings table is exactly where these documents put their result numbers.
    """
    line_start = masked.rfind("\n", 0, at) + 1
    if masked[line_start : line_start + 1] == "|":
        line_end = masked.find("\n", at)
        return line_start, len(masked) if line_end < 0 else line_end
    return _paragraph_span(masked, at)


def _suite_key_artifacts(frozen: set[str]) -> set[str]:
    """The suite's member keys whose artifact the evidence freeze hashes.

    README's findings table keys its rows by member name rather than by path. The registry is the
    only thing that says which artifact a row describes, so a row counts as cited when its key
    resolves to a frozen file -- and a key the registry has dropped resolves to nothing, which is
    why the citation is read through the registry instead of by pasting a path into the prose.
    """
    return {member.key for member in _load_suite_members() if str(member.artifact) in frozen}


def _cites_frozen_artifact_markdown(window: str, frozen: set[str], keys: set[str]) -> bool:
    """Whether this claim's paragraph or row names a producer the freeze carries."""
    for token in _MD_BACKTICK.findall(window):
        clean = token.strip()
        if clean in frozen or clean in keys:
            return True
        if clean.endswith("/") and any(frozen_path.startswith(clean) for frozen_path in frozen):
            return True
        if any(frozen_path.startswith(clean + "/") for frozen_path in frozen):
            return True
    return False


# Each pattern has to occur verbatim in the guard named as its owner, exactly as in the report's
# list, so a claim here cannot be exempted by a comparison nobody wrote.
_MARKDOWN_OWNED: dict[str, tuple[str, str]] = {
    r"(\d+) identity checks": (
        "test_the_identity_checks_the_cli_runs_are_the_ones_the_documents_count",
        "tests/python/test_artifact_metadata.py",
    ),
    r"all\s+(\d+)\s+members": (
        "test_documents_that_count_the_suite_members_agree_with_the_registry",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+) checks": (
        "test_the_committed_artifact_is_the_run_it_claims",
        "tests/python/test_shock_survival.py",
    ),
    r"(\d+) tests under CTest": (
        "test_documents_that_count_the_cpp_tests_agree_with_the_build",
        "tests/python/test_artifact_metadata.py",
    ),
    r"C\+\+ tests, ([\d,]+) assertions": (
        "test_documents_that_count_the_cpp_assertions_count_the_binarys_own",
        "tests/python/test_artifact_metadata.py",
    ),
    r"carries (\d+) numbered entries": (
        "test_documents_that_count_the_limitations_agree_with_the_file",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+)\s+pytest\s+tests\s+with\s+the\s+`oracles`\s+extra": (
        "test_the_documents_that_count_python_tests_count_the_ones_that_exist",
        "tests/python/test_artifact_metadata.py",
    ),
    r"collects\s+(\d+)\s+tests\s+without\s+it": (
        "test_the_documents_that_count_python_tests_count_the_ones_that_exist",
        "tests/python/test_artifact_metadata.py",
    ),
    # The rehearsal sheet's and the matrix's own spellings, added with the inventory extension
    # (#89). Each is the literal pattern the named guard searches with, which is what the verbatim
    # check below enforces: the sheet does not become exempt because a guard *could* read it.
    r"collects (\d+) tests without": (
        "test_the_offline_test_count_is_measurable_before_the_runner",
        "tests/python/test_artifact_metadata.py",
    ),
    r"python -m pytest -q\s+# (\d+) tests collected offline": (
        "test_the_offline_test_count_is_measurable_before_the_runner",
        "tests/python/test_artifact_metadata.py",
    ),
    r"has all (\d+)\s*\n?numbered entries": (
        "test_documents_that_count_the_limitations_agree_with_the_file",
        "tests/python/test_artifact_metadata.py",
    ),
    r"docs/limitations\.md` \((\d+) entries\)": (
        "test_documents_that_count_the_limitations_agree_with_the_file",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+) C\+\+ tests under CTest": (
        "test_documents_that_count_the_cpp_tests_agree_with_the_build",
        "tests/python/test_artifact_metadata.py",
    ),
    r"`v1\.0\.0`, (\d+) / \d+ now": (
        "test_documents_that_count_the_cpp_tests_agree_with_the_build",
        "tests/python/test_artifact_metadata.py",
    ),
    r"CTest \(([\d,]+) assertions in (\d+) Catch2": (
        "test_documents_that_count_the_cpp_assertions_count_the_binarys_own",
        "tests/python/test_artifact_metadata.py",
    ),
    r"Today that is \d+ C\+\+ tests \(([\d,]+) assertions in (\d+) cases\)": (
        "test_documents_that_count_the_cpp_assertions_count_the_binarys_own",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+)\s+Python tests with the validation oracles installed": (
        "test_the_documents_that_count_python_tests_count_the_ones_that_exist",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(?:instead of|rather than) the (\d+) cases they\s+hold": (
        "test_the_documents_that_count_python_tests_count_the_ones_that_exist",
        "tests/python/test_artifact_metadata.py",
    ),
    r"`v1\.0\.0`, \d+ / (\d+) now": (
        "test_the_documents_that_count_python_tests_count_the_ones_that_exist",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+) questions in four groups": (
        "test_the_rehearsal_sheet_reproduces_the_question_set_it_cites",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d[\d,]{5,}) paths/s in the C\+\+ core": (
        "test_documents_quote_the_performance_figures_the_artifact_actually_holds",
        "tests/python/test_artifact_metadata.py",
    ),
    r"versus (\d[\d,]{5,}) paths/s in an equivalent pure-Python loop": (
        "test_documents_quote_the_performance_figures_the_artifact_actually_holds",
        "tests/python/test_artifact_metadata.py",
    ),
    r"vectorised NumPy (\d[\d,]{5,}) paths/s": (
        "test_documents_quote_the_performance_figures_the_artifact_actually_holds",
        "tests/python/test_artifact_metadata.py",
    ),
    r"\(([0-9.]+)e-(\d+) worst relative over (\d+) markets": (
        "test_the_derivation_command_agrees_at_the_precision_floor",
        "tests/python/test_fifth_order_partials.py",
    ),
    # The spelled spellings (#95). A count written in words is the same claim as the same count
    # written in digits, and the guards below have always read the words through `SPELLED_NUMBERS`
    # -- what they never had was a spelling the inventory could match a claim against. Each entry is
    # the literal its owner searches with, so the credit is transcription, not invention; the last
    # five are fragments or lead phrases of a pattern the owner holds, which the verbatim check
    # admits because the owner really does search with them.
    r"is the full table . (\w+(?:-\w+)?) rows over": (
        "test_documents_that_count_the_validation_matrix_rows_agree_with_the_table",
        "tests/python/test_artifact_metadata.py",
    ),
    r"runs\s+all\s+(\w+)\s+members": (
        "test_documents_that_count_the_suite_members_agree_with_the_registry",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+)\s+correctness\s+benchmarks": (
        "test_documents_that_count_the_suite_members_agree_with_the_registry",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+)\s+statistical\s+experiments": (
        "test_documents_that_count_the_suite_members_agree_with_the_registry",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+)\s+of\s+the\s+(\w+)\s+members\s+report\s+`skipped`": (
        "test_documents_that_count_the_suite_members_agree_with_the_registry",
        "tests/python/test_artifact_metadata.py",
    ),
    r"quietly skipping (\w+) members": (
        "test_documents_that_count_the_suite_members_agree_with_the_registry",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) experiments, each answering": (
        "test_the_readme_experiment_count_agrees_with_the_experiments_on_disk",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) CI jobs run on every push": (
        "test_the_ci_lane_that_runs_the_guards_fetches_what_they_read",
        "tests/python/test_artifact_metadata.py",
    ),
    r"is (\w+) modules that gate": (
        "test_the_offline_test_count_is_measurable_before_the_runner",
        "tests/python/test_artifact_metadata.py",
    ),
    # These three live in `test_the_performance_guards_are_not_vacuous`, whose readings loop
    # compares the committed history; Phase 41 had credited them to the sibling figures guard,
    # which the syntax check below could not have tolerated.
    r"re-frozen (\w+(?:-\w+)?) times": (
        "test_the_performance_guards_are_not_vacuous",
        "tests/python/test_artifact_metadata.py",
    ),
    r"those (\w+(?:-\w+)?) committed files": (
        "test_the_performance_guards_are_not_vacuous",
        "tests/python/test_artifact_metadata.py",
    ),
    r"same (\w+(?:-\w+)?) readings give": (
        "test_the_performance_guards_are_not_vacuous",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) rows in the full matrix are the ones": (
        "test_documents_that_count_their_own_enumerations_agree_with_their_lists",
        "tests/python/test_artifact_metadata.py",
    ),
    r"and (\w+) entries matter more than the rest": (
        "test_documents_that_count_their_own_enumerations_agree_with_their_lists",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) artifacts carry wall-clock columns": (
        "test_documents_that_count_their_own_enumerations_agree_with_their_lists",
        "tests/python/test_artifact_metadata.py",
    ),
    r"for (\w+) files its wall-clock columns": (
        "test_documents_that_count_their_own_enumerations_agree_with_their_lists",
        "tests/python/test_artifact_metadata.py",
    ),
    r"The (\w+) artifacts that do move": (
        "test_documents_that_count_their_own_enumerations_agree_with_their_lists",
        "tests/python/test_artifact_metadata.py",
    ),
    # The rehearsal sheet's group (#95, Phase 41). The first five are read by the guard that
    # compares them with the crossing artifacts' own `headline`; the next two are the sheet's
    # inline enumerations; the last is its fourth spelling of the committed-reading count.
    r"along (\w+) rays scaled down": (
        "test_documents_that_count_the_crossing_maps_shape_agree_with_the_frozen_artifacts",
        "tests/python/test_artifact_metadata.py",
    ),
    r"across the (\w+) columns, the cubic finds": (
        "test_documents_that_count_the_crossing_maps_shape_agree_with_the_frozen_artifacts",
        "tests/python/test_artifact_metadata.py",
    ),
    r"the same quantity on (\w+) books": (
        "test_documents_that_count_the_crossing_maps_shape_agree_with_the_frozen_artifacts",
        "tests/python/test_artifact_metadata.py",
    ),
    r"The (\w+) books were chosen to span": (
        "test_documents_that_count_the_crossing_maps_shape_agree_with_the_frozen_artifacts",
        "tests/python/test_artifact_metadata.py",
    ),
    r"that book's (\w+) radii come back at": (
        "test_documents_that_count_the_crossing_maps_shape_agree_with_the_frozen_artifacts",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) equivalent routes to the same statement": (
        "test_documents_that_count_their_own_enumerations_agree_with_their_lists",
        "tests/python/test_artifact_metadata.py",
    ),
    r"The (\w+) cases I would be pushed on": (
        "test_documents_that_count_their_own_enumerations_agree_with_their_lists",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\d+)/(\d+) benchmark-suite members executed": (
        "test_documents_that_count_the_suite_members_agree_with_the_registry",
        "tests/python/test_artifact_metadata.py",
    ),
    r"across the (\w+(?:-\w+)?) re-freezings": (
        "test_the_performance_guards_are_not_vacuous",
        "tests/python/test_artifact_metadata.py",
    ),
    r"(\w+) tests? re-executes? the published benchmark script": (
        "test_the_documents_that_count_python_tests_count_the_ones_that_exist",
        "tests/python/test_artifact_metadata.py",
    ),
    # The validation matrix's group (#95, Phase 42). The first two counts already had a guard that
    # read them in digits and `(\w+)`; what was missing was the spelling the inventory could credit.
    r"It has (\w+(?:-\w+)?) rows rather than twelve": (
        "test_documents_that_count_the_validation_matrix_rows_agree_with_the_table",
        "tests/python/test_artifact_metadata.py",
    ),
    r"## (\w+) rows that need the prose to be honest": (
        "test_the_validation_matrix_heading_counts_its_own_caveat_paragraphs",
        "tests/python/test_artifact_metadata.py",
    ),
    # The rest are the shape of a study: how wide the sweep was, counted from the artifact or
    # from the structure that performs it.
    r"on (\w+) rays, 3\.0 on a pure-spot ray": (
        "test_documents_that_count_the_studies_grids_agree_with_their_producers",
        "tests/python/test_artifact_metadata.py",
    ),
    r"nested differentiation at [0-9.e-]+ on (\w+) markets": (
        "test_documents_that_count_the_studies_grids_agree_with_their_producers",
        "tests/python/test_artifact_metadata.py",
    ),
    r"the (\w+) fields reached by": (
        "test_documents_that_count_the_studies_grids_agree_with_their_producers",
        "tests/python/test_artifact_metadata.py",
    ),
    r"across (\w+) fourth-order partials": (
        "test_documents_that_count_the_studies_grids_agree_with_their_producers",
        "tests/python/test_artifact_metadata.py",
    ),
}

# Literal phrases whose numbers are not living quantities, and why. Checked twice, as the report's
# list is: an anchor in neither document is stale, and an anchor that excuses nothing anywhere is
# dead weight -- so this list cannot be padded to make a paragraph pass, and an owner invented here
# fails the verbatim check above rather than passing quietly.
_MARKDOWN_DECLARED: dict[str, str] = {
    "12 artifacts reported VOLATILE": (
        "a dated end-to-end verification of one suite re-run in one fresh clone, recorded in the "
        "paragraph that names that clone; the freeze carries the artifacts, not the tally of a run "
        "whose tree was discarded"
    ),
    # Added with the two documents this phase brings in (#89). Each is load-bearing: the inventory
    # re-runs its own classification with one anchor withheld and reports an exemption that then
    # exempts nothing.
    "on this machine, between the": (
        "a rate from an earlier committed run, quoted as the low of the range the sentence is "
        "describing; the sheet's current readings are owned, this one is history"
    ),
    "memory-light; at the": (
        "another committed reading, in the sentence that says its own workload arithmetic is "
        "arithmetic"
    ),
    "of the same loop": (
        "a workload size chosen to make the division legible, not a measurement of anything"
    ),
    "moved one mutation's anchor from": (
        "quoted from the incident the answer recounts, in the printout's own words -- the same "
        "class as the report's `16 later cases had never`"
    ),
    "let the long-dated book publish a": (
        "the radius a superseded definition of the measure published, named in the sentence that "
        "refutes it"
    ),
    "tests at `v1.0.0`": (
        "the suite's size at that tag, stated by docs/release_notes_v1.0.0.md, which is the "
        "revision the row is about"
    ),
    "corner gaps 1.819909 / 0.456807 /": (
        "the third corner gap rounded to two decimals, printed beside the value it rounds"
    ),
    "the equality control is bit-identity over": (
        "the move count of the equality control, the same figure the report declares and the "
        "artifact's control block publishes"
    ),
    # `"relative, best of"` was declared for the matrix's `1 % steps`, which was the
    # extractor reading `1` out of `best of 1 %-...` after a hyphen. #100's exclusion
    # removes the claim, so the exemption removed itself.
    "A CRR lattice at": (
        "the lattice depth docs/model_cards/crr_binomial.md states beside its measured error; "
        "the frozen artifact carries the slopes and final errors, not the depth"
    ),
    # The two spelled claims in the opted-in pair that are not a quantity of anything in this tree
    # (#95). Each is load-bearing: withholding it leaves the claim unowned, so neither is a spare.
    "restated a freeze": (
        "the release gap finding 55 counted on the revision graph when it was written, a property "
        "of that superseded PDF rather than of this tree -- the guard policing the render compares "
        "its sources, not the number of tags between two releases"
    ),
    "within the last one or": (
        "an idiom for agreement in the last place or two of a floating-point reading; no producer "
        "counts digits, and the readings it summarises are each owned by the guard that publishes "
        "them"
    ),
    # The rehearsal sheet's group (#95, Phase 41). Five counts have a producer and are owned;
    # these five are counts of things no artifact enumerates, and each reason says what the
    # producer would have to be to disagree.
    "tests specified here": (
        "the two *families* of coverage test the sentence names. The core declares three functions "
        "across them -- `kupiec_pof_test`, and Christoffersen's independence and "
        "conditional-coverage tests, all three inventoried by the extension-surface guard -- so "
        "the count is of families and nothing in this tree counts families"
    ),
    "resolves to exactly": (
        "what one `ctest -R` name matched at the run the answer describes, proved by the `-N` "
        "listing in the same sentence; the tree's CTest total is owned elsewhere and fixes no "
        "name's width"
    ),
    "versions of the radius definition": (
        "the two superseded definitions the same answer goes on to describe, which finding 46 "
        "records; they are rejected designs, and no artifact publishes a count of the definitions "
        "it did not keep"
    ),
    "`+0.15` are": (
        "the sign-symmetric pair the sentence quotes, `-0.15` and `+0.15`; how many columns the "
        "artifact sweeps is owned by the crossing-map guard, and this says nothing about that"
    ),
    "radius definitions were wrong": (
        "the matrix row's restatement of the sheet's own answer, declared there for the same reason"
    ),
    # The validation matrix's group (#95, Phase 42). Its counts of a study's shape are owned; these
    # five count routes, axes and a layout rule -- things no producer in this tree enumerates.
    "ways gets": (
        "the table's layout rule: a component validated by two methods carries two rows. The row "
        "count and the component count are owned by the guard beside it; this names neither"
    ),
    "Schwarz makes": (
        "the closed form and the slope along the other factor, both named in the same cell. No "
        "artifact enumerates routes of a derivative, and the residuals they produce are the row's "
        "measured claim"
    ),
    "routes agree to": (
        "the same pair restated in the row's measured half, where the agreement figure is the "
        "claim and the count of routes is only the sentence's subject"
    ),
    "and nothing second-order in": (
        "the two axes a missing mixed partial would span. QuantLib stops at first order in each of "
        "them, so this is a statement about an oracle's absence, which no producer counts"
    ),
    "vanna share no": (
        "the pair of difference routes the closed-form identity is checked against -- a "
        "property of the derivation recorded in the phase report that made it, not of this tree"
    ),
}


def test_every_countable_claim_in_the_readme_and_reproducibility_is_owned_or_declared() -> None:
    """Every `<number> <countable noun>` the inventoried documents print answers for itself.

    The name still says README and reproducibility because that is the pair Phase 29 brought in, and
    the dated records that cite it -- the `v1.8.0` note, the Phase 29 report, `docs/limitations.md`
    -- are records. The corpus is `_MARKDOWN_INVENTORY`, which Phase 35 grew to four documents and
    Phase 41 opted three of into the spelled reader; the report has its own sibling guard.
    """
    frozen = _frozen_artifact_paths()
    assert frozen, "the evidence manifest lists no artifacts, so a citation could not be matched"
    keys = _suite_key_artifacts(frozen)
    assert keys, "no suite member's artifact is frozen, so a table row could not cite one"

    documents = {name: _markdown_inventory_text(name) for name in _MARKDOWN_INVENTORY}
    for name, (masked, flat) in documents.items():
        assert len(masked) == len(flat), f"{name}: the inventory lost its offset alignment"

    assert set(_SPELLED_DOCUMENTS) <= set(_MARKDOWN_INVENTORY), (
        f"{sorted(set(_SPELLED_DOCUMENTS) - set(_MARKDOWN_INVENTORY))} reads spelled claims but is "
        "not in the inventoried corpus"
    )
    for name in _SPELLED_DOCUMENTS:
        flat = documents[name][1]
        digits = {match.group(0) for match in _extract_claims(flat)}
        only_spelled = [
            match.group(0)
            for match in _extract_claims(flat, spelled=True)
            if match.group(0) not in digits
        ]
        assert only_spelled, (
            f"{name} is listed as spelled-inventoried but the rule finds no claim there that the "
            "digit-only rule misses, so the listing exempts nothing"
        )

    for pattern, (owner, holder) in _MARKDOWN_OWNED.items():
        _pattern_is_owned_by(pattern, owner, holder)
    dead = [
        pattern
        for pattern in _MARKDOWN_OWNED
        if not any(re.search(pattern, flat) for _, flat in documents.values())
    ]
    assert not dead, f"owned patterns neither document states, so the list has accreted: {dead}"

    # The exemption list is shared by two documents here, where the report's is not, so presence is
    # a property of the set and load-bearing is a property of the verdicts: an anchor only has to be
    # in one of the files, but it has to excuse a claim in at least one of them.
    for anchor in _MARKDOWN_DECLARED:
        assert any(anchor in flat for _, flat in documents.values()), (
            f"the declared anchor {anchor!r} is in neither document: it is stale"
        )

    classified: dict[str, tuple[list, list, object]] = {}
    for name, (masked, flat) in documents.items():
        claims = _extract_claims(flat, spelled=name in _SPELLED_DOCUMENTS)
        assert claims, f"{name} yields no countable claims, so this guard proves nothing about it"

        owned: list[tuple[int, int]] = []
        for pattern in _MARKDOWN_OWNED:
            for hit in re.finditer(pattern, flat):
                for group in range(1, (hit.lastindex or 0) + 1):
                    owned.append(hit.span(group))

        def classify(
            match: re.Match[str],
            *,
            skip_anchor: str | None = None,
            flat: str = flat,
            masked: str = masked,
            owned: list[tuple[int, int]] = owned,
        ) -> str:
            at = match.start(1)
            if any(lo <= at < hi for lo, hi in owned):
                return "owned"
            anchors = [a for a in _MARKDOWN_DECLARED if a != skip_anchor]
            if _is_declared(flat, at, anchors):
                return "declared"
            low, high = _markdown_claim_window(masked, at)
            return (
                "cited"
                if _cites_frozen_artifact_markdown(flat[low:high], frozen, keys)
                else "unowned"
            )

        verdicts = [classify(match) for match in claims]
        unowned = [
            (
                1 + masked.count("\n", 0, match.start(1)),
                match.group(0),
                " ".join(flat[: match.start(1)].split()[-70:]),
            )
            for match, verdict in zip(claims, verdicts, strict=True)
            if verdict == "unowned"
        ]
        assert not unowned, f"{name} makes countable claims nobody owns:\n" + "\n".join(
            f"  line {line}: {claim!r} near ...{context}" for line, claim, context in unowned
        )
        classified[name] = (claims, verdicts, classify)

    decorative = [
        anchor
        for anchor in _MARKDOWN_DECLARED
        if not any(
            verdict == "declared" and classify(match, skip_anchor=anchor) == "unowned"
            for claims, verdicts, classify in classified.values()
            for match, verdict in zip(claims, verdicts, strict=True)
        )
    ]
    assert not decorative, f"declared exemptions that exempt nothing: {decorative}"


# ---------------------------------------------------------------------------
# The declaration ledger (#101, Phase 54)
# ---------------------------------------------------------------------------


_DECLARATION_KINDS = ("artifact", "card", "record", "granularity", "none")

# The two kinds of witness a cited document can be, and the difference is what Phase 54's own audit
# paid for. A `card:` cites a measurement table that can disagree today; a `record:` cites the one
# narrative file where a superseded run's reading was first written, which nothing can re-measure.
# Filing a copy as a card is how `0.46 reading` and `1{,}000 steps` went wrong, so the tier is
# read off the path rather than off the author's confidence.
_MEASUREMENT_CORPUS: dict[str, str] = {
    "docs/model_cards/": (
        "each card states a run's configuration beside its measured error, and #86 names these "
        "as the only record of probes no frozen artifact carries"
    ),
}
_NARRATIVE_RECORDS: dict[str, str] = {
    "docs/phase_reports/": (
        "the report of the phase that ran it, where a reading of a discarded tree is written once "
        "and never re-measured"
    ),
    "docs/release_notes_": (
        "the tag's own note, which is the origin of the suite and register sizes quoted as history"
    ),
}

# What the measurement corpus says back when a row is filed as having no producer. The firing set is
# *derived* and pinned here rather than trusted at the call site: a disclosure rule that quietly
# stops firing when the search widens is finding 89's empty-falsification failure.
_MEASUREMENT_DISCLOSURES: dict[tuple[str, str, str], str] = {
    (
        "paper/technical_report.tex",
        "1{,}000 steps is about 1.6 GB",
        "200{,}000 paths",
    ): "docs/model_cards/heston.md",
}

# What a `none:` is a none of. The vocabulary is closed and policed in both directions: an entry
# outside it is refused, and a category nobody uses is dead weight that the next author would reach
# for without reading it.
_DECLARATION_CATEGORIES = (
    "chosen-configuration",
    "convention-set",
    "derivation-route",
    "discarded-run",
    "external-oracle-absence",
    "fixture-composition",
    "heading-subject",
    "historical-gap",
    "layout-rule",
    "narrative-roadmap",
    "prose-idiom",
    "restatement-of-a-record",
    "scope-restatement",
    "sign-pair-quoted",
    "superseded-design",
)

# One row per (document, anchor, phrase) the shipped inventory exempts by declaration, and a verdict
# naming what the number is a statement about. Read the kinds as: `artifact:` a frozen field that
# holds this number, `document:` a sentence in another committed file that prints it, `granularity:`
# an enumeration whose members the tree declares at a different count than the sentence states,
# `none:` a category of reason why nothing in this tree could disagree. A fifth kind existed in
# Phase 54 -- `phantom:`, for a phrase that was the extractor's truncation rather than a quantity --
# and Phase 56's head-conditioned refusal repaired both instances, so the kind was deleted rather
# than left as a branch that can never be reached. The kind counts are not restated here:
# `_DECLARATION_READING` below is what publishes them, and it is derived from these rows.
_DECLARATION_LEDGER: dict[tuple[str, str, str], str] = {
    # ----------------------------------------------------------------- README.md
    # No entry: every README claim the shipped inventory reads is owned or cited, so it declares no
    # anchor of its own. The partition assert below is what would notice if that stopped being true.
    # ------------------------------------------------------- reproducibility (3)
    ("docs/reproducibility.md", "restated a freeze", "six releases"): (
        "none:historical-gap, the release gap finding 55 counted on the revision graph when it was "
        "written, which no committed file enumerates"
    ),
    ("docs/reproducibility.md", "12 artifacts reported VOLATILE", "12 artifacts"): (
        "none:discarded-run, the tally of a verification whose clone was thrown away. No artifact "
        "in the freeze carries a volatile flag"
    ),
    ("docs/reproducibility.md", "within the last one or", "two digits"): (
        "none:prose-idiom, agreement in the last place or two of a float reading"
    ),
    # ---------------------------------------------------- interview sheet (13)
    ("docs/interview_defense.md", "tests specified here", "two tests"): (
        "granularity:family=kupiec_pof_test,christoffersen_independence_test,"
        "christoffersen_conditional_coverage_test"
    ),
    ("docs/interview_defense.md", "on this machine, between the", "21,130,162 paths"): (
        "none:discarded-run, a rate from a desktop load state the tree does not record"
    ),
    ("docs/interview_defense.md", "memory-light; at the", "45,982,736 paths"): (
        "none:discarded-run, the reading of one commit's run on one machine"
    ),
    ("docs/interview_defense.md", "of the same loop", "20,000,000 terminal paths"): (
        "none:chosen-configuration, a workload sized to make the division legible"
    ),
    ("docs/interview_defense.md", "resolves to exactly", "one test"): (
        "none:discarded-run, what one `ctest -R` name matched at the run the answer describes"
    ),
    ("docs/interview_defense.md", "moved one mutation's anchor from", "341 python tests"): (
        "record:docs/release_notes_v1.4.0.md#341 Python tests"
    ),
    ("docs/interview_defense.md", "versions of the radius definition", "two versions"): (
        "none:superseded-design, the rejected definitions finding 46 records"
    ),
    ("docs/interview_defense.md", "`+0.15` are", "two columns"): (
        "none:sign-pair-quoted, the `-0.15` and `+0.15` the sentence itself names"
    ),
    ("docs/interview_defense.md", "let the long-dated book publish a", "0.15 cubic radius"): (
        "none:superseded-design, what a rejected reading of one column published. The artifact "
        "fields holding 0.15 belong to other books -- the long-dated book's shipped cubic "
        "radius is `books[1].radius_cubic` -- so naming any of them would attribute the "
        "number to a measurement this sentence does not make"
    ),
    ("docs/interview_defense.md", "tests at `v1.0.0`", "330 python tests"): (
        "record:docs/release_notes_v1.0.0.md#330 Python tests"
    ),
    ("docs/interview_defense.md", "corner gaps 1.819909 / 0.456807 /", "0.46 reading"): (
        "none:restatement-of-a-record, limitation 12's `~0.46` restated. `0.456807` beside it in "
        "the same cell is the corner gap, and the test asserts a normalised bound rather than "
        "publishing the third value, so nothing in the tree prints 0.46 as a measurement"
    ),
    ("docs/interview_defense.md", "the equality control is bit-identity over", "30 joint moves"): (
        "artifact:experiments/second_book_crossing_map/results/"
        "second_book_crossing_map.json#control.control_moves_compared"
    ),
    ("docs/interview_defense.md", "radius definitions were wrong", "two radius definitions"): (
        "none:superseded-design, the two rejected definitions of the radius finding 46 records "
        "before the shipped one; nothing publishes a count of discarded designs"
    ),
    # ---------------------------------------------------- validation matrix (6)
    ("docs/validation_matrix.md", "ways gets", "two rows"): (
        "none:layout-rule, the table's own convention for a component checked two ways"
    ),
    ("docs/validation_matrix.md", "Schwarz makes", "two vanna routes"): (
        "none:derivation-route, the pair of difference paths the identity is taken along"
    ),
    ("docs/validation_matrix.md", "routes agree to", "two vanna routes"): (
        "none:derivation-route, the same pair restated where the agreement figure is the claim"
    ),
    ("docs/validation_matrix.md", "A CRR lattice at", "50 steps"): (
        "card:docs/model_cards/crr_binomial.md#absolute at N = 50"
    ),
    ("docs/validation_matrix.md", "and nothing second-order in", "two factors"): (
        "none:external-oracle-absence, what the installed QuantLib does not expose. The one field "
        "candidate, `widening_factors`, counts how many factors widen the radius on this "
        "repository's own books, so it is not this sentence's producer"
    ),
    ("docs/validation_matrix.md", "vanna share no", "two routes"): (
        "none:derivation-route, the pair of routes a closed form is checked against"
    ),
    # ------------------------------------------------------- the report (24)
    ("paper/technical_report.tex", "310 pytest tests with no release tag", "190 ctest entries"): (
        "record:docs/phase_reports/phase-09-research-api.md#190 CTest entries"
    ),
    ("paper/technical_report.tex", "310 pytest tests with no release tag", "310 pytest tests"): (
        "record:docs/phase_reports/phase-09-research-api.md#310 pytest tests"
    ),
    ("paper/technical_report.tex", "at 200{,}000 paths over 250 steps", "200{,}000 paths"): (
        "card:docs/model_cards/heston.md#200k paths / 250 steps"
    ),
    ("paper/technical_report.tex", "at 200{,}000 paths over 250 steps", "250 steps"): (
        "card:docs/model_cards/heston.md#250 steps, inside sampling error"
    ),
    ("paper/technical_report.tex", "and variance value over", "20{,}000 paths"): (
        "card:docs/model_cards/heston.md#over 20 000 paths"
    ),
    (
        "paper/technical_report.tex",
        "combined standard errors for 20, 80 and 320 steps",
        "320 steps",
    ): ("card:docs/model_cards/heston.md#steps 20/80/320"),
    ("paper/technical_report.tex", "Convexity buys", "two orders"): (
        "none:prose-idiom, an order-of-magnitude reading of the table beside it"
    ),
    ("paper/technical_report.tex", "Monte Carlo stress VaR at", "400{,}000 paths"): (
        "card:docs/model_cards/scenario_stress_testing.md#at 400k paths"
    ),
    ("paper/technical_report.tex", "one volatility,", "one credit spread"): (
        "none:fixture-composition, one asset class of the synthetic ten-factor fixture, defined in "
        "the optimisation experiment's code and enumerated by nothing"
    ),
    ("paper/technical_report.tex", "holds only while", "one factor moves"): (
        "none:scope-restatement, the bound's assumption stated as a scope"
    ),
    ("paper/technical_report.tex", "The same bound when", "two factors"): (
        "none:heading-subject, the subject a section title names. The one field candidate, "
        "`widening_factors`, is the count of factors that widen one book's radius, not the "
        "number of factors the section moves together"
    ),
    ("paper/technical_report.tex", "Two checks say the added piece", "two checks"): (
        "none:narrative-roadmap, the paragraph announcing the two arguments it then makes"
    ),
    ("paper/technical_report.tex", "over 30 joint moves", "30 joint moves"): (
        "artifact:experiments/second_book_crossing_map/results/"
        "second_book_crossing_map.json#control.control_moves_compared"
    ),
    ("paper/technical_report.tex", "agreement at the precision floor means", "two sides"): (
        "none:prose-idiom, an equivalence stated as a count of the sides of one identity"
    ),
    ("paper/technical_report.tex", "comparisons by roughly", "seven orders"): (
        "record:docs/phase_reports/phase-06-portfolio-optimisation.md#"
        "seven and a half orders of magnitude"
    ),
    ("paper/technical_report.tex", "16 later cases had never", "16 later cases"): (
        "record:docs/phase_reports/phase-05-market-risk.md#16 later cases had never executed"
    ),
    ("paper/technical_report.tex", "exposed 6 failing cases", "6 failing cases"): (
        "record:docs/phase_reports/phase-05-market-risk.md#exposed 6 failing cases and 11"
    ),
    ("paper/technical_report.tex", "exposed 6 failing cases", "11 failing assertions"): (
        "record:docs/phase_reports/phase-05-market-risk.md#11 failing assertions"
    ),
    ("paper/technical_report.tex", "1{,}000 steps is about 1.6 GB", "200{,}000 paths"): (
        "none:chosen-configuration, one corner of a memory sizing the report labels an estimate. "
        "Three benchmark fields hold 200000, and `docs/model_cards/heston.md` prints `200k paths` "
        "for the xi=0 collapse run -- the same digits over two different measurements, and this "
        "sentence is arithmetic about a path matrix nobody priced"
    ),
    ("paper/technical_report.tex", "1{,}000 steps is about 1.6 GB", "1{,}000 steps"): (
        "none:chosen-configuration, the other corner of the same sizing the anchor already calls a "
        "hypothetical. `docs/phase_reports/phase-04-path-dependent-heston.md` does the same "
        "arithmetic, which is a restatement of it rather than a measurement of it"
    ),
    (
        "paper/technical_report.tex",
        "convention bridge rather than derived, because the",
        "two definitions",
    ): (
        "none:convention-set, the two written conventions of the EWMA recursion -- centred at zero "
        "and centred at the target -- whose disagreement item 39 records. No producer enumerates "
        "a convention, and the shrinkage intensity beside it is the claim the paragraph owns"
    ),
    ("paper/technical_report.tex", "steepener; credit is", "one spread"): (
        "none:restatement-of-a-record, the register's own wording for limitation 46 paraphrased "
        "into a numeral; the entry there says `a single`, and no producer counts what it names"
    ),
    (
        "paper/technical_report.tex",
        "macOS-committed artifact in the last digits of",
        "eight float fields",
    ): (
        "none:discarded-run, the field count of one cross-platform re-run that no artifact records"
    ),
    ("paper/technical_report.tex", "31 CTest entries", "31 ctest entries"): (
        "record:docs/phase_reports/phase-01-clean-clone-run.md#100% tests passed out of 31"
    ),
    ("paper/technical_report.tex", "31 CTest entries", "41 pytest tests"): (
        "record:docs/phase_reports/phase-01-engineering-foundation.md#41 passed in 0.43 s"
    ),
}


# The reading this phase publishes, pinned so that a row changing kind is a decision rather than a
# quiet edit. It is derived from the rows above and compared against them below: 21 of the 46
# numbers the inventory exempts now have something in this tree to disagree with them, and 24 do
# not. `docs/phase_reports/phase-54-*.md` §5 quotes the same five numbers from this dictionary.
_DECLARATION_READING: dict[str, int] = {
    "artifact": 2,
    "card": 6,
    "record": 10,
    "granularity": 1,
    "none": 28,
}


def _claim_token_value(token: str) -> float:
    """`200{,}000`, `1,000`, `0.46` and `seven` as one number."""
    plain = token.replace("{,}", "").replace(",", "")
    try:
        return float(plain)
    except ValueError:
        return float(_as_int(token))


def _number_spellings(token: str) -> tuple[str, ...]:
    """Every way this repository's own documents print the number a claim states.

    A model card writes `200k paths`, `docs/limitations.md` writes `20 000 paths` and the report
    writes `200{,}000 paths` for three different runs those numbers describe. The ledger has to read
    all three, because a producer that disagrees in spelling is still a producer, and one the guard
    cannot read is filed as having none.
    """
    value = _claim_token_value(token)
    spellings: list[str] = []
    plain = token.replace("{,}", "").replace(",", "")
    if not plain.replace(".", "").isdigit():
        spellings.append(token.lower())
    if value.is_integer():
        number = int(value)
        spellings += [str(number), f"{number:,}", f"{number:,}".replace(",", " ")]
        if number % 1_000 == 0:
            spellings.append(f"{number // 1_000}k")
        if number % 1_000_000 == 0:
            spellings.append(f"{number // 1_000_000}M")
    else:
        spellings.append(str(value))
    return tuple(spellings)


def _number_is_printed(text: str, token: str) -> bool:
    for spelling in _number_spellings(token):
        if re.search(rf"(?<![\d.]){re.escape(spelling)}(?![\d])", text):
            return True
    return False


def _declared_pairs() -> dict[tuple[str, str, str], str]:
    """Every claim the inventory exempts by declaration, keyed by (document, anchor, phrase).

    Derived from the shipped classification rather than listed: owned patterns are skipped, then a
    claim within `_DECLARE_RADIUS` of a declaration anchor is a pair. A sentence reworded so an
    anchor stops reaching its claim, or a document that starts printing one, changes this set and
    the ledger has to be told.
    """
    tables: dict[str, dict[str, str]] = {
        **dict.fromkeys(_MARKDOWN_INVENTORY, _MARKDOWN_DECLARED),
        "paper/technical_report.tex": _REPORT_DECLARED,
    }
    owned_tables: dict[str, tuple[str, ...]] = {
        **{name: tuple(_MARKDOWN_OWNED) for name in _MARKDOWN_INVENTORY},
        "paper/technical_report.tex": tuple(_REPORT_OWNED),
    }
    pairs: dict[tuple[str, str, str], str] = {}
    for document, declared in tables.items():
        if document in _MARKDOWN_INVENTORY:
            flat = _markdown_inventory_text(document)[1]
        else:
            flat = _tex_inventory_text()[1]
        spans: list[tuple[int, int]] = []
        for pattern in owned_tables[document]:
            for found in re.finditer(pattern, flat):
                for group in range(1, (found.lastindex or 0) + 1):
                    spans.append(found.span(group))
        for match in _extract_claims(flat, spelled=True):
            at = match.start(1)
            if any(lo <= at < hi for lo, hi in spans):
                continue
            if not [anchor for anchor in declared if _is_declared(flat, at, [anchor])]:
                continue
            for anchor in declared:
                if not _is_declared(flat, at, [anchor]):
                    continue
                pairs.setdefault((document, anchor, match.group(0).strip().lower()), match.group(1))
    return pairs


def _declared_core_surface() -> set[str]:
    """The names the typed stubs of the extension declare, read as a syntax tree."""
    names: set[str] = set()
    for stub in sorted((REPO_ROOT / "python" / "quantrisk").glob("*.pyi")):
        for node in ast.parse(stub.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.AnnAssign | ast.FunctionDef | ast.ClassDef):
                target = getattr(node, "target", node)
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def _artifact_numeric_fields(artifact: Path) -> dict[str, float]:
    """Every number in one frozen artifact, keyed by its dotted path."""
    found: dict[str, float] = {}

    def walk(node: Any, prefix: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f"{prefix}.{key}" if prefix else str(key))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{prefix}[{index}]")
        elif isinstance(node, int | float) and not isinstance(node, bool):
            found[prefix] = float(node)

    walk(json.loads(artifact.read_text(encoding="utf-8")), "")
    return found


def _artifact_field(artifact: str, field: str) -> float:
    data = json.loads((REPO_ROOT / artifact).read_text(encoding="utf-8"))
    node: Any = data
    walked: list[str] = []
    for key in field.split("."):
        walked.append(key)
        if not isinstance(node, dict) or key not in node:
            raise KeyError(f"{'.'.join(walked)}")
        node = node[key]
    if isinstance(node, bool) or not isinstance(node, int | float):
        raise TypeError(f"{'.'.join(walked)} is {type(node).__name__}, not a number")
    return float(node)


def _phrase_noun_words(phrase: str) -> set[str]:
    return {word.lower() for word in re.findall(r"[A-Za-z]{3,}", phrase)}


def _declaration_clause_break() -> re.Pattern[str]:
    return re.compile(r"[.;:|]| -- ")


def _clause_of(text: str, start: int, end: int) -> str:
    """The clause a number sits in, so a producer match is read as a sentence and not as a digit.

    The window is Phase 55's measurement: searching a whole file instead returns 21 to 51 matches
    for a spelled numeral -- `two lattices differ by a convention term` answering a claim about two
    columns -- and a search that broad is not evidence of anything.
    """
    break_re = _declaration_clause_break()
    lo = 0
    for found in break_re.finditer(text[:start]):
        lo = found.end()
    stop = break_re.search(text, end)
    return text[lo : stop.start() if stop else len(text)]


def _measurement_files() -> dict[str, str]:
    texts: dict[str, str] = {}
    for prefix in _MEASUREMENT_CORPUS:
        base = REPO_ROOT / prefix.rstrip("/")
        paths = sorted(base.rglob("*.md")) if base.is_dir() else []
        for path in paths:
            relative = str(path.relative_to(REPO_ROOT))
            texts[relative] = _folded_document(relative)
    assert texts, (
        "the declared measurement corpus holds no files, so nothing can be checked against it"
    )
    return texts


def _measurement_candidates(token: str, phrase: str) -> list[str]:
    """Corpus files printing this claim's number inside one clause of the noun it counts."""
    nouns = _phrase_noun_words(phrase)
    hits: set[str] = set()
    for relative, text in _measurement_files().items():
        for spelling in _number_spellings(token):
            for match in re.finditer(rf"(?<![\d.]){re.escape(spelling)}(?![\d])", text):
                clause = _clause_of(text, match.start(), match.end())
                if nouns & {word.lower() for word in re.findall(r"[A-Za-z]{3,}", clause)}:
                    hits.add(relative)
                    break
    return sorted(hits)


def _field_candidates(value: float, phrase: str) -> list[tuple[str, str]]:
    """Frozen-artifact numbers that equal this claim and name the noun the claim counts.

    Deliberately narrow. `2` is the value of hundreds of fields and a ledger that called any of them
    a producer would be certifying digits, not reading sentences -- which is the failure the whole
    census line of phases has been chasing. A candidate is a field whose *own path* shares a word
    with the phrase.
    """
    nouns = _phrase_noun_words(phrase)
    candidates: list[tuple[str, str]] = []
    for relative in sorted(_frozen_artifact_paths()):
        path = REPO_ROOT / relative
        if not relative.endswith(".json") or not path.is_file():
            continue
        for field, held in _artifact_numeric_fields(path).items():
            if held != value:
                continue
            if nouns & {word.lower() for word in re.findall(r"[A-Za-z]{3,}", field)}:
                candidates.append((relative, field))
    return candidates


def test_every_declared_number_names_a_producer_or_records_that_none_exists() -> None:
    """The exemption list stops being a judgement when each row has something to disagree with.

    #101 asked what a declared number is a statement *about*, and the honest answer for months was
    "a human read the sentence and judged it" -- the weaker of the inventory's two mechanisms, with
    the asymmetry registered as #86. This turns the 46 judgement calls into a ledger: each row names
    either a producer the guard re-reads (an artifact field, a sentence in another committed
    document, an enumeration of declared symbols) or a closed category of reason why nothing in this
    tree can disagree.
    """
    pairs = _declared_pairs()
    assert pairs, "no declared pair derives from the shipped inventory, so this guard is inert"
    assert set(pairs) == set(_DECLARATION_LEDGER), (
        "the ledger and the declarations disagree: "
        f"declared with no verdict {sorted(set(pairs) - set(_DECLARATION_LEDGER))}, "
        f"verdict for nothing declared {sorted(set(_DECLARATION_LEDGER) - set(pairs))}"
    )

    kinds: dict[str, int] = dict.fromkeys(_DECLARATION_KINDS, 0)
    categories: set[str] = set()
    for (document, anchor, phrase), verdict in sorted(_DECLARATION_LEDGER.items()):
        token = pairs[(document, anchor, phrase)]
        head, _, rest = verdict.partition(":")
        assert head in _DECLARATION_KINDS, f"{document} {phrase!r}: unknown kind {verdict!r}"
        kinds[head] += 1

        if head == "artifact":
            artifact, _, field = rest.partition("#")
            held = None
            try:
                held = _artifact_field(artifact, field)
            except (KeyError, TypeError) as error:
                raise AssertionError(
                    f"{document} {phrase!r} names {artifact}#{field}, which does not "
                    f"resolve: {error}"
                ) from None
            assert held == _claim_token_value(token), (
                f"{document} {phrase!r} declares {artifact}#{field}, which now holds {held} "
                f"rather than {token} -- the producer disagreed, so either the sentence or the "
                "ledger is stale"
            )

        elif head in ("card", "record"):
            source, _, quote = rest.partition("#")
            tiers = {
                "card": _MEASUREMENT_CORPUS,
                "record": _NARRATIVE_RECORDS,
            }[head]
            other = _MEASUREMENT_CORPUS if head == "record" else _NARRATIVE_RECORDS
            assert any(source.startswith(prefix) for prefix in tiers), (
                f"{document} {phrase!r} is filed `{head}:` against {source}, which that tier does "
                f"not cover. A cited source has to be classified before it can be believed"
            )
            assert not any(source.startswith(prefix) for prefix in other), (
                f"{document} {phrase!r} cites {source} under two tiers at once"
            )
            assert not any(
                source == inventoried
                for inventoried in (*_MARKDOWN_INVENTORY, "paper/technical_report.tex")
            ), (
                f"{document} {phrase!r} cites {source}, which is one of the documents this "
                "inventory reads claims out of -- a claim cannot witness itself"
            )
            assert (REPO_ROOT / source).is_file(), (
                f"{document} {phrase!r} cites {source}, which is not in the tree"
            )
            flat = _folded_document(source)
            assert quote.lower() in flat.lower(), (
                f"{document} {phrase!r} cites {source} for {quote!r}, which that document no "
                "longer prints: the producer moved and the sentence did not"
            )
            assert _number_is_printed(quote, token), (
                f"{document} {phrase!r} cites {source} for {quote!r}, and that quote does not "
                f"print {token}. A quote without the number is not a producer of it"
            )

        elif head == "granularity":
            grouping, _, listed = rest.partition("=")
            names = [name for name in listed.split(",") if name]
            surface = _declared_core_surface()
            missing = sorted(set(names) - surface)
            assert not missing, (
                f"{document} {phrase!r} enumerates {missing}, which the typed stubs do not declare"
            )
            assert len(names) != _claim_token_value(token), (
                f"{document} {phrase!r} lists {len(names)} members under {grouping!r}, which is "
                "not a granularity mismatch -- it is the count itself, so the row belongs to a "
                "kind that checks agreement rather than one that records the disagreement"
            )

        else:
            category, _, reason = rest.partition(", ")
            assert category in _DECLARATION_CATEGORIES, (
                f"{document} {phrase!r} files {category!r}, which is not in the closed vocabulary"
            )
            categories.add(category)
            candidates = _field_candidates(_claim_token_value(token), phrase)
            if len(candidates) == 1:
                artifact, field = candidates[0]
                name = max((key for key in field.split(".") if key.isidentifier()), key=len)
                assert name in reason, (
                    f"{document} {phrase!r} has exactly one field candidate, {artifact}#{field}, "
                    "and is filed as having none. The verdict has to say why that field is "
                    f"not its producer, naming it ({name!r}); a silent `none:` is the judgement "
                    "this ledger exists to replace"
                )
            corpus = _measurement_candidates(token, phrase)
            if len(corpus) == 1:
                key = (document, anchor, phrase)
                assert _MEASUREMENT_DISCLOSURES.get(key) == corpus[0], (
                    f"{document} {phrase!r} has exactly one measurement-corpus candidate, "
                    f"{corpus[0]}, and `_MEASUREMENT_DISCLOSURES` says "
                    f"{_MEASUREMENT_DISCLOSURES.get(key)!r}. The firing set is pinned because a "
                    "search that quietly stops matching is finding 89's empty falsification"
                )
                assert corpus[0] in reason, (
                    f"{document} {phrase!r} is filed as having no producer while "
                    f"{corpus[0]} prints the number beside the noun. Name the file and say why "
                    "that measurement is not this sentence's: compelling the attribution instead "
                    "would call a memory-sizing hypothetical a Heston run"
                )

    assert kinds == _DECLARATION_READING, (
        f"the ledger's reading moved: {kinds} against the published {_DECLARATION_READING}. A row "
        "that changes kind changes what this phase measured, so the numbers have to be retold "
        "together with the row"
    )
    assert categories == set(_DECLARATION_CATEGORIES), (
        f"categories the ledger does not use are dead vocabulary: "
        f"{sorted(set(_DECLARATION_CATEGORIES) - categories)}, "
        f"unrecorded: {sorted(categories - set(_DECLARATION_CATEGORIES))}"
    )
    cited = {
        verdict.partition(":")[2].partition("#")[0]
        for verdict in _DECLARATION_LEDGER.values()
        if verdict.startswith(("card:", "record:"))
    }
    for prefix in (_MEASUREMENT_CORPUS, _NARRATIVE_RECORDS):
        unused = sorted(
            key for key in prefix if not any(source.startswith(key) for source in cited)
        )
        assert not unused, (
            f"a declared witness tier covering nothing the ledger cites is a guess about the next "
            f"phase rather than a rule about this one: {unused}"
        )
    forced = {
        (document, anchor, phrase): _measurement_candidates(token, phrase)[0]
        for (document, anchor, phrase), token in pairs.items()
        if _DECLARATION_LEDGER[(document, anchor, phrase)].startswith("none:")
        and len(_measurement_candidates(token, phrase)) == 1
    }
    assert forced == _MEASUREMENT_DISCLOSURES, (
        f"the measurement corpus now says something different about the `none:` rows: derived "
        f"{sorted(forced.items())}, pinned {sorted(_MEASUREMENT_DISCLOSURES.items())}"
    )


def test_the_claim_extractor_reads_percentages_and_refuses_labels() -> None:
    """Every shape of the extractor was once only a comment, and a comment cannot fail.

    Phase 29 wrote the `#` and trailing-period exclusions into the rule and recorded why in the
    block above it; nothing asked whether they fire. That phase added three more shapes -- a `%`
    allowance, a dotted-token exclusion and a label filter -- and one deletion (`run` stays out of
    the noun list while `runs` is in it), so the rule had five judgements embedded in it and no
    reader. Each property below is two-sided on this repository's own documents: the rule must find
    what it is meant to find and refuse what it is meant to refuse, and the refusal has to be
    demonstrated by the looser rule finding something the shipped one does not.

    The spelled numeral is Phase 38's shape: a count written in words, which the guards
    have resolved
    through `SPELLED_NUMBERS` since Phase 22 while the extractor could not see it at all (#95).
    Property 5 reads it two-sided too, and pins that the widening is staged per document rather
    than switched on for the corpus in one diff nobody can review. The hyphen is Phase 40's (#100),
    which property 6 checks by handing the character back and naming the two phantoms that return.
    The closed-class modifier is Phase 50's, which property 8 checks the same two ways: the census
    named the first phantom in README.md, the same sweep over all five documents named the second in
    the matrix, and the class must fail member by member rather than word by word.
    """
    corpus = {
        "paper/technical_report.tex": _tex_inventory_text()[1],
        **{name: _markdown_inventory_text(name)[1] for name in _MARKDOWN_INVENTORY},
    }

    # 1. The label filter fires, and no word sits in its list without firing.
    assert _LABEL_WORDS, "the label list is empty, so property 1 below cannot fail"
    refused: list[tuple[str, str]] = []
    for word in _LABEL_WORDS:
        marker = re.compile(rf"(?:^|\W){word}\s*$", re.I)
        rows = [
            (name, match.group(0))
            for name, flat in corpus.items()
            for match in _REPORT_CLAIM.finditer(flat)
            if marker.search(flat[max(0, match.start(1) - 60) : match.start(1)])
        ]
        assert rows, f"`{word}` labels nothing in the inventoried documents; drop it from the list"
        refused += rows
    for name, text in refused:
        assert text not in {m.group(0) for m in _extract_claims(corpus[name])}, (
            f"the label filter did not refuse {text!r}, so property 1 checks nothing"
        )

    # 2. A percentage written beside its noun is a claim about that noun.
    assert r"\s*%?\s+" in _REPORT_CLAIM.pattern, "the `%` allowance is no longer in the rule"
    unpercent = re.compile(_REPORT_CLAIM.pattern.replace(r"\s*%?\s+", r"\s+"), re.I)
    percentages = [
        (name, match.group(0))
        for name, flat in corpus.items()
        for match in _REPORT_CLAIM.finditer(flat)
        if "%" in match.group(0)
    ]
    assert percentages, "no inventoried document states a percentage beside a countable noun"
    for name, text in percentages:
        assert not any(hit.group(0) == text for hit in unpercent.finditer(corpus[name])), (
            f"{text!r} was already a claim without the `%` allowance, so it proves nothing"
        )

    # 3. A number that begins inside a longer dotted token is a slice of it, not a quantity -- the
    #    shape that read `cvxpy 1.9.3 are oracles` as 9.3 oracles.
    def loosened(character: str) -> re.Pattern[str]:
        """The shipped rule with one excluded character handed back to it.

        Every character in the lookbehind is a claim that this corpus contains a shape it refuses,
        so the claim is checkable by removing that character and naming what comes back. The dash is
        sliced off rather than replaced: it sits at the end of the class, and replacing it by value
        would delete the range dash in `A-Z` too and test a rule nobody shipped.
        """
        if character == "-":
            kept = _CLAIM_EXCLUDE_CHARS[:-1]
        else:
            kept = _CLAIM_EXCLUDE_CHARS.replace(character, "")
        return re.compile(rf"(?<![{kept}])(" + _CLAIM_DIGITS + r")" + _CLAIM_TAIL, re.I)

    undotted = loosened(".")
    assert undotted.pattern != _REPORT_CLAIM.pattern, "the reconstruction did not loosen the rule"
    sliced = [
        (name, match.group(0))
        for name, flat in corpus.items()
        for match in undotted.finditer(flat)
        if match.group(0) not in {m.group(0) for m in _extract_claims(flat)}
        and not _is_labelled(flat, match.start(1))
    ]
    assert sliced, "the dotted-token exclusion removes nothing from this corpus, so it is untested"

    # 4. `runs` is a countable noun and `run` is a verb in this repository's own command blocks.
    assert "|runs|" in _REPORT_CLAIM.pattern, "the noun list no longer carries `runs` on its own"
    singular = re.compile(_REPORT_CLAIM.pattern.replace("|runs|", "|run|"), re.I)
    commands = [
        match.group(0)
        for flat in corpus.values()
        for match in singular.finditer(flat)
        if match.group(0) not in {m.group(0) for m in _extract_claims(flat)}
    ]
    assert commands, (
        "no `uv run` shape survives the singular noun, so the exclusion of `run` is unmeasured"
    )
    assert any(
        match.group(0).endswith("runs")
        for flat in corpus.values()
        for match in _extract_claims(flat)
    ), "the plural earns nothing either, so the noun list has accreted"

    # 5. A count written in words is the same claim as the same count in digits, and the rule that
    #    reads it was switched on document by document (#95). The markdown half of that rollout is
    #    complete as of Phase 42, so the pin went two ways: the set has to stay complete, and the
    #    report has to stay the one remaining step. Its state is read from the call's keywords with
    #    `ast`, because a search for `spelled=` in the file would find the four markdown call sites
    #    and report the report's absence as a presence -- finding 82's trap, in a different guise.
    assert set(_SPELLED_DOCUMENTS) == set(_MARKDOWN_INVENTORY), (
        "the spelled rollout regressed: the inventory no longer reads words in "
        f"{sorted(set(_MARKDOWN_INVENTORY) - set(_SPELLED_DOCUMENTS))}"
    )
    report = _guard_syntax("test_every_countable_claim_in_the_report_is_owned_or_declared")
    report_reads_spelled = any(
        keyword.arg == "spelled"
        for node in ast.walk(report)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
    )
    assert report_reads_spelled, (
        "the report's spelled reading is off, which would strand its spelled-only claims unread: "
        "#95's rollout finished with the report, and this pin keeps the last step from being "
        "quietly refactored away"
    )
    # The alternation is generated from the table, and that generation is what is load-bearing:
    # with one key missing, the sentence below stops being a claim of twenty-two at all. Before
    # #100 the narrowed rule read it as a claim about *two* of them; the hyphen exclusion now
    # refuses that, so the failure is a silent absence -- the same drift, worse to notice.
    without_a_key = "|".join(
        sorted((word for word in SPELLED_NUMBERS if word != "twenty-two"), key=len, reverse=True)
    )
    narrower = re.compile(
        _CLAIM_NUMBER_OR_WORD.replace(_SPELLED_WORDS, without_a_key) + _CLAIM_TAIL, re.I
    )
    assert narrower.pattern != _SPELLED_REPORT_CLAIM.pattern, "the reconstruction did not narrow"
    sentence = "the ratios of those twenty-two committed files are the honest measure"
    shipped = [match.group(1) for match in _SPELLED_REPORT_CLAIM.finditer(sentence)]
    missed = [match.group(1) for match in narrower.finditer(sentence)]
    assert shipped == ["twenty-two"], shipped
    assert missed == [], (
        f"removing one table key still reads {missed}, so the generation is no longer what "
        "makes the claim and this control certifies nothing"
    )
    for name in _SPELLED_DOCUMENTS:
        flat = corpus[name]
        digits = {match.group(0) for match in _REPORT_CLAIM.finditer(flat)}
        spelled = {match.group(0) for match in _SPELLED_REPORT_CLAIM.finditer(flat)}
        assert digits <= spelled, f"{name} loses a digit claim when the spelled rule reads it"
        gained = sorted(spelled - digits)
        assert gained, f"{name} gains nothing from the spelled rule, so the rule is untested here"
        for claim in gained:
            word = claim.split()[0].rstrip(".,;")
            assert word.lower() in SPELLED_NUMBERS, (
                f"{name}'s {claim!r} does not begin with a numeral the table resolves"
            )

    # 6. A hyphen is excluded, because `Level-1 identities` is one validation level and not a
    #    count of identities (#100). The phantoms the loosened rule finds are named, so a corpus
    #    that stops holding them reddens this rather than passing quietly -- and so does a real
    #    claim that moves beside one.
    dashed = loosened("-")
    assert dashed.pattern != _REPORT_CLAIM.pattern, "the hyphen is no longer in the excluded set"
    # The shipped rule refusing these is the load-bearing half, so it is asserted directly: a plant
    # that narrows the class then reddens by naming the exclusion it removed, not by a set mismatch.
    refused = ("1 identities", "1 % steps")
    assert not any(
        match.group(0) in refused
        for flat in corpus.values()
        for match in _REPORT_CLAIM.finditer(flat)
    ), f"the shipped rule already states {refused}, so the exclusion has gone"
    hyphened = {
        (name, match.group(0))
        for name, flat in corpus.items()
        for match in dashed.finditer(flat)
        if match.group(0) not in {m.group(0) for m in _extract_claims(flat)}
        and not _is_labelled(flat, match.start(1))
    }
    assert {text for _, text in hyphened} == {"1 identities", "1 % steps"}, (
        f"handing the hyphen back yields {sorted(hyphened)}, which is not the pair #100 "
        "measured: either the corpus no longer holds those phantoms or a real claim now sits "
        "after a hyphen"
    )

    # 7. The numeral table is generated, not typed, and that is what #97 needed: a ceiling that
    #    truncates silently. The compounds must exist past the old flat dict's limit, and the
    #    generation must be what makes them -- with one compound key withheld, the sentence below
    #    stops being a claim of twenty-seven at all, the same silence property 5 proved for the
    #    table the generation replaced.
    sentence = "the matrix has twenty-seven rows, and the index holds forty-four files"
    shipped = [match.group(1) for match in _SPELLED_REPORT_CLAIM.finditer(sentence)]
    assert shipped == ["twenty-seven", "forty-four"], shipped
    for withheld in ("twenty-seven", "forty-four"):
        without = "|".join(
            sorted((word for word in SPELLED_NUMBERS if word != withheld), key=len, reverse=True)
        )
        narrower = re.compile(
            _CLAIM_NUMBER_OR_WORD.replace(_SPELLED_WORDS, without) + _CLAIM_TAIL, re.I
        )
        assert narrower.pattern != _SPELLED_REPORT_CLAIM.pattern
        missed = [match.group(1) for match in narrower.finditer(sentence)]
        assert len(missed) == len(shipped) - 1 and withheld not in missed, (
            f"withholding {withheld!r} reads {missed}, so the compound is not the generation's "
            "product and this control certifies nothing"
        )
    assert _as_int("forty-four") == 44 and _as_int("ninety-nine") == 99, (
        "the table resolves a compound its reader cannot, so the ceiling moved for the rule but "
        "not for the guards"
    )

    # 8. The modifier slot refuses a closed-class word. A conjunction or preposition belongs to the
    #    clause around the number, not to the noun after it. The census named the first phantom of
    #    this shape in README.md and the sweep over the corpus named the second in the matrix, so
    #    the block is the class rather than those two words -- and every member has to be able to
    #    fail. Each word goes into the sentence that first showed the defect: the shipped rule must
    #    read no claim there and the reopened one must read one, which is what separates a class
    #    member from decoration. Then the corpus is measured. Reopening the slot gains exactly the
    #    two phantoms pinned below, and the words the corpus really classifies with stay readable --
    #    the property that makes borrowing `_CITATION_STOPWORDS` wrong rather than tidy, since that
    #    list carries `further` and "four further books" is a real count in the report.
    reopened_tail = _CLAIM_TAIL.replace(_MODIFIER_BLOCK, "")
    assert reopened_tail != _CLAIM_TAIL, "the block is not in the tail, so nothing can reopen it"
    frame = "the piece ratio spans 0.057 to 0.588 {} orders the outcome no better"
    reopened_digits = re.compile(_CLAIM_NUMBER + reopened_tail, re.I)
    for word in _CLOSED_CLASS_MODIFIERS:
        sentence = frame.format(word)
        assert not _extract_claims(sentence, spelled=True), (
            f"the rule still reads a claim through {word!r} in the modifier slot: {sentence!r}"
        )
        assert reopened_digits.search(sentence), (
            f"{word!r} never earned its place in the block: even the reopened rule finds no claim "
            "for it in this frame, so the member is decoration and the class is a guess"
        )
    assert "further" not in _CLOSED_CLASS_MODIFIERS and "over" not in _CLOSED_CLASS_MODIFIERS, (
        "the block took a word this corpus uses to classify a real count, which is what "
        "`_CITATION_STOPWORDS` would have done; `four further books` is a claim of four books"
    )

    reopened_spelled = re.compile(_CLAIM_NUMBER_OR_WORD + reopened_tail, re.I)
    gained: set[tuple[str, str]] = set()
    for name, flat in corpus.items():
        shipped = {match.group(0).strip().lower() for match in _extract_claims(flat, spelled=True)}
        for match in reopened_spelled.finditer(flat):
            if _is_labelled(flat, match.start(1)):
                continue
            text = match.group(0).strip().lower()
            if text not in shipped:
                gained.add((name, text))
    assert gained == {
        ("README.md", "0.588 and orders"),
        ("docs/validation_matrix.md", "10% between runs"),
    }, (
        f"reopening the modifier slot across the corpus gains {sorted(gained)}, which is not the "
        "pair the census measured: either a real claim now sits after a function word, or one of "
        "the two phantoms has been reworded out of the documents and this pin is stale"
    )

    modifier_slot = re.compile(
        _CLAIM_NUMBER_OR_WORD + r"\s*%?\s+([A-Za-z]+\.?\s+)?" + _REPORT_NOUNS + r"\b",
        re.I,
    )
    used_modifiers = {
        match.group(2).strip().rstrip(".").lower()
        for flat in corpus.values()
        for match in modifier_slot.finditer(flat)
        if match.group(2) and not _is_labelled(flat, match.start(1))
    }
    for classifier in ("rolling", "numbered", "coverage", "identity", "correctness", "further"):
        assert classifier in used_modifiers, (
            f"the corpus no longer classifies a counted noun with {classifier!r}, so the "
            "no-collateral-damage list above is scoring a corpus that has moved"
        )
    # Read the slot with the block left out, which is the only way to see the corpus's whole
    # modifier vocabulary: a reconstruction that carries the block reports an empty intersection by
    # definition and certifies nothing. What the intersection does say is the blast radius -- the
    # closed-class words a real sentence has tried in this slot, which is exactly the pair the
    # census and the sweep counted.
    assert used_modifiers & set(_CLOSED_CLASS_MODIFIERS) == {"and", "between"}, (
        f"the closed-class words this corpus has put in the modifier slot are "
        f"{sorted(used_modifiers & set(_CLOSED_CLASS_MODIFIERS))}, not the pair measured on "
        "2026-10-17: a third phantom has appeared, or a real count has started to lean on a "
        "function word and the block is deleting it"
    )

    # 9. The modifier slot reads two words, because that is where the corpus says what it
    #    counts (#104 then #105). In "meets it at 60 markets spread over the plane" the rule could
    #    take `markets` for the adjective and `spread` -- also a noun -- for the thing counted,
    #    filing a sentence about sixty markets as sixty spreads. #104 refused that by banning any
    #    counted noun from the slot; #105 showed the same ban eating `two radius definitions` and
    #    `3 path budgets`, where the second word is the head. The refusal reads two words now, and
    #    sits *inside* the optional group: a counted noun may modify unless the head is a word the
    #    corpus uses as a verb. Placement is load-bearing twice -- hoisted in front of the group the
    #    lookahead refuses the noun too (the first reconstruction lost 92 phrases, `160 runs` among
    #    them), and a head test before the group kills the whole tail at that position, which is how
    #    `60 markets` vanishes rather than `60 markets spread`. So the property is two-sided on both
    #    shapes: the shipped rule lands on the markets *and* on the compound heads, and each wrong
    #    construction has to be shown to delete or misplace a phrase.
    head_frame = "and meets it at 60 markets spread over the plane"
    landed = [m.group(0).strip().lower() for m in _extract_claims(head_frame, spelled=True)]
    assert landed == ["60 markets"], (
        f"the participle-head rule reads {landed} from {head_frame!r}; the sentence counts "
        "markets, so the answer must be the markets and not the spreads"
    )
    compound_frames = {
        "reading them one at a time gave two radius definitions as wrong": [
            "two radius definitions"
        ],
        "the sweep ran 40 seeds x 3 path budgets x 4 scenarios": ["3 path budgets", "4 scenarios"],
    }
    for frame, expected in compound_frames.items():
        read = [m.group(0).strip().lower() for m in _extract_claims(frame, spelled=True)]
        assert read == expected, (
            f"{frame!r} reads {read}, expected {expected}: a counted noun in the modifier slot "
            "has to be allowed when the head is not a known participle, or the compound head "
            "truncates again"
        )
    assert [
        match.group(0).strip().lower()
        for match in _extract_claims("over 582 rolling windows", spelled=True)
    ] == ["582 rolling windows"], "a classifier that is not a counted noun stopped classifying"

    # The corpus effect of the refusal is one phrase, named. Measured on 2026-10-17 with the
    # closed-class block in place in both rules, so what this compares is the head refusal alone.
    def rule_hits(rule: re.Pattern[str], flat: str) -> set[str]:
        """The distinct phrases *rule* prints in *flat*, label shapes removed -- `_extract_claims`
        with the pattern handed in, so every comparison below is against the same filter."""
        return {
            match.group(0).strip().lower()
            for match in rule.finditer(flat)
            if not _is_labelled(flat, match.start(1))
        }

    unrefused = re.compile(
        _CLAIM_NUMBER_OR_WORD
        + r"\s*%?\s+"
        + _MODIFIER_BLOCK
        + r"(?:[A-Za-z]+\.?\s+)?"
        + _REPORT_NOUNS
        + r"\b",
        re.I,
    )
    # Placement, measured rather than trusted: the same lookahead hoisted in front of the optional
    # group also refuses the noun, and that is how a fix for one phrase deletes ninety-two.
    hoisted = re.compile(
        _CLAIM_NUMBER_OR_WORD
        + r"\s*%?\s+"
        + _MODIFIER_BLOCK
        + r"(?!"
        + _REPORT_NOUNS
        + r"\s)(?:[A-Za-z]+\.?\s+)?"
        + _REPORT_NOUNS
        + r"\b",
        re.I,
    )
    shifted: set[tuple[str, str]] = set()
    hoisted_lost: set[tuple[str, str]] = set()
    for name, flat in corpus.items():
        shipped = rule_hits(_SPELLED_REPORT_CLAIM, flat)
        shifted |= {(name, text) for text in rule_hits(unrefused, flat) ^ shipped}
        hoisted_lost |= {(name, text) for text in shipped - rule_hits(hoisted, flat)}
    assert shifted == {
        ("paper/technical_report.tex", "60 markets spread"),
        ("paper/technical_report.tex", "60 markets"),
    }, (
        f"the head refusal moves {sorted(shifted)}, which is not the pair #104 and #105 measured: "
        "either a second noun-pair has started to collide, or the sentence that earns the rule has "
        "been reworded out of the report and the rule now refuses nothing real"
    )
    assert len(hoisted_lost) >= 10, (
        f"the hoisted placement loses {len(hoisted_lost)} phrases, not the destructive set "
        "measured on 2026-10-17, so this control no longer distinguishes the two constructions"
    )
    assert ("README.md", "160 runs") in hoisted_lost, (
        "the hoisted variant keeps `160 runs`, so it is no longer the wrong construction and this "
        "control proves nothing about placement"
    )
    assert ("paper/technical_report.tex", "60 markets") in hoisted_lost, (
        "the hoisted variant keeps the markets reading, so it differs from the shipped rule only "
        "on the spreads phrase and this control no longer shows that the placement is the mechanism"
    )


def _repository_release_tags() -> list[str]:
    """Every `vX.Y.Z` tag this clone carries, sorted."""
    listed = subprocess.run(
        ["git", "tag", "--list", "v*", "--sort=v:refname"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if listed.returncode != 0:
        raise RuntimeError(f"`git tag` failed: {listed.stderr[:200]}")
    return sorted(listed.stdout.split())


def test_the_report_lists_the_release_tags_the_repository_carries() -> None:
    r"""The report enumerated its own releases and nothing compared the enumeration with git.

    "Eight release tags exist, \code{v1.0.0} ... and \code{v1.7.0}" is a claim about the object
    store, and the sentence was written by a phase that had just made the eighth tag -- so it was
    true by luck and uncheckable by design. `git tag` is the producer; the report is the quotation;
    between Phase 21
    and this one no guard read either. The spelled count goes through the same producer, because the
    digits and the words are two spellings of one number and policing one spelling is how the stale
    twin survived in `docs/reproducibility.md` (finding 61).

    Like the performance band, this compares history rather than content, so a clone fetched without
    tags has none to compare and the guard says so instead of asserting nothing. That used to
    describe the runner: the pytest lane checked out at depth 1 until Phase 33 gave it `fetch-depth:
    0` with tags, which is what moved its summary from `429 passed, 8 skipped` to `432 passed, 5
    skipped` on an unchanged tree. The skip is left for a reader's own shallow clone. It also means
    the sentence about a release being made cannot be verified before the tag exists: the window in
    which the guard is red while the report names a tag that is not yet in the object store is a
    property of tagging, not a defect, and the phase record names it.
    """
    tags = _repository_release_tags()
    if len(tags) < 2:
        pytest.skip(
            f"this clone carries {len(tags)} release tag(s) (a clone fetched without tags "
            "carries none), so the enumeration cannot be compared; recompute with "
            "`git tag --list 'v*' --sort=v:refname`"
        )

    report = (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    flat = " ".join(report.split())
    start = flat.find("release tags exist,")
    assert start >= 0, "the report no longer enumerates its release tags in its own words"
    end = flat.find("each with the report", start)
    assert end > start, "the release-tag sentence no longer closes with its assets clause"
    sentence = flat[start:end]
    listed = re.findall(r"\\code\{(v\d+\.\d+\.\d+)\}", sentence)
    assert listed == tags, f"the report enumerates {listed} while the object store carries {tags}"

    # The count word sits immediately before the enumeration, so it is read out of the run-in to the
    # sentence rather than out of the sentence itself.
    spelled = re.search(r"(\w+)\s+release tags exist", flat[max(0, start - 60) : end])
    assert spelled, "the count word in the release-tag sentence is unreadable"
    assert _as_int(spelled.group(1)) == len(tags), (
        f"the report says {spelled.group(1)!r} release tags and lists {len(listed)}; "
        f"the repository carries {len(tags)}"
    )


def _report_builder() -> Any:
    """The build tool as a module, so the guard reads the same parser the producer uses.

    Imported as the package module it is. The path load this replaces needed the module registered
    in `sys.modules` before `exec_module` or its `@dataclass` died inside `dataclasses._is_type`;
    an import does that work itself, which is why the hack disappears with the path.
    """
    return importlib.import_module("tools.build_report")


def test_the_committed_report_pdf_is_bound_to_the_sources_that_rendered_it() -> None:
    r"""`docs/limitations.md` #90, closed: the render now has to name the bytes that made it.

    The report exists twice -- as `paper/technical_report.tex`, which every numeric guard
    reads, and as `paper/technical_report.pdf`, which is what a reader opens and what a
    release attaches. Nothing re-derived the second from the first, so a phase could edit
    the tex, commit the old PDF, and ship a document quoting the superseded figure while the
    whole lane stayed green. It did: `v1.7.0`'s attached PDF restated a freeze six releases
    old (finding 55), and the tree's own PDF lagged an offline test count the tex had
    already corrected (Phase 24 §8). Both were found by a human running `pdftotext`.

    The binding is `paper/technical_report.build.json`, written by
    `tools/build_report.py`. It records the digest of every source the render consumes,
    plus the digest of the bytes now in the tree. A reproduction is impossible and is not
    claimed: pdfTeX stamps the creation date, so two builds of an unchanged source differ
    (`e72fcfc5…` then `ac7736aa…`, measured 2026-10-09) while the text they typeset is
    identical. So this guard asks the weaker, answerable question -- is the record still
    true of the tree? -- and the moment any input moves without a rebuild, it is not.

    The input set is *parsed* from the document rather than listed, because the report does
    not read only its own file: `\graphicspath{{../}}` plus
    `\includegraphics{experiments/…}` means a suite re-run that redraws one figure makes the
    committed PDF stale, and a hand-maintained list would itself go stale -- the defect this
    closes. The bundle is then cross-checked against a second, cruder count of the same
    statements in the tex, so a parser that silently stopped seeing the figures could not
    shrink the bundle to "the tex alone" and keep passing.
    """
    builder = _report_builder()
    sidecar = REPO_ROOT / "paper" / "technical_report.build.json"
    assert sidecar.is_file(), (
        f"{sidecar.relative_to(REPO_ROOT)} is missing; run `uv run python -m tools.build_report`"
    )
    record = json.loads(sidecar.read_text(encoding="utf-8"))

    assert record["command"] == "uv run python -m tools.build_report", (
        f"the record names {record['command']!r}, which is not this script's own command"
    )
    derived = builder.source_bundle()
    recorded = {entry["path"]: entry for entry in record["source_bundle"]}
    assert set(recorded) == {entry["path"] for entry in derived}, (
        f"the record lists {sorted(recorded)} sources while the document now reads "
        f"{[entry['path'] for entry in derived]}"
    )
    for entry in derived:
        path = REPO_ROOT / entry["path"]
        stated = recorded[entry["path"]]
        assert stated["sha256"] == entry["sha256"], (
            f"{entry['path']} hashes to {entry['sha256'][:12]} while the record, written when the "
            f"PDF was built, says {stated['sha256'][:12]}: the tree's render came from other bytes"
        )
        assert stated["bytes"] == entry["bytes"] == path.stat().st_size

    assert record["bundle_sha256"] == builder.bundle_digest(derived), (
        "the bundle digest in the record is not the digest of the sources the document reads now"
    )

    pdf = REPO_ROOT / "paper" / "technical_report.pdf"
    assert record["pdf_sha256"] == sha256_file(pdf), (
        "the record does not describe the PDF in the tree: either the render was replaced without "
        "rewriting the record, or the record was written for bytes that are no longer here"
    )
    assert record["pdf_bytes"] == pdf.stat().st_size

    kinds = {"tex": 0, "bib": 0, "image": 0}
    for entry in derived:
        if entry["path"].endswith(".tex"):
            kinds["tex"] += 1
        elif entry["path"].endswith(".bib"):
            kinds["bib"] += 1
        else:
            kinds["image"] += 1
    assert kinds["tex"] == 1 and kinds["bib"] >= 1 and kinds["image"] >= 1, (
        f"the parsed bundle is {kinds}; a render needs the tex, the bibliography and at least one "
        "at least one figure, so a bundle missing a kind means the parser stopped seeing it"
    )
    tex_text = (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    included = len(re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{", tex_text))
    assert included == kinds["image"], (
        f"the document contains {included} \\includegraphics statements and the bundle carries "
        f"{kinds['image']} images"
    )


def test_rebuilding_the_report_from_the_committed_source_typesets_the_same_text() -> None:
    r"""The record is one author's word; a second render is the check on it.

    `test_the_committed_report_pdf_is_bound_to_the_sources_that_rendered_it` can be
    satisfied by editing the record along with the tex, because both are files in the tree.
    This guard takes the committed sources, typesets them again in a scratch copy, and
    compares the *text* the two PDFs render. Text is the right comparator: pdfTeX's date
    stamp makes the bytes differ on every build, so a byte comparison would fail on an
    honest rebuild -- and the measured text digest of two builds of one unchanged source is
    identical (`c5f09b1a…`, 2026-10-09).

    It is also the guard that reproduces finding 55's *shape* rather than its mechanism: put
    the `v1.7.0` PDF back in the tree with a self-consistent record and the binding stays
    green, because the record is true of those bytes. Only the re-render notices that the
    document no longer says what the source says.

    Skipped where no TeX or poppler is installed, which includes CI -- an environment-blind
    guard, declared rather than quietly vacuous, in the same family as the band-history
    guard and the release-tag enumeration. Where it does run, it is by a wide margin the
    slowest test in the lane.
    """
    for tool in ("latexmk", "pdftotext"):
        if shutil.which(tool) is None:  # pragma: no cover - depends on the machine
            pytest.skip(f"{tool} is not installed, so the report cannot be re-typeset here")

    builder = _report_builder()
    committed_pdf = REPO_ROOT / "paper" / "technical_report.pdf"
    committed_text = subprocess.run(
        ["pdftotext", str(committed_pdf), "-"], capture_output=True, check=False
    )
    assert committed_text.returncode == 0, "pdftotext refused the committed PDF"
    assert committed_text.stdout, "the committed PDF extracted to nothing"

    with tempfile.TemporaryDirectory(prefix="quantrisk-report-rebuild-") as scratch:
        root = Path(scratch)
        for entry in builder.source_bundle():
            target = root / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO_ROOT / entry["path"], target)
        completed = subprocess.run(
            ["latexmk", "-pdf", "-g", "-interaction=nonstopmode", "technical_report.tex"],
            cwd=root / "paper",
            capture_output=True,
            text=True,
            check=False,
        )
        rebuilt = root / "paper" / "technical_report.pdf"
        assert completed.returncode == 0 and rebuilt.is_file(), (
            f"the committed source does not build: {completed.stdout[-800:]}"
        )
        rebuilt_text = subprocess.run(
            ["pdftotext", str(rebuilt), "-"], capture_output=True, check=False
        )
    assert rebuilt_text.stdout, "the rebuild produced an extractable-but-empty PDF"

    rendered = hashlib.sha256(rebuilt_text.stdout).hexdigest()
    shipped = hashlib.sha256(committed_text.stdout).hexdigest()
    assert rendered == shipped, (
        "re-typesetting the committed source yields text the PDF in the tree does not "
        "shipped render is not what this source says: rebuild with "
        "`uv run python -m tools.build_report`"
    )
    # Two truncated extractions would compare equal too, so the control is that the render says
    # something a reader of this document expects to find in it.
    assert b"release tags exist" in rebuilt_text.stdout, (
        "the re-rendered text lacks a sentence a whole document of this report is expected to hold"
    )


def test_the_version_string_the_project_declares_is_one_number_not_four() -> None:
    r"""Seven places spell this release's version; one pair was the only thing compared.

    `pyproject.toml`, `CMakeLists.txt`, `CITATION.cff` (twice, plus the URL of its
    release-notes page), `uv.lock`, `README.md`, `docs/interview_defense.md` and the compiled
    `quantrisk.version()` all carry `1.8.0`. The owner that existed --
    `test_python_package_version_matches_pyproject` in `tests/python/test_smoke.py` -- pairs the
    interpreter's build with the packaging file and nothing else, so a bump that forgot a site
    shipped silently. `CITATION.cff` is one of the four assets attached to every release: a
    citation naming the previous version would be downloadable, citable by a reader, and
    uncheckable by this repository. That is finding 55's mechanism -- one fact, several
    spellings, one spelling compared -- applied to the release's own metadata.

    Every site is read with a pattern that has to match, so a renamed or deleted field fails
    the guard instead of vacating it, and the document quotations are matched as phrases rather
    than as bare digits: `1.8.0` also occurs inside tag names and file paths, and a substring
    test would pass a sentence that never states the version. `date-released` is deliberately
    not asserted against anything -- the only producer of a release date is the release, and
    `docs/limitations.md` plus `docs/release_notes_v1.8.0.md` record that window instead of
    dressing the field up as verified.
    """
    version = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]

    cmake = re.search(
        r"project\(quantrisk\s+VERSION\s+(\d+\.\d+\.\d+)",
        (REPO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8"),
    )
    assert cmake, "CMakeLists.txt no longer declares a version where this guard reads it"

    citation = (REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8")
    cited = re.findall(r"^[ ]*version:[ ]*(\d+\.\d+\.\d+)[ ]*$", citation, re.M)
    assert len(cited) == 2, f"CITATION.cff states the version {len(cited)} times, expected 2"
    tag_url = re.search(r"releases/tag/(v\d+\.\d+\.\d+)", citation)
    assert tag_url, "CITATION.cff no longer carries a release-notes URL to compare"

    lock = re.search(
        r'name = "quantrisk"\nversion = "(\d+\.\d+\.\d+)"',
        (REPO_ROOT / "uv.lock").read_text(encoding="utf-8"),
    )
    assert lock, "uv.lock no longer pins quantrisk's own version where this guard reads it"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    defence = (REPO_ROOT / "docs" / "interview_defense.md").read_text(encoding="utf-8")

    assert version == cmake.group(1) == lock.group(1) == quantrisk.version(), (
        f"the version disagrees across its declarations: pyproject {version}, "
        f"cmake {cmake.group(1)}, lock {lock.group(1)}, compiled {quantrisk.version()}"
    )
    assert set(cited) == {version}, f"CITATION.cff states {cited} while the package is {version}"
    assert tag_url.group(1) == f"v{version}", (
        f"CITATION.cff points its release-notes URL at {tag_url.group(1)}, "
        f"not the tag this version's release makes"
    )
    assert f"quantrisk.version()  # '{version}'" in readme, (
        f"README's 30-second example does not print version() for {version}"
    )
    assert f"`quantrisk` {version}, released as the tag `v{version}`" in defence, (
        f"the state line of docs/interview_defense.md does not name version {version}"
    )


def test_the_state_line_of_the_rehearsal_sheet_names_the_phases_the_repository_carries() -> None:
    """Phase 30 registered that this line had no owner; the report directory is the owner.

    `docs/interview_defense.md` opens by claiming "Phases 0-N shipped", and for nine phases
    nothing in the tree could disagree with it. It drifted three times -- `0-30` at the last
    release, `0-43` today, while fifty-eight phase reports sit on disk -- and each drift was
    caught by a human reading, which is the act this project has been replacing since Phase 14.

    The producer is the report directory, with one judgement written down: a release phase's
    report is named for the tag it cuts (`phase-30-v1.8.0.md`), and the sheet's upper bound is
    the last phase whose *content* shipped, not the release that carried it -- which is why
    `v1.8.0`'s own line read `0-29`. So release records are excluded by their file names, and
    the span the sheet prints for the release has to end at the same number.
    """
    release_named = re.compile(r"v\d+\.\d+\.\d+|release")
    shipped: list[int] = []
    for path in sorted((REPO_ROOT / "docs" / "phase_reports").glob("phase-*.md")):
        match = re.match(r"phase-(\d+)-(.+)\.md$", path.name)
        assert match, f"{path.name} is not `phase-<n>-<slug>.md`, so this guard cannot read it"
        if not release_named.search(match.group(2)):
            shipped.append(int(match.group(1)))
    assert shipped, "no phase report on disk is a content phase, so the bound would be vacuous"
    newest = max(shipped)

    text = _folded_document("docs/interview_defense.md")
    claim = re.search(r"Phases 0–(\d+) shipped", text)
    assert claim, "the sheet no longer states a shipped-phase range with this dash"
    bound = int(claim.group(1))
    assert bound == newest, (
        f"docs/interview_defense.md claims Phases 0-{bound} shipped while the newest content "
        f"phase report is phase-{newest}-*"
    )
    span = re.search(r"the release that carries Phases \d+–(\d+)\*\*", text)
    assert span, "the sheet no longer names the phase span the release carries"
    assert int(span.group(1)) == newest, (
        f"the sheet's release span ends at {span.group(1)} while the newest content phase "
        f"is {newest}"
    )


def _band_edges() -> set[float]:
    return {value for pair in SPEEDUP_BANDS.values() for value in pair}


def _speed_band_printers(paths: list[Path]) -> dict[str, set[tuple[float, float]]]:
    """Which of these documents print a pair that shares an edge with a policed speedup band.

    The predicate is edge-based, not pair-based, on purpose: a document whose band has *drifted*
    (`0.42×`–`0.52×`) still shares an edge with the policed pair, and it is exactly such a document
    that a name-list guard loses track of.
    """
    edges = _band_edges()
    printers: dict[str, set[tuple[float, float]]] = {}
    for path in paths:
        found = _band_pairs(path.read_text(encoding="utf-8"))
        sharing = {pair for pair in found if pair[0] in edges or pair[1] in edges}
        if sharing:
            printers[str(path.relative_to(REPO_ROOT))] = sharing
    return printers


def _candidate_band_documents() -> list[Path]:
    """Every tracked document that could hold a living band claim.

    That is the README, the technical report and `docs/**.md` -- all of it. Enumerated from the tree
    rather than listed, because the whole point of the census is that a document nobody thought to
    list is where the stale spread lived. Nothing is exempted by path any more: the two families
    that used to be (`docs/phase_reports/`, `docs/release_bodies/`) are named file by file in the
    two dated lists, so a new report that prints a band has to be looked at rather than waved
    through by the directory it happens to sit in.
    """
    files = [REPO_ROOT / "README.md", REPO_ROOT / "paper" / "technical_report.tex"]
    files += sorted((REPO_ROOT / "docs").rglob("*.md"))
    return [path for path in files if path.is_file()]


def test_every_document_that_prints_a_speedup_band_is_policed_or_declared_dated() -> None:
    r"""A hand-maintained list of policed documents does not notice what it omits.

    `RANGE_DOCUMENTS` is a literal, so a document printing a stale spread today is simply absent
    from it and no gate reads the sentence. Writing `v1.8.0` made that concrete: the list has to be
    edited at the one moment nobody is looking at it, which is why Phase 30 registered it as debt
    and Phase 32 went looking. Measured with this guard's own predicate, over the 38 documents the
    census reads, 16 state a spread sharing an edge with a policed band -- and four of those sixteen
    were wrong in two different ways, which is why the rule has two halves.

    Nothing owned two of them, and both turned out to be honest dated records:
    `docs/project_scope.md` quotes `0.42×`–`0.57×` inside the Phase 28 row of §9, which is what that
    phase's re-freeze moved the committed band to, and `docs/release_notes_v1.0.0.md` quotes
    `0.42×`–`0.48×` as the spread of the four dated runs behind that release. They are declared, not
    policed.

    Two more were owned by the membership test and red on it, because they speak in the present
    tense of a range the history had already widened. `paper/technical_report.tex` attributed
    `7.77×`–`8.70×`, "an `11.9%` spread", to "thirteen committed re-freezings" -- a prefix of the
    sample presented as the sample, in the document a reviewer opens; the tree holds twenty-two
    readings spanning `7.77×`–`10.31×` (32.6%). `docs/release_notes_v1.6.0.md` wrote that both
    ratios "remain inside the pinned history range". The report was corrected in place, being living
    prose; the release note received a dated amendment, being a record of its own tag.

    The rule is therefore two-sided, and its reach is `_band_pairs`: a spread counts when both of
    its edges carry the multiplication sign, or when a dash or a spoken lead joins two bare
    decimals. The second half is Phase 36's addition -- the report used to write "between
    $0.42\times$ and $0.51\times$", which the anchored form reads, and nothing in the tree wrote the
    band without its unit at all, which it now also reads. Measured: the loose shapes fire 44 times
    over 80 documents and none of those pairs is a policed band's, so this widening changes no
    verdict today; it closes the door a document could leave by deleting two characters, and the
    plant (`living-document-drops-the-multiplication-unit`) is what proves the new shape is not
    decoration. A declaration has to stay load-bearing in both of its kinds -- a dated record ever
    brought up to date stops qualifying as superseded and has to join the policed set, and a record
    exempted because it states *today's* band stops being exempt the moment the band moves. And the
    census shares `_band_pairs` with the membership test so the two cannot disagree about what a
    printed pair is.
    """
    printers = _speed_band_printers(_candidate_band_documents())
    assert printers, "no document prints a speedup band, so this census would prove nothing"

    declared = set(DATED_BAND_RECORDS) | set(TAGGED_BAND_RECORDS)
    unaccounted = sorted(set(printers) - set(RANGE_DOCUMENTS) - declared)
    assert not unaccounted, (
        "these documents state a speedup spread that nothing owns and nothing declares dated: "
        f"{unaccounted}; either add them to RANGE_DOCUMENTS with the spreads they claim, or "
        "declare them in DATED_BAND_RECORDS with the reason they are dated"
    )

    current = set(SPEEDUP_BANDS.values())
    for name, reason in DATED_BAND_RECORDS.items():
        assert reason.strip(), f"{name} is declared dated without a reason"
        assert name in printers, (
            f"{name} is declared as a dated band record but prints no speedup spread any more"
        )
        stale = {pair for pair in printers[name] if pair not in current}
        assert stale, (
            f"{name} is exempt as a dated record yet prints only the current band ({reason}); a "
            "living claim belongs in RANGE_DOCUMENTS"
        )

    # The other dated kind: a record whose band happens to be today's, so there is nothing stale to
    # hold the exemption up. Its exemption is therefore self-terminating -- the first re-freeze that
    # moves the band turns it into a superseded record, and this is the assertion that says so. A
    # A file cannot sit in both lists: one asks for a non-current pair and the other forbids it, so
    # an overlap would let a record choose whichever property it already satisfies.
    for name, reason in TAGGED_BAND_RECORDS.items():
        assert reason.strip(), f"{name} is declared as a record of today's band without a reason"
        assert name not in DATED_BAND_RECORDS, f"{name} is declared both superseded and current"
        assert name in printers, (
            f"{name} is declared as printing the current band but prints no speedup spread"
        )
        assert printers[name] <= current, (
            f"{name} prints {sorted(printers[name] - current)}, which is no longer the band "
            f"the tree carries ({reason}); move it to DATED_BAND_RECORDS with its revision"
        )


def test_the_release_date_the_citation_declares_is_the_tag_that_cut_it() -> None:
    r"""`date-released` was the last unowned field in a downloadable release asset.

    Phase 30 owned the version string and left this field alone on purpose: the only event that
    produces a release date is the release. That event has now happened nine times, and every
    annotated tag knows when it was cut, so the date the citation publishes is checkable against the
    release it names -- `v1.8.0` was tagged on 2026-10-09 and `CITATION.cff` says `2026-10-09`.

    The producer is the tag's *tagger* date, not the commit's author date. The commit date records
    when work was written; the tagger date records when the release was made, and the field claims
    the second. Reading the wrong one would certify a date the repository never released on.

    Two skips, both named rather than silent. A clone carrying no tags has nothing to compare
    against -- what a `--depth 1` clone looks like, and what the runner looked like until Phase 33
    gave the pytest lane its tags and history. And the current version's tag may not exist
    yet, because the tag is cut from the commit that carries this guard -- a release in progress is
    exactly when the field is being written, and no check may demand the future.
    """
    citation = (REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8")
    declared = re.search(r"^date-released:[ \t]*(\d{4}-\d{2}-\d{2})[ \t]*$", citation, re.M)
    assert declared, "CITATION.cff no longer states a date-released this guard can read"

    version = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    listed = subprocess.run(
        [
            "git",
            "for-each-ref",
            "--format=%(refname:lstrip=2) %(taggerdate:format:%Y-%m-%d)",
            "refs/tags",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert listed.returncode == 0, f"git could not list tags: {listed.stderr[:200]}"
    tagged = dict(line.split() for line in listed.stdout.splitlines() if line.strip())
    if not tagged:
        pytest.skip("this clone carries no tags, so no release date has a producer to compare")

    tag = f"v{version}"
    if tag not in tagged:
        pytest.skip(f"{tag} does not exist yet, so this release's date cannot be checked")

    assert declared.group(1) == tagged[tag], (
        f"CITATION.cff dates the release to {declared.group(1)} while {tag} was tagged on "
        f"{tagged[tag]}"
    )


RELEASE_NOTES = sorted((REPO_ROOT / "docs").glob("release_notes_v*.md"))
RELEASE_BODIES = REPO_ROOT / "docs" / "release_bodies"


def test_every_digest_a_release_note_cites_is_its_files_own() -> None:
    """A snapshot whose cited hash is not its own is worse than no snapshot at all.

    This phase wrote `b0a13681…` for the saved second-correction block -- the hash of the text
    before that file was saved with its trailing newline -- and only noticed because the file was
    hashed a second time on the way to the commit. The erratum rule makes those digests the entire
    reason a saved body counts as evidence: a reader restoring a release page from a snapshot whose
    number does not belong to it gets silence where they should get a mismatch.

    Pairing is by proximity rather than by one sentence shape, because the note cites some snapshots
    as "(`sha256 <hex>`)" right after the path and others as "bytes, sha256 `<hex>`". A path with no
    digest inside the window is a failure, so the list cannot accrete uncited files.

    Every release note is read, not one named file. The guard used to point at a hardcoded
    path, which meant the note the repository is writing *now* was outside it: the first snapshot
    attached to a future release would have been policed only if someone remembered to repoint the
    constant, and a forgotten repointing is invisible from inside a green lane. A snapshot cited by
    no note still fails, and one cited by several must satisfy each of them.
    """
    notes = {
        path.name: " ".join(path.read_text(encoding="utf-8").split()) for path in RELEASE_NOTES
    }
    assert notes, "no release notes exist, so this guard would prove nothing"
    paths = sorted(RELEASE_BODIES.glob("*.md"))
    assert paths, "no release-body snapshots exist, so this guard would prove nothing"
    for path in paths:
        cited = f"`docs/release_bodies/{path.name}`"
        naming = [name for name, text in notes.items() if cited in text]
        assert naming, f"{path.name} is named by no release note, so nothing pins its digest"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        for name in naming:
            at = notes[name].find(cited)
            window = notes[name][at : at + 240]
            found = re.search(r"(?:sha256 )?`?([0-9a-f]{64})`?", window)
            assert found, f"{path.name} is cited without a 64-hex digest within 240 characters"
            assert found.group(1) == digest, (
                f"{path.name} hashes to {digest} while {name} cites it as {found.group(1)}"
            )


# Every phrasing in which a living document states the oracle-free count. The older guard
# `test_the_documents_that_count_python_tests_count_the_ones_that_exist` compares each document's
# two figures with each other and with the environment it runs in, and the oracle-free half of
# that comparison has only ever been possible on the runner.
_OFFLINE_CLAIMS = {
    "docs/limitations.md": [r"collects (\d+) tests without it"],
    "docs/reproducibility.md": [r"collects (\d+) tests without it"],
    "docs/interview_defense.md": [
        r"collects (\d+) tests without",
        r"— (\d+) without them",
        r"python -m pytest -q\s+# (\d+) tests collected offline",
    ],
    "paper/technical_report.tex": [r"(\d+) collected without them"],
}


def _offline_probe() -> dict[str, Any]:
    """The measurement, taken by calling the tool's own function rather than parsing stdout."""
    return importlib.import_module("tools.measure_offline_collection").measure()


# The suites that gate at module level on a distribution the CI lane does not install. Declared here
# by name rather than counted, because V2-16's complaint was that a number cannot say which
# comparisons left the lane: four skips of a different set of modules is the same reading with a
# different meaning, and a fifth name is a comparison that started silently not running.
_ORACLE_GATED_SUITES = {
    "tests/python/test_covariance_vs_oracles.py",
    "tests/python/test_monte_carlo_vs_oracles.py",
    "tests/python/test_portfolio_optimisation_vs_oracles.py",
    "tests/python/test_pricing_vs_quantlib.py",
}


def test_the_offline_test_count_is_measurable_before_the_runner() -> None:
    """#63 forbade deriving the offline count, so this measures it instead of waiting.

    The pair of Python test counts has been checkable in only one of its two environments: the
    with-oracles half on any development machine, the oracle-free half on the CI lane that installs
    without the extra. That asymmetry produced findings 54(b) and 55(d) -- a phase adds tests, syncs
    the figure it can see, and learns the other from a red runner one push later.
    `tools/measure_offline_collection.py` is the second producer, so a document can be compared
    with an oracle-free measurement in the same command that reads the other one.

    Four assertions make `collected` mean the runner's number rather than this machine's: nothing
    may error during collection, the oracle-gated modules have to appear as skip records *by name*,
    their count has to be the declared set's size, and the blocked set has to be non-empty. Without
    them a probe that blocked nothing would report the with-oracles total and look green -- and a
    probe that blocked the wrong four would report the right number of skips and look greener still.
    """
    probe = _offline_probe()
    assert len(probe["blocked_imports"]) >= 4, probe
    assert probe["collection_errors"] == 0, (
        f"gated modules became collection errors, which is not the runner's shape: {probe['tail']}"
    )
    assert set(probe["skipped_modules"]) == _ORACLE_GATED_SUITES, (
        "the oracle-free run silenced a different set of comparisons than the one declared: "
        f"absent from the run {sorted(_ORACLE_GATED_SUITES - set(probe['skipped_modules']))}, "
        f"new to it {sorted(set(probe['skipped_modules']) - _ORACLE_GATED_SUITES)}"
    )
    assert probe["module_skips"] == len(_ORACLE_GATED_SUITES), probe

    # The note states the same figure in words, and #95's reader can now see it: a count written as
    # `four modules` was invisible to a digit-only inventory, so nothing compared it with the skip
    # records the probe collects.
    gated = re.search(r"is (\w+) modules that gate", _folded_document("docs/reproducibility.md"))
    assert gated, "docs/reproducibility.md no longer states how many modules gate at module level"
    assert _as_int(gated.group(1)) == probe["module_skips"], (
        f"the note says {gated.group(1)!r} modules gate on an oracle import; the probe collected "
        f"{probe['module_skips']} module-level skip records"
    )
    assert probe["collected"] is not None, probe["tail"]
    collected = int(probe["collected"])

    for name, patterns in _OFFLINE_CLAIMS.items():
        text = _folded_document(name)
        for pattern in patterns:
            found = re.findall(pattern, text)
            assert found, f"{name} no longer states the offline count as {pattern!r}"
            for value in found:
                assert int(value) == collected, (
                    f"{name} quotes {value} tests without the oracles; the probe collects "
                    f"{collected}"
                )


MANIFEST = REPO_ROOT / "evidence" / "manifest.json"

# The report's own sentence, in the order it writes it. `evidence/manifest.json`'s
# `totals` block is the producer of all seven of these numbers, so the comparison is between a
# document and the artifact it claims to describe -- not between two documents restating each other.
_MANIFEST_CLAIMS = (
    (r"(\d+) artifacts", ("artifacts",)),
    (r"([\d,]+) bytes", ("bytes",)),
    (r"(\d+) correctness\s+benchmarks", ("by_category", "correctness_benchmark")),
    (r"(\d+) performance benchmark", ("by_category", "performance_benchmark")),
    (r"(\d+) statistical experiment files", ("by_category", "statistical_experiment")),
    (r"(\d+) suite-aggregate files", ("by_category", "suite_aggregate")),
    (r"(\d+)\s+offline fixtures", ("by_category", "offline_fixture")),
)


def _tex_manifest_sentence(source: str) -> str:
    """The window of the report that states the manifest's size, or fail for its absence.

    Anchored on the sentence's own opening words rather than a line number, because the paragraph
    reflows whenever LaTeX re-breaks it.
    """
    start = source.find("The manifest is committed and verified:")
    assert start >= 0, "the report no longer states the manifest's size in its own words"
    window = source[start : start + 700].replace("{,}", ",")
    assert "offline fixtures" in window, "the report's manifest sentence has been cut short"
    return window


def test_the_report_states_the_manifest_the_freeze_produced() -> None:
    """`paper/technical_report.tex` restated the freeze as it was at `v1.1.0`, for six releases.

    69 artifacts, 6,208,835 bytes and 40 statistical experiment files are exactly
    `evidence/manifest.json`'s `totals` at the `v1.1.0` tag, and the same document's headline
    paragraph prints the current 94. One fact, two statements in one PDF, and the stale one survived
    `v1.2.0` through `v1.7.0` because no reader compared them -- which is what a count with no owner
    costs.
    """
    totals = json.loads(MANIFEST.read_text(encoding="utf-8"))["totals"]
    window = _tex_manifest_sentence(
        (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    )
    for pattern, key_path in _MANIFEST_CLAIMS:
        found = re.search(pattern, window)
        assert found, f"the report's manifest sentence no longer matches {pattern!r}"
        expected = totals
        for step in key_path:
            expected = expected[step]
        assert int(found.group(1).replace(",", "")) == expected, (
            f"the report says {found.group(1)} where the manifest totals say {expected} "
            f"for {'/'.join(key_path)}"
        )

    # The headline paragraph, two pages from the sentence above, states the same artifact count in
    # its own words. Finding 55(a) is what happens when only one of the two is compared:
    # shipped contradicting itself, with the stale copy six releases old.
    headline = re.search(
        r"the frozen manifest hashes (\d+) artifacts",
        (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8"),
    )
    assert headline, "the report's headline no longer states the manifest's artifact count"
    assert int(headline.group(1)) == totals["artifacts"], (
        f"the report's headline says {headline.group(1)} artifacts, the freeze "
        f"holds {totals['artifacts']}"
    )


FIFTH_ORDER_ARTIFACT = (
    REPO_ROOT
    / "experiments"
    / "fifth_order_crossing_map"
    / "results"
    / "fifth_order_crossing_map.json"
)


def _report_prose() -> str:
    """The report's text with LaTeX comments dropped and its escapes for `_` undone.

    Comments are dropped because the source carries commented-out prose no reader sees, and a
    guard that matches them can be satisfied by a paragraph that is not in the PDF.
    """
    source = (REPO_ROOT / "paper" / "technical_report.tex").read_text(encoding="utf-8")
    lines = [line for line in source.splitlines() if not line.lstrip().startswith("%")]
    return " ".join(lines).replace("\\_", "_")


def test_every_registered_experiment_is_named_in_the_report() -> None:
    """The report omitted the experiment that answered its own open question.

    Phase 20's paragraph in `paper/technical_report.tex` ended "the experiment that would use these
    terms was specified and then deliberately not run". Phase 21 ran it, published the answer, and
    left the sentence standing, because every guard over this document compares numbers and none of
    them asked whether the document still describes each member of the suite. An experiment that
    ran, is registered, and appears nowhere in the report is the same evidence hole as a number
    nobody owns.

    Keyed on the directory rather than the script path, because the report cites most members by
    their results file (`experiments/real_data_risk_study/results/...`), which the path form would
    miss while the directory form matches. Absorption 7 found the other half of that: the set was
    built from the suite members' `script` with a `startswith("experiments/")` filter, and once a
    task moves inside the package its script is `python/quantrisk/...` -- so each absorbed member
    had quietly left the denominator, and by the sixth one the guard checked 7 of 14 studies and
    could no longer see a report that dropped the other seven. The key is the registry's own
    artifact path now, and the token has no trailing slash, so all three spellings the report uses
    -- `experiments/<dir>/run.py`, `experiments/<dir>/results/...`, and the package's
    `python/quantrisk/experiments/<dir>` -- name the study to a guard that is looking for it.
    """
    prose = _report_prose()
    directories = {
        f"experiments/{Path(task.artifact).parts[1]}"
        for task in TASKS_BY_ID.values()
        if task.artifact.startswith("experiments/")
    }
    absent = sorted(directory for directory in directories if directory not in prose)
    assert not absent, f"the report never names these registered experiments: {absent}"


def test_the_report_states_the_order_five_headline_the_artifact_holds() -> None:
    """Each figure in the report's order-five paragraph is read from the field that produced it.

    The widening count, the unchanged count, how many books the quintic sits closest on, the two
    books that widened with their quartic and quintic radii, and the span of the order-five-to-four
    ratio are all re-derived here. A re-run that moves any of them reddens the document that quotes
    it, which is the only way a paragraph written from an artifact stays true to it.
    """
    payload = json.loads(FIFTH_ORDER_ARTIFACT.read_text(encoding="utf-8"))
    headline = payload["headline"]
    books = {book["label"]: book for book in payload["books"]}
    prose = _report_prose()

    widening = (
        f"widens the radius on {headline['books_widening_at_order_five']} of the "
        f"{headline['books_measured']}"
    )
    assert widening in prose, "the report no longer states the widening count as the artifact's"
    assert f"leaves {headline['books_unchanged_at_order_five']} unchanged" in prose, (
        "the report no longer states the unchanged count"
    )
    assert f"the closest of the three truncations on all {headline['books_measured']}" in prose, (
        "the report no longer states how many books the quintic sits closest on"
    )

    for label in ("published ladder", "deep out of the money"):
        book = books[label]
        claimed = f"from ${book['radius_quartic']:.2f}$ to ${book['radius_quintic']:.2f}$"
        assert claimed in prose, (
            f"the report does not state {label}'s quartic-to-quintic radius as {claimed!r} "
            f"(artifact: {book['radius_quartic']} -> {book['radius_quintic']})"
        )

    ratios = [entry["order_five_over_four_at_measure_column"] for entry in payload["fits"].values()]
    span = f"{min(ratios):.3f} to {max(ratios):.3f}"
    assert span in prose, f"the report does not state the ratio span the artifact gives ({span})"

    smallest = min(
        payload["fits"],
        key=lambda label: payload["fits"][label]["order_five_over_four_at_measure_column"],
    )
    widest = max(books, key=lambda label: books[label]["widening_factor_quintic"])
    assert smallest == widest, (
        f"the report's mechanism-free reading depends on the smallest ratio ({smallest}) being the "
        f"largest widening ({widest}); the paragraph has to be rewritten if that changes"
    )


SPEED_ARTIFACT = REPO_ROOT / "benchmarks/performance/results/monte_carlo_speed.json"


# The speed artifact's headline fields are volatile *by declaration* — `speedup_vs_pure_python`,
# `speedup_vs_numpy` and `results_seconds` sit in `VOLATILE_KEYS` — so the manifest reads any re-run
# of it as VOLATILE and certifies nothing about its ratios. Four documents nevertheless quote those
# ratios in the present tense, and that combination is where the digits went stale: the freeze
# behind v1.3.0 measured 7.909× while docs/validation_matrix.md described the same file as
# `8.0–8.4×`, and
# README.md quoted "45.5M vs 5.5M paths/s in the current artifact". A figure with no checker is a
# figure nobody reads, so the prose is required to carry what the artifact says.
def _speed_figures(payload: dict[str, Any]) -> dict[str, str]:
    """The artifact's own timing fields, formatted the way each document quotes them."""
    timing = payload["results_seconds"]

    def scientific(value: float) -> str:
        mantissa, exponent = format(value, ".2e").split("e")
        return f"{mantissa}e{int(exponent)}"

    figures = {
        "python_ratio": f"{payload['speedup_vs_pure_python']:.2f}",
        "numpy_ratio": f"{payload['speedup_vs_numpy']:.3f}",
        "generated_at": payload["generated_at_utc"],
    }
    for side in ("cpp", "python", "numpy"):
        row = timing[side]
        figures[f"mean_{side}"] = f"{row['mean_seconds']:.6f}"
        figures[f"std_{side}"] = scientific(row["std_seconds"])
        figures[f"std6_{side}"] = f"{row['std_seconds']:.6f}"
        figures[f"pps_{side}"] = format(round(row["paths_per_second_mean"]), ",")
        figures[f"tex_pps_{side}"] = format(round(row["paths_per_second_mean"]), ",").replace(
            ",", "{,}"
        )
        figures[f"mega_{side}"] = f"{row['paths_per_second_mean'] / 1e6:.1f}"
        figures[f"estimate_{side}"] = f"{payload['measured_prices'][side]:.5f}"
        figures[f"z_{side}"] = f"{payload['z_score_vs_analytic'][side]:+.3f}"
        figures[f"tex_z_{side}"] = f"${payload['z_score_vs_analytic'][side]:+.3f}$"
    return figures


PROSE_FIGURES = {
    "README.md": (
        # A claim, not a digit: the committed run is also the widest measurement the band has, so a
        # bare `8.88×` survives a tamper of the point figure because the band's own upper edge still
        # prints it. The 47-plant sweep found this by escaping -- the substitution landed, the bytes
        # changed, and the guard stayed green reading the other occurrence.
        "`{python_ratio}×` in the artifact now in the tree",
        "{numpy_ratio}×",
        "{mega_cpp}M vs {mega_python}M paths/s",
    ),
    "docs/interview_defense.md": (
        "{python_ratio}× on this machine",
        "{pps_cpp} paths/s",
        "{pps_python} paths/s",
        "{pps_numpy} paths/s",
        "{python_ratio}×",
        "{numpy_ratio}×",
        "{mean_cpp} s",
        "{mean_python} s",
        "{mean_numpy} s",
        "{std_cpp}",
        "{std_python}",
        "{std_numpy}",
    ),
    "paper/technical_report.tex": (
        "${python_ratio}\\times$",
        "${numpy_ratio}\\times$",
        "{generated_at}",
        "{mean_cpp} & {std6_cpp} & {tex_pps_cpp} & {estimate_cpp} & {tex_z_cpp}",
        "{mean_python} & {std6_python} & {tex_pps_python} & {estimate_python} & {tex_z_python}",
        "{mean_numpy} & {std6_numpy} & {tex_pps_numpy} & {estimate_numpy} & {tex_z_numpy}",
    ),
}

# The rehearsal sheet quotes the artifact's three rates in running prose, where a formatted
# substring proves only that the digits appear *somewhere* in the file. These phrases bind each
# number to the implementation named beside it, and the claim inventory reads exactly these
# patterns -- so `21,130,162 paths/s a loaded desktop has shown`, a superseded reading, cannot
# borrow the current value's ownership.
_RATE_PHRASES = {
    r"(\d[\d,]{5,}) paths/s in the C\+\+ core": "cpp",
    r"versus (\d[\d,]{5,}) paths/s in an equivalent pure-Python loop": "python",
    r"vectorised NumPy (\d[\d,]{5,}) paths/s": "numpy",
}

# Each policed document names the spreads it is required to state. `docs/findings.md` and
# `docs/portfolio_audit.md` make a NumPy-only claim and are not obliged to print the Python spread;
# everything else carries both. The census guard below stops this dict shrinking silently.
RANGE_DOCUMENTS: dict[str, tuple[str, ...]] = {
    "README.md": ("python", "numpy"),
    "docs/validation_matrix.md": ("python", "numpy"),
    "docs/interview_defense.md": ("python", "numpy"),
    "docs/reproducibility.md": ("python", "numpy"),
    "docs/limitations.md": ("python", "numpy"),
    "paper/technical_report.tex": ("python", "numpy"),
    "docs/findings.md": ("numpy",),
    "docs/portfolio_audit.md": ("numpy",),
    "docs/release_notes_v1.5.0.md": ("python", "numpy"),
    "docs/release_notes_v1.6.0.md": ("python", "numpy"),
    "docs/release_notes_v1.7.0.md": ("python", "numpy"),
    "docs/release_notes_v1.8.0.md": ("python", "numpy"),
}

# Dated records that print a superseded spread on purpose. Each reason has to be load-bearing: the
# census requires the file to still print a pair that is *not* the current band, so a record that is
# ever brought up to date stops qualifying as dated and must be policed like the others.
DATED_BAND_RECORDS: dict[str, str] = {
    "docs/release_notes_v1.4.0.md": (
        "scopes its span to `the thirteen committed measurements of that file`, a prefix of history"
    ),
    "docs/integrity_audit.md": "finding entries state the revision each audited",
    "docs/release_notes_v1.0.0.md": (
        "quotes the four dated runs behind `v1.0.0` and their spread, `0.42×`–`0.48×`"
    ),
    "docs/project_scope.md": (
        "§9 carries one row per phase, and the Phase 28 row's `0.42×`–`0.57×` is what that phase's "
        "re-freeze moved the committed band to"
    ),
    # Named file by file from Phase 36. These nine were exempted by path prefix -- the two families
    # `docs/phase_reports/` and `docs/release_bodies/` -- so the census never read them and a report
    # writing a band in the present tense was invisible. Each reason states the revision the file
    # records, and the guard requires it to still print a pair that is NOT today's band: a dated
    # record brought up to date stops qualifying here and joins the policed set instead.
    "docs/phase_reports/phase-14-verification-debt.md": (
        "records the run whose committed band was `7.77×`–`8.70×`, beside the `0.42×`–`0.51×` "
        "of its own date and the gap it found"
    ),
    "docs/phase_reports/phase-18-five-book-radius.md": (
        "the five-book phase's band reading, `7.77×`–`8.70×`, before two re-freezings widened it"
    ),
    "docs/phase_reports/phase-22-v1.7.0.md": (
        "states the band as `v1.7.0` shipped it, which is the revision this report is about"
    ),
    "docs/phase_reports/phase-28-sixth-book.md": (
        "records `7.77×`–`8.88×`, the band the sixth book's re-freeze produced before Phase 30"
    ),
    "docs/phase_reports/phase-32-band-census-and-release-date.md": (
        "quotes the superseded `0.42×`–`0.48×` and `7.77×`–`8.70×` as the bands the census "
        "it records found stale, and the raw `7.774`–`10.306` edges it chose to round"
    ),
    "docs/release_bodies/v1.7.0-body-before-2026-10-06.md": (
        "a superseded draft of the `v1.7.0` asset body, kept as the revision history of a "
        "published release note; its band predates the next re-freeze"
    ),
    "docs/release_bodies/v1.7.0-body-before-2026-10-07.md": (
        "the second superseded `v1.7.0` body draft, same reason; neither is the tagged asset"
    ),
    # The first document the renamed census caught was the phase that renamed it: this report
    # quotes the planted and the superseded bands while discussing the rule, so it prints a
    # spread. The honest disposition of a dated record printing a superseded spread is to be
    # declared -- not reworded until the guard stops seeing it.
    "docs/phase_reports/phase-36-band-census-without-its-unit.md": (
        "quotes planted and superseded spellings while describing the census that had to "
        "declare this file"
    ),
}

# Dated records that state TODAY's band, and are exempt from tracking it only while they do.
#
# These two are the release's own documents, written at the revision whose artifact produced the
# current band, so nothing in them is stale yet -- and the point of listing them is that the status
# is self-terminating: the moment the band moves, the guard below reports them as printing a pair
# that is no longer today's and they belong in `DATED_BAND_RECORDS`, with a reason naming the
# revision they record -- which is exactly how the two `v1.7.0` bodies got there.
TAGGED_BAND_RECORDS: dict[str, str] = {
    "docs/phase_reports/phase-59-v1.9.0.md": (
        "the release record quotes the band the committed history carried at the tag it cut, "
        "which is the reading this project refuses to refresh for tidiness"
    ),
    "docs/phase_reports/phase-30-v1.8.0.md": (
        "the release report for `v1.8.0`, whose re-freeze produced the band the tree carries now"
    ),
    "docs/release_bodies/v1.8.0-body-2026-10-09.md": (
        "the body of the published `v1.8.0` asset, which states the band as that release shipped it"
    ),
}

# The spread of the speed benchmark's two ratios over every committed measurement of the artifact —
# fourteen at the 1.5.0 freeze, recomputable with the command printed in docs/reproducibility.md.
# Both edges are the *rounded* min and max, which is what the history guard derives, so a raw value
# of 0.5104 belongs to the documented band edge 0.51 rather than falling outside it.
SPEEDUP_BANDS = {"python": (7.77, 10.31), "numpy": (0.42, 0.51)}

# The spread each band is printed with, in percent: (max - min) / min over the committed readings,
# to one decimal. Pinned for the same reason the bands are pinned: a guard that could only read
# the one revision a shallow clone carries would derive a zero-width spread. Phase 33 gives the
# runner a full clone, so this constant is compared with the history on CI too.
SPEEDUP_SPREADS = {"python": 32.6, "numpy": 20.8}

# The living documents that state those spreads, written in their own words. Each entry is compared
# as a block, band edges and all, so a document cannot keep the pair and quietly change the number
# beside it -- the half of `docs/limitations.md` #92 that this phase closes.
SPREAD_CLAIMS: dict[str, tuple[str, ...]] = {
    "docs/reproducibility.md": (
        "`{py_lo}×`–`{py_hi}×` against a pure Python loop ({py_spread}% spread)",
        "`{np_lo}×`–`{np_hi}×` against vectorised NumPy ({np_spread}% spread)",
    ),
    "docs/limitations.md": (
        "`{py_lo}×`–`{py_hi}×` ({py_spread}%) and `{np_lo}×`–`{np_hi}×` ({np_spread}%)",
    ),
    "docs/release_notes_v1.8.0.md": (
        "`{py_lo}×–{py_hi}×` / `{np_lo}×–{np_hi}×` ({py_spread}% and {np_spread}%)",
    ),
    "paper/technical_report.tex": (
        "${py_lo}\\times$--${py_hi}\\times$ --- a ${py_spread}\\%$ spread",
        "${np_lo}\\times$--${np_hi}\\times$, a ${np_spread}\\%$ spread",
    ),
}


def _spread_fields() -> dict[str, str]:
    """The pinned band and spread, rendered the way the documents write them."""
    (py_lo, py_hi), (np_lo, np_hi) = SPEEDUP_BANDS["python"], SPEEDUP_BANDS["numpy"]
    return {
        "py_lo": f"{py_lo:.2f}",
        "py_hi": f"{py_hi:.2f}",
        "np_lo": f"{np_lo:.2f}",
        "np_hi": f"{np_hi:.2f}",
        "py_spread": f"{SPEEDUP_SPREADS['python']:.1f}",
        "np_spread": f"{SPEEDUP_SPREADS['numpy']:.1f}",
    }


def _committed_speed_ratios() -> list[tuple[float, float]]:
    """The ratio of every version of the artifact in this repository's history."""
    relative = str(SPEED_ARTIFACT.relative_to(REPO_ROOT))
    history = subprocess.run(
        ["git", "log", "--format=%H", "--", relative],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if history.returncode != 0:
        raise RuntimeError(f"`git log` could not read {relative}: {history.stderr[:200]}")
    revisions = []
    for sha in history.stdout.split():
        shown = subprocess.run(
            ["git", "show", f"{sha}:{relative}"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if shown.returncode != 0:
            continue
        payload = json.loads(shown.stdout)
        revisions.append((payload["speedup_vs_pure_python"], payload["speedup_vs_numpy"]))
    return revisions


def _documented_ranges(text: str) -> set[tuple[float, float]]:
    """Every `low–high` decimal pair the document states, whatever it is a range of."""
    return {
        (float(low), float(high))
        for low, high in re.findall(r"(\d+\.\d+)[^\d\n]{1,4}(\d+\.\d+)", text)
    }


# A gap-wide detector would have to be trusted, and the census cannot trust one: the
# `(\d+\.\d+)[^\d\n]{1,16}?` form pairs any two decimals that happen to sit near each other, so a
# document reading "at 0.15 the residual is 0.42" would be reported as printing the band 0.15-0.42.
# Under a membership test that only ever asks for one specific pair that sloppiness was harmless;
# under a census that names the documents holding a stale spread it fabricates findings. So the
# shape is anchored twice: both numbers carry a multiplication sign, and the gap between them
# carries a range mark. `7.77×–10.31×` and `$7.77\times$--$10.31\times$` qualify, as does
# "between $0.42\times$ and $0.51\times$", which is how the report words two of its own bands. A
# neighbour pair like `8.378×` / `0.5656×` -- two readings of one run, not a spread -- does not.
_BAND_SHAPE = re.compile(
    r"(between|from)?[\s$]{0,4}(\d+\.\d+)[\s`'”‘\"]*(?:×|\\times)"
    r"([^\d\n]{0,16}?)(\d+\.\d+)[\s`'”‘\"]*(?:×|\\times)",
    re.IGNORECASE,
)

# The marks the corpus really uses between a band's two edges.
_RANGE_MARKS = ("–", "—", "--")

# Two unit-less spellings of the same claim, each with a gap the corpus cannot use by accident.
#
# `7.77–10.31` and "`0.42`–`0.51`": a dash between two decimals with nothing between them but
# quotation and spacing. `between 0.42 and 0.51`: the spoken form, which requires its lead word --
# because the corpus contains the counter-example twice. `10.31× and 0.495×` is two readings of one
# run, not a spread, and `docs/integrity_audit.md` records that an earlier gap-wide detector paired
# exactly those numbers; the audit's lesson is that a mark alone does not make a range. Neither
# shape allows a unit inside the gap: a band carrying `×` on both edges belongs to `_BAND_SHAPE`,
# which is stricter about what may sit between the two units.
#
# What this costs and what it buys is measured, not assumed: over the tree's 81 documents the united
# shape finds 68 decimal pairs and these two find 52 more. Three of the 52 share an edge with a
# policed band, and all three are in `docs/phase_reports/phase-36-…md` -- the report that wrote the
# rule, quoting the bands it had to discuss. So the first document the widened census caught was the
# phase's own, which is the cleanest available evidence that the shape reads rather than decorates:
# that file would have been invisible to the old rule, and it is now declared like every other dated
# record. The rest of the widening is latent -- a rule a document used to be able to leave by
# deleting two characters -- and its reachable red is a plant
# (`unlisted-document-states-a-band-without-its-unit`). The deferred cost is stated plainly: pairs
# like `(0.05, 0.15)` and `(1.07, 1.22)` sit unclaimed in dated records today and would read as band
# claims the day a radius edge joins `SPEEDUP_BANDS`.
_LOOSE_DASHED = re.compile(
    r"(?<![\d.])(\d+\.\d+)[\s`'\"”‘]*(?:[–—]|--)[\s`'\"”‘]*(\d+\.\d+)(?![\d.])"
)
_LOOSE_SPOKEN = re.compile(
    r"\b(?:between|from)\s+(\d+\.\d+)\s+(?:to|and)\s+(\d+\.\d+)",
    re.I,
)


def _band_pairs(text: str) -> set[tuple[float, float]]:
    """Every speedup spread the document states, with its unit or without one.

    Three shapes, one predicate each. The anchored form needs the multiplication unit on both edges;
    the two loose forms read a dash or a spoken lead between bare decimals. A pair only becomes a
    claim once the census's edge test recognises it, so a loose match between two unrelated decimals
    costs the census nothing.
    """
    pairs = {(float(low), float(high)) for low, high in _LOOSE_DASHED.findall(text)}
    pairs |= {(float(low), float(high)) for low, high in _LOOSE_SPOKEN.findall(text)}
    for lead, low, gap, high in _BAND_SHAPE.findall(text):
        marked = any(mark in gap for mark in _RANGE_MARKS)
        spoken = " and " in gap.lower() and (lead or "").lower() in ("between", "from")
        if marked or spoken:
            pairs.add((float(low), float(high)))
    return pairs


def test_documents_quote_the_performance_figures_the_artifact_actually_holds() -> None:
    """A ratio that regenerates on every run still has to match the file it claims to quote."""
    figures = _speed_figures(json.loads(SPEED_ARTIFACT.read_text(encoding="utf-8")))
    for name, claims in PROSE_FIGURES.items():
        text = _folded_document(name)
        for claim in claims:
            expected = claim.format(**figures)
            assert expected in text, (
                f"{name} does not carry {expected!r}, which is what "
                f"{SPEED_ARTIFACT.relative_to(REPO_ROOT)} measures"
            )

    sheet = _folded_document("docs/interview_defense.md")
    for pattern, side in _RATE_PHRASES.items():
        found = re.findall(pattern, sheet)
        assert found == [figures[f"pps_{side}"]], (
            f"the sheet's {pattern!r} carries {found} where the artifact measures "
            f"{figures[f'pps_{side}']} paths/s for {side}"
        )


def test_the_documented_speedup_ranges_contain_the_current_measurement() -> None:
    """The ranges are claims about a sample, and the current artifact has to be inside them.

    `SPEEDUP_BANDS` is written down rather than derived because a clone fetched with a depth limit
    sees one measurement: a guard that recomputes the band from history there demands
    that the documents quote `0.45-0.45`, which is how this release's first runner attempt went
    red -- on the runner, which checked out at depth 1 until Phase 33. The history is still checked,
    in the test below, wherever a clone carries it.
    """
    payload = json.loads(SPEED_ARTIFACT.read_text(encoding="utf-8"))
    current = {
        "python": payload["speedup_vs_pure_python"],
        "numpy": payload["speedup_vs_numpy"],
    }
    for kind, (low, high) in SPEEDUP_BANDS.items():
        # The band is the *rounded* envelope of the committed measurements, because that is what the
        # history test below derives it from. Containment has to be tested on the same rounding:
        # comparing raw values made a measurement of 0.5104 fail the band whose upper edge, 0.51, is
        # what that very measurement rounds to -- a guard able to reject the number it was built on.
        rounded = round(current[kind], 2)
        assert low <= rounded <= high, (
            f"the artifact measures {current[kind]:.3f}, which rounds to {rounded} and falls "
            f"outside the documented {low}-{high}; widen the band where the range is owned"
        )
    for name, required in RANGE_DOCUMENTS.items():
        documented = _band_pairs((REPO_ROOT / name).read_text(encoding="utf-8"))
        for kind in required:
            low, high = SPEEDUP_BANDS[kind]
            assert (low, high) in documented, (
                f"{name} states no `{low}-{high}` range for the {kind} speedup ratio"
            )


def test_the_documented_speedup_ranges_match_the_committed_history() -> None:
    """Where the clone carries history, the band above must equal its actual min and max."""
    revisions = _committed_speed_ratios()
    if len(revisions) < 2:
        pytest.skip(
            "this clone carries "
            f"{len(revisions)} revision of the artifact (a clone fetched with a depth limit "
            "carries one), so no spread can be derived; see the command in docs/reproducibility.md"
        )
    python = [pair[0] for pair in revisions]
    numpy = [pair[1] for pair in revisions]
    derived = {
        "python": (round(min(python), 2), round(max(python), 2)),
        "numpy": (round(min(numpy), 2), round(max(numpy), 2)),
    }
    assert derived == SPEEDUP_BANDS, (
        f"the {len(revisions)} committed measurements span {derived}, but the documents and "
        "the guard claim SPEEDUP_BANDS"
    )


def test_the_documented_spread_percentages_are_the_committed_historys() -> None:
    """A percentage beside a band is a second claim about the sample, and it gets its own owner.

    Phase 32 gave every documented speedup *pair* a producer and registered what it left open: the
    documents also print "(32.6% spread)" next to those pairs, and nothing recomputed it -- a
    transcribed digit in four documents with no way to disagree, which is finding 55's mechanism one
    character further along the sentence.

    The population is the band's own: every committed reading of the speed artifact. The formula is
    the one the documents mean by "spread", `(max - min) / min`, to one decimal, and fixing that
    denominator was this phase's actual work rather than its code -- measured over the same 22
    readings, `(max - min) / max` gives 24.6 % and `(max - min) / mean` gives 30.3 %, and neither is
    what any document prints. A guard written without choosing the denominator would have had to
    accept either number.
    """
    revisions = _committed_speed_ratios()
    if len(revisions) < 2:
        pytest.skip(
            "this clone carries "
            f"{len(revisions)} revision of the artifact, so no spread can be recomputed; "
            "see the command in docs/reproducibility.md"
        )
    derived = {}
    for index, kind in ((0, "python"), (1, "numpy")):
        values = [pair[index] for pair in revisions]
        low, high = min(values), max(values)
        derived[kind] = round(100 * (high - low) / low, 1)
    assert derived == SPEEDUP_SPREADS, (
        f"the {len(revisions)} committed measurements spread {derived} by (max - min) / min, but "
        "the documents and the guard claim SPEEDUP_SPREADS"
    )


def test_living_documents_quote_the_spread_percentage_the_history_produces() -> None:
    """Each document that quotes a spread has to quote the one the committed readings produce.

    Presence-per-file is not enough and was the trap Phase 29 recorded: `docs/limitations.md` and
    `docs/reproducibility.md` carry both a living figure and a dated one, so a guard that only asked
    "does this file contain 32.6%?" would stay green while the living sentence drifted. The
    comparison is therefore a block -- the band's two edges and the percentage in one string --
    built from the pinned values rather than searched for as an isolated number.

    Dated records are absent on purpose: `docs/release_notes_v1.4.0.md` prints 11.9 % beside
    `7.77×`–`8.70×` and that pair of figures belongs to the revision it records, so policing it as
    living prose would rewrite history to keep a test green. The boundary this leaves is stated
    rather than papered over: a new document that quotes a spread has to be added here, and until it
    is, its percentage is read by nobody -- which is what `docs/limitations.md` #92 keeps open after
    this phase narrows it.
    """
    fields = _spread_fields()
    policed = 0
    for name, claims in SPREAD_CLAIMS.items():
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        for claim in claims:
            expected = claim.format(**fields)
            assert expected in text, (
                f"{name} no longer states {expected!r}, which is what the committed speedup "
                "history spreads"
            )
            policed += 1
    assert policed >= 4, (
        f"only {policed} spread statements are policed, so this guard has narrowed into a stub"
    )


def test_the_performance_guards_are_not_vacuous() -> None:
    """Each guard has to be able to fail, and say so: positive control first, then the shift."""
    payload = json.loads(SPEED_ARTIFACT.read_text(encoding="utf-8"))
    figures = _speed_figures(payload)
    payload["speedup_vs_pure_python"] *= 1.5
    payload["results_seconds"]["cpp"]["mean_seconds"] *= 1.5
    shifted = _speed_figures(payload)
    assert shifted["python_ratio"] != figures["python_ratio"]

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{figures['python_ratio']}×" in readme
    assert f"{shifted['python_ratio']}×" not in readme

    tex = (REPO_ROOT / "paper/technical_report.tex").read_text(encoding="utf-8")
    cell = f"{figures['mean_cpp']} & {figures['std6_cpp']} & {figures['tex_pps_cpp']}"
    assert cell in tex
    assert cell.replace(figures["mean_cpp"], shifted["mean_cpp"]) not in tex

    # The caption names the run by its own timestamp, so a re-frozen artifact strands that date the
    # same way it strands the ratios. It is owned now, and the control is a date no run carries.
    dated = dict(json.loads(SPEED_ARTIFACT.read_text(encoding="utf-8")))
    dated["generated_at_utc"] = "2000-01-01T00:00:00+00:00"
    assert _speed_figures(dated)["generated_at"] not in tex, (
        "the caption's run date is not checked against the artifact"
    )

    matrix = (REPO_ROOT / "docs/validation_matrix.md").read_text(encoding="utf-8")
    # The edges are read from the pinned band rather than typed here: this test's job is to show the
    # band guard can fail, and an anchor that only exists while the band says `8.70` is a plant that
    # disarms itself the first time the band moves -- finding 49's failure mode, new numbers.
    low, high = SPEEDUP_BANDS["python"]
    low_text, high_text = f"{low:.2f}", f"{high:.2f}"
    assert (low, high) in _documented_ranges(matrix)

    # A clone fetched with a depth limit sees one measurement, so it can only derive a zero-width
    # band. That is what made this release's first runner attempt red; the pinned band must never be
    # one.
    one = float(figures["python_ratio"])
    assert (one, one) not in SPEEDUP_BANDS.values(), (
        "a single measurement cannot support the documented spread"
    )
    narrowed = matrix.replace(low_text, "7.00").replace(high_text, "8.40")
    assert narrowed != matrix, "the substitution did not land, so it proved nothing"
    assert (low, high) not in _documented_ranges(narrowed)

    # The spread guards, with the same two-sided control. The derivation is shown to move when the
    # sample moves -- a guard that would print the pinned number whatever the history said is not
    # watching anything -- and the block comparison is shown to reject a stale percentage placed in
    # the sentence that carries the current one.
    fields = _spread_fields()
    readings = _committed_speed_ratios()
    if len(readings) > 1:
        values = [pair[0] for pair in readings]
        pinned = round(100 * (max(values) - min(values)) / min(values), 1)
        widened = values + [max(values) * 1.2]
        shifted = round(100 * (max(widened) - min(widened)) / min(widened), 1)
        assert pinned != shifted, (
            "one more reading does not change the computed spread, so the derivation is not reading"
        )
        assert f"{pinned:.1f}" == fields["py_spread"], (
            "the guard's own arithmetic disagrees with the pinned spread it polices"
        )
        # The same history is counted in words three times over in the note that explains the band,
        # and a spelled count is exactly what the digit-only inventory could not see (#95).
        counted = _folded_document("docs/reproducibility.md")
        counted_sheet = _folded_document("docs/interview_defense.md")
        for spelling in (
            r"re-frozen (\w+(?:-\w+)?) times",
            r"those (\w+(?:-\w+)?) committed files",
            r"same (\w+(?:-\w+)?) readings give",
        ):
            found = re.search(spelling, counted)
            assert found, f"the note no longer states the reading count as {spelling!r}"
            assert _as_int(found.group(1)) == len(readings), (
                f"{spelling!r} reads {found.group(1)!r} while the committed history holds "
                f"{len(readings)} readings of the speed artifact"
            )
        # The sheet carries the same history in its own words, and a count that only the note gets
        # compared is a count the sheet can still get wrong (#95).
        found = re.search(r"across the (\w+(?:-\w+)?) re-freezings", counted_sheet)
        assert found, "the sheet no longer counts the history as `across the N re-freezings`"
        assert _as_int(found.group(1)) == len(readings), (
            f"the sheet reads {found.group(1)!r} re-freezings where the committed history holds "
            f"{len(readings)}"
        )
    block = SPREAD_CLAIMS["docs/reproducibility.md"][0].format(**fields)
    doc = (REPO_ROOT / "docs/reproducibility.md").read_text(encoding="utf-8")
    assert block in doc
    stale = block.replace(fields["py_spread"], "11.9")
    assert stale not in doc, "a superseded percentage already sits in the living sentence"
    edited = doc.replace(block, stale)
    assert edited != doc, "the substitution did not land, so it proved nothing"
    assert block not in edited, "the sentence still carries the policed block after its edit"


CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
REFACTOR_PROMPT = REPO_ROOT / "REFACTOR_PROMPT.md"
CEILINGS = REPO_ROOT / "tools" / "refactor_ceilings.json"
STATIC_CHECK_CEILING = "tracked_python_files_in_no_static_check_bucket"

_CI_PATH = re.compile(r"[a-z0-9_.][a-z0-9_.-]*(?:/[a-z0-9_.-][a-z0-9_.-]*)+")


def _ci_run_paths(run: str) -> list[str]:
    """The repository paths a step names in an argument position.

    Deliberately narrow. A `${{ … }}` expression belongs to the runner, an operand of `-name` is a
    glob rather than a claim about one file, and a token beginning with `-` is a flag -- none of
    those says "this path exists in the checkout", and reading them as if they did is how a guard
    gets exemptions it never asked for. A dotted module path (`tools.run_benchmark_suite`) has no
    slash and is not a file either.
    """
    paths: list[str] = []
    for line in run.splitlines():
        line = re.sub(r"\$\{[^}]*\}", " ", line)
        for token in re.split(r"[\s|&;()]+", line):
            token = token.strip("'\"")
            if not token or token.startswith("-") or "*" in token or "$" in token:
                continue
            if _CI_PATH.fullmatch(token) and "/" in token:
                paths.append(token)
    return paths


def _names_root(script: str, root: str) -> bool:
    """Whether a shell script names `root` as a whole argument of its own.

    `cpp` is a substring of `tests/cpp`, so a plain `in` reports the corpus as complete when the
    step lost the first of its three arguments -- the same shape of blind spot, one string smaller.
    """
    for line in script.splitlines():
        for token in re.split(r"[\s|&;()]+", line):
            if token.strip("'\"`()$") == root:
                return True
    return False


def test_the_ci_lane_that_runs_the_guards_fetches_what_they_read() -> None:
    """A guard that reads commits is a claim about the checkout, and nothing checked the checkout.

    Phase 33 gave the pytest lane its history and tags, which turned three skipping guards into
    three checked ones. That made the workflow load-bearing in a new way: with the fetch settings
    removed the guards do not fail, they *skip with a named reason*, and a green job is then the
    colour of an absent test. The repository has met the other direction of the same divorce --
    `docs/integrity_audit.md` finding 35 is a guard that derived a band from `git log`, saw one
    revision on the depth-1 runner and reddened run `36550420085` -- but nothing tied a guard's
    input set to the step that provides it.

    So this reads the workflow as the structure it is. It is the first guard to: the only other
    thing CI is compared against is one phrase about suite members, matched by regex. YAML folds,
    comments and block sequences are exactly where a grep loses a step, and a check that silently
    examines fewer jobs than the file contains would report this guard green while the lane it cares
    about went unconfigured.

    Added at P3.4, the same reading now carries the other half of the same divorce: every path a
    step names in an argument position has to exist in the repository. Phase 3.3 moved nineteen
    tasks and P3.4 moves the eight repo tools out of `scripts/`, and a workflow left quoting the old
    location does not fail -- `cat` of a missing file and a `-m` of a missing module both report the
    step's own exit code, and the job that never ran the thing it names is green.
    """
    workflow = yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))
    lanes = []
    for name, job in sorted((workflow.get("jobs") or {}).items()):
        steps = job.get("steps") or []
        runs = [index for index, step in enumerate(steps) if "pytest" in str(step.get("run", ""))]
        if runs:
            lanes.append((name, steps, min(runs)))
    assert lanes, "no CI job runs pytest, so this guard would certify an empty set"

    claimed_jobs = re.search(r"(\w+) CI jobs run on every push", _folded_document("README.md"))
    assert claimed_jobs, "README.md no longer states how many CI jobs run on a push"
    jobs = sorted(workflow.get("jobs") or {})
    assert _as_int(claimed_jobs.group(1)) == len(jobs), (
        f"README says {claimed_jobs.group(1)!r} CI jobs run on every push, the workflow defines "
        f"{len(jobs)}: {jobs}"
    )

    for name, steps, first_run in lanes:
        checks_out = [
            step
            for step in steps[:first_run]
            if str(step.get("uses", "")).startswith("actions/checkout@")
        ]
        assert checks_out, (
            f"the {name} job runs the guards before any checkout, so they can read no "
            "history at all"
        )
        settings = checks_out[-1].get("with") or {}
        depth = str(settings.get("fetch-depth", "1"))
        assert depth == "0", (
            f"the {name} job fetches depth {depth!r}, which silently vacates every guard that "
            "reads commits: the ones needing the artifact's history and the ones needing its tags"
        )
        assert settings.get("fetch-tags") is True, (
            f"the {name} job does not fetch tags, so the release-date and release-tag guards skip "
            "there and the lane still passes"
        )

    named: list[str] = []
    for name, job in sorted((workflow.get("jobs") or {}).items()):
        for step in job.get("steps") or []:
            run = step.get("run")
            if isinstance(run, str):
                named.extend(f"{name} :: {path}" for path in _ci_run_paths(run))
    assert named, (
        f"{CI_WORKFLOW} has no step naming a repository path, so this half of the guard would "
        "certify an empty set"
    )
    missing = sorted(
        {entry for entry in named if not (REPO_ROOT / entry.split(" :: ", 1)[1]).exists()}
    )
    assert not missing, (
        "a CI step runs against a path the repository does not have, which is how a job turns "
        f"green by executing nothing: {missing}"
    )

    # The same divorce one level up: the ceilings file declares which directories are type-
    # checked, and only the lane decides whether any of them actually is. A target dropped there
    # does not fail the check -- it shrinks it, and the census reads a policy no run executed.
    mypy_steps = [
        step
        for job in (workflow.get("jobs") or {}).values()
        for step in job.get("steps") or []
        if str(step.get("name", "")) == "mypy"
    ]
    assert len(mypy_steps) == 1, (
        f"the lane has {len(mypy_steps)} mypy steps, so which one declares the checked "
        "a question the census would have to answer by picking"
    )
    tokens = str(mypy_steps[0].get("run", "")).split()
    lane_targets = {
        token.split("/")[0]
        for token in tokens[tokens.index("mypy") + 1 :]
        if not token.startswith("-")
    }
    ceilings = json.loads(CEILINGS.read_text(encoding="utf-8"))
    declared = next(item for item in ceilings["ceilings"] if item["key"] == STATIC_CHECK_CEILING)
    checked_as_declared = {
        directory
        for directory, expectation in declared["bucket_expectations"].items()
        if expectation["bucket"] == "mypy and ruff"
    }
    assert lane_targets == checked_as_declared, (
        f"the lane type-checks {sorted(lane_targets)} while the ceilings file declares "
        f"{sorted(checked_as_declared)} as mypy-covered; the collector reads the lane, so the "
        "declaration would certify a check that no run performs"
    )

    # V2-16, one level down the same divorce: a formatting gate whose input list can be empty passes
    # by checking nothing. `xargs` without `-r` runs clang-format with no arguments when the pipe is
    # empty, and clang-format with no files reads stdin and exits 0 -- so the job that formatted
    # nothing is green, and it stays green for as long as the corpus stays missing. The step must
    # therefore refuse an empty enumeration, and the directories it claims to format are read from
    # the tree rather than from the shell doing the formatting: a guard that asks the command
    # whether it ran is not a guard.
    format_steps = [
        step
        for job in (workflow.get("jobs") or {}).values()
        for step in job.get("steps") or []
        if str(step.get("name", "")) == "clang-format"
    ]
    assert len(format_steps) == 1, (
        f"the lane has {len(format_steps)} steps named clang-format, so nothing can say which one "
        "formats the C++ corpus"
    )
    script = str(format_steps[0].get("run", ""))
    assert "xargs -r" in script, (
        "clang-format is piped through `xargs` without `-r`: an empty list runs the formatter with "
        "no files, it reads stdin, and the step passes having checked nothing"
    )
    assert '[ -z "$files" ]' in script, (
        "the clang-format step no longer refuses an empty enumeration: `--Werror` over zero "
        "files is exit 0, which is a green job that formatted nothing"
    )
    format_roots = [root for root in ("cpp", "bindings", "tests/cpp") if _names_root(script, root)]
    assert len(format_roots) == 3, (
        f"the step names {format_roots} of the three C++ roots the repository holds, so the "
        "corpus it formats is smaller than the corpus that exists"
    )
    empty_roots = [
        root
        for root in format_roots
        if not any((REPO_ROOT / root).rglob(pattern) for pattern in ("*.cpp", "*.hpp"))
    ]
    assert not empty_roots, (
        f"{empty_roots} holds no C++ source, and the enumeration the step guards is already empty "
        "there -- the refusal would fire on a corpus the refactor moved, not on the gate's own bug"
    )

    # V2-28 is the same divorce one document higher. §7 step 4 prints a block under the words "These
    # are the CI lanes", and a lane command the workflow does not run is a gate that exists only
    # where somebody remembers to type it -- which is how the evidence-chain verifier sat unexecuted
    # for the whole of V2 while every phase reported a green suite. Both sides are module-path
    # invocations read from the two files that disagree, and each is printed so an empty corpus
    # cannot pass.
    prompt_text = REFACTOR_PROMPT.read_text(encoding="utf-8")
    step_four = re.search(r"\*\*Step 4[^\n]*\n.*?```bash\n(.*?)```", prompt_text, re.S)
    assert step_four, "REFACTOR_PROMPT.md no longer carries the step-4 block to compare with"
    documented = set(re.findall(r"-m\s+(tools\.[\w.]+)", step_four.group(1)))
    assert documented, "step 4 names no tool module, so this half would certify an empty set"
    executed = {
        module
        for job in (workflow.get("jobs") or {}).values()
        for step in job.get("steps") or []
        for module in re.findall(r"-m\s+(tools\.[\w.]+)", str(step.get("run", "")))
    }
    unrun = sorted(documented - executed)
    assert not unrun, (
        f"the prompt's step-4 block calls {sorted(documented)} CI lanes; the workflow runs "
        f"{sorted(executed)}; documented and never executed: {unrun}"
    )

    # V3-03 / N6, the same divorce one instrument further out. The census classifies a file as
    # `not_reachable` from static import edges alone, and this session measured what that class
    # actually contains: thirteen files, thirteen of them reached by something at runtime, and the
    # thirteenth being the collector itself. Two instruments keep the label honest, and both can
    # fail by absence -- an import probe whose control import fails reports thirteen failures, and
    # a collection that reached nothing reports an empty reachable set -- so the controls are
    # asserted before the residual is. A reading that cannot say it measured anything is the
    # failure this clause exists for, not a zero to pass on.
    from tools import inventory_orphan_code as census

    dead = [
        row["path"]
        for row in census.inspect_corpus(
            [
                path
                for path in census.tracked(("*.py",))
                if not path.startswith(f"{census.PACKAGE_DIR}/")
            ]
        )
        if row["class"] == "not_reachable"
    ]
    reading = census.runtime_reachability(dead)
    print(
        f"census calls {len(dead)} files dead; import reaches {len(reading['import_reachable'])}; "
        f"pytest collects {len(reading['pytest_collected'])}; "
        f"reached by neither: {reading['reached_by_neither']}"
    )
    assert dead, (
        "the census classifies no file as not_reachable, so this clause would certify an empty set"
    )
    assert reading["available"], reading["unavailable_because"]
    assert reading["instruments"]["pytest_collection"]["collected"] > 0, (
        "pytest's collection reached no file, so the reachable set is empty by instrument failure "
        "rather than by measurement"
    )
    assert reading["instruments"]["import_probe"]["control_result"] is None, (
        "the import probe could not import the package itself, so every failure it reports below "
        f"that is the environment's: {reading['instruments']['import_probe']['control_result']}"
    )
    assert reading["import_reachable"], (
        "the import probe reached none of the files the census calls dead, which is the shape of a "
        "probe that stopped running rather than of thirteen dead files"
    )
    assert not reading["reached_by_neither"], (
        "these files are called dead by the census and reached by neither runtime instrument, so a "
        f"deletion decision would be acting on one reading: {reading['reached_by_neither']}"
    )

    # L12's row was the last declaration in the policy file with nothing that could disagree with
    # it: `external_spend_usd: 0` was a literal the collector returned, so a budget was asserted by
    # one file and echoed by the other. Phase 4's third audit found it, and the comparison that can
    # fail is the dependency set -- the only way this lane adds external spend without a network
    # call. Both directions are asserted, because a name the declaration keeps and the manifest has
    # dropped is the same defect wearing the other coat.
    spend = census.external_dependencies()
    print(
        f"dependencies measured {len(spend['measured'])}; declared {len(spend['declared'])}; "
        f"added {spend['added']}; removed {spend['removed']}"
    )
    assert spend["measured"], "pyproject.toml declares no dependency, so this comparison is vacuous"
    assert spend["declared"], (
        "the ceilings row carries no declared dependency set, so it would agree with anything"
    )
    assert not spend["added"], (
        "a dependency the policy file does not name is external spend by another route, and "
        f"nothing would have priced it: {spend['added']}"
    )
    assert not spend["removed"], (
        "the ceilings row still declares dependencies the manifest no longer carries, so the "
        f"declaration describes a distribution that is not this one: {spend['removed']}"
    )

    # V3-02, the same divorce from the other side: the CLI is the surface a wheel actually ships,
    # and the workflow executed exactly one of its subcommands (`run --list`). `validate` was
    # pinned only in process, through a digest test that calls `cli.main(["validate"])` -- which is
    # a reading of the function, not of `[project.scripts]`, the installed distribution or the
    # packaged environment. The declared set comes from the parser itself; the executed set is
    # scraped from every `run:` line; and a subcommand that is deliberately left to the in-process
    # pin says so here, with its reason, so the omission is a decision a reader can disagree with
    # rather than a silence. Both directions are compared: a declaration that stays behind after a
    # step starts running the command would be the same defect wearing the other coat.
    from quantrisk.cli import subcommands

    declared_cli = set(subcommands())
    assert declared_cli, "the parser declares no subcommand, so this comparison is vacuous"
    in_process_only = {
        "benchmark": (
            "the numbers it prints are timings from whatever machine ran it, so a CI assertion "
            "would pin a figure the runner does not own; tests/python/test_research_api.py runs "
            "it in process and pins its shape by digest"
        ),
        "demo": (
            "it re-executes the README examples, which the same digest-pinned test runs in "
            "process; a second execution would add cost without adding a reading"
        ),
    }
    invoked: dict[str, list[str]] = {}
    for job_name, job in sorted((workflow.get("jobs") or {}).items()):
        for step in job.get("steps") or []:
            tokens = str(step.get("run", "")).split()
            for index, token in enumerate(tokens[:-1]):
                if token.split("/")[-1] == "quantrisk" and tokens[index + 1] in declared_cli:
                    invoked.setdefault(tokens[index + 1], []).append(job_name)
    executed_cli = set(invoked)
    expected_cli = declared_cli - set(in_process_only)
    print(f"cli declares {sorted(declared_cli)}; the workflow executes {sorted(executed_cli)}")
    assert executed_cli == expected_cli, (
        f"the parser declares {sorted(declared_cli)} and the workflow executes "
        f"{sorted(executed_cli)}; declared, expected to run and absent: "
        f"{sorted(expected_cli - executed_cli)}; executed but declared in-process-only: "
        f"{sorted(executed_cli & set(in_process_only))}"
    )
    for name in sorted(in_process_only):
        assert name in declared_cli, (
            f"{name!r} is declared in-process-only but the parser no longer offers it, so the "
            "exemption outlived the command it excused"
        )

    # N3 / V4-01, the contract one level above both comparisons. V3 shipped the `validate` row
    # inside this guard instead of in a file a reader could open, and closed with N3 PARTIAL. The
    # contract now declares every lane with the job and step that execute it, or with a reason for
    # staying dev-only. Both enumerations are printed, so a corpus that shrank to nothing cannot be
    # certified as agreement; and the comparison is two-sided, because V3 added the ceilings gate
    # to the lint job without a line in either lane-bearing document. A row whose status says
    # `executed` while the workflow has dropped that step is exactly the plant this clause rejects.
    lanes = census.lanes_documented_vs_executed()
    print(
        f"lane contract declares {lanes['declared']}; documents claim {lanes['documented']}; "
        f"the workflow executes {lanes['executed']}"
    )
    assert lanes["available"], lanes["unavailable_because"]
    assert lanes["documented"] and lanes["executed"] and lanes["declared"], (
        "one of the two enumerations or the declaration is empty, so this clause would agree "
        "with anything"
    )
    for field in (
        "undeclared",
        "declared_not_present",
        "status_mismatch",
        "dev_only_without_reason",
        "ci_reference_mismatch",
        "claimed_by_mismatch",
        "duplicate_rows",
        "executed_not_documented",
    ):
        assert not lanes[field], (
            f"the lane contract disagrees with the tree on {field}: {lanes[field]}"
        )
    assert lanes["documented_not_executed"], (
        "no documented gate is dev-only, so the reason half of the contract checks nothing"
    )
    assert lanes["gap"] == 0, f"the lane contract's gap is {lanes['gap']}, above its ceiling of 0"

    # V4-07. The contract checks that a declared command executes; §5's `docs/` row asks something
    # else of one of them: that the five living documents are re-derived from the artifacts rather
    # than transcribed in the commit that happened to move a number. The guards over those documents
    # live inside a pytest step, which the contract says is not a lane. So both halves are pinned
    # here: a named step that disappears, a document that drops its claim, or a printed number that
    # stops matching its artifact all redden this guard.
    from tools.inventory_orphan_code import docs_rederivation

    docs_steps = [
        step
        for job in (workflow.get("jobs") or {}).values()
        for step in job.get("steps") or []
        if str(step.get("name", "")) == "Docs re-derivation"
    ]
    assert len(docs_steps) == 1, (
        f"the workflow has {len(docs_steps)} Docs re-derivation steps, so which one is the lane "
        "would be a choice rather than a reading"
    )
    assert "--reading docs_rederivation" in str(docs_steps[0].get("run", "")), (
        "the Docs re-derivation step no longer prints the reading the ceiling adjudicates"
    )
    reading = docs_rederivation()
    assert reading["available"], reading
    assert reading["documents"] == 5, (
        f"the re-derivation walked {reading['documents']} documents, not the five that "
        "CONTRIBUTING.md enumerates"
    )
    assert reading["gap"] == 0, (
        f"a living document transcribed a number its artifact does not hold: {reading}"
    )


_CITATION = re.compile(r"\\src(?:in)?\{([^{}]*)\}")
_CITATION_DEFINITION = re.compile(r"\\newcommand\{\\src")
_PATH_SHAPED = re.compile(r"[A-Za-z0-9_.\-/]+(?:\.[A-Za-z0-9]+)?")


def _report_citations(text: str) -> list[str]:
    r"""Every repository path the report cites, LaTeX spelling resolved.

    The macro's own definition lines and the commented preamble that documents it name `\src{path}`
    as an example rather than claiming a file exists, so they are dropped first; and inside an
    argument, a comma or a soft space separates several paths, one of which may be prose.
    """
    body = "\n".join(line for line in text.splitlines() if not _CITATION_DEFINITION.search(line))
    found: list[str] = []
    for argument in _CITATION.findall(body):
        for unit in re.split(r"[,;]\s*|\s+", argument):
            unit = unit.strip().rstrip(".;)")
            if not unit or not _PATH_SHAPED.fullmatch(unit):
                continue
            found.append(unit.split(":")[0].replace("\\_", "_").replace("\\$", "$"))
    return found


def test_every_repository_path_the_report_cites_resolves() -> None:
    r"""`docs/limitations.md` finding V2-21, closed: the report's citations are counted now.

    The paper carries several hundred `\src{}` / `\srcin{}` path citations and, until now, nothing
    proved any of them named a file. Phase 3.3 moved 19 studies and P3.4 moved 8 tools underneath
    them, and six citations had already rotted -- four because a per-task grep matched the plain
    spelling while LaTeX writes `fourth\_order\_crossing\_map`, so the probe itself was blind to the
    shape it claimed to cover. A document a reader trusts to point at evidence is exactly the place
    where a pointer that goes nowhere is a defect, not a typographical detail.

    The population is enumerated rather than spot-checked, with a floor on the count: a parser that
    quietly stopped seeing citations would otherwise report a smaller set and stay green, which is
    the V2-22 failure mode repeating through a new instrument.
    """
    _masked, aligned = _tex_inventory_text()
    citations = _report_citations(_masked)
    assert len(citations) >= 290, (
        f"the pass read {len(citations)} citations; V2-21 measured 318 in the raw text, and a "
        "comments-blanked pass reading far fewer means the parser went blind, not that the report "
        "got quieter"
    )
    targets = sorted(set(citations))
    assert len(targets) >= 70, (
        f"only {len(targets)} distinct targets from {len(citations)} citations"
    )
    missing = sorted({target for target in targets if not (REPO_ROOT / target).exists()})
    assert not missing, (
        f"{len(missing)} of {len(targets)} cited paths do not exist; the report points a reader at "
        f"evidence not in the tree: {missing[:8]}"
    )

    # And the pass can see a break. Injected into the same text the guard reads, a dead path has to
    # come back as one more citation and as an unresolvable one -- a splitter that quietly
    # dropped the macro form would keep the assertions above green while seeing nothing.
    injected = "python/quantrisk/experiments/no_such_unit_anymore.py"
    assert not (REPO_ROOT / injected).exists(), "the control path exists, so it proves nothing"
    tampered = f"{_masked}\n\\src{{{injected}}}"
    assert tampered != _masked, "the injection did not land, so it proved nothing"
    after = _report_citations(tampered)
    assert len(after) == len(citations) + 1, (
        f"the pass read {len(after)} citations after an injection that adds one, so it is not "
        "seeing every citation the document holds"
    )
    assert injected in set(after), "the injected citation was not extracted"
    assert not (REPO_ROOT / injected).exists()


MANIFEST_PATH = REPO_ROOT / "evidence" / "manifest.json"
_COMMAND_PREFIX = "uv run python -m "


def test_every_manifest_command_resolves_as_a_module_without_being_run() -> None:
    r"""L4 on the pytest side: a recorded command must name a module the interpreter can find.

    `tools/inventory_orphan_code.py` counts commands that do not parse as `uv run python -m
    <module>`, and P3.5 drove that ceiling to 0 -- then found the counter had been reading its own
    parsing bug for the whole time, because the branch that recognised `-m` was unreachable and the
    one beneath it resolved modules against the wrong root. The lesson is that a metric measured one
    way can be wrong while the corpus is fine, so this asks a different question of the same
    entries: does the module name import? `importlib.util.find_spec` answers without executing
    anything, and it is not the path arithmetic the census uses, so the two can disagree -- which is
    the only reason having both means something.
    """
    entries = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["artifacts"]
    assert entries, "the manifest lists no artifacts, so this guard would certify an empty set"
    unresolvable: list[str] = []
    for entry in entries:
        command = entry.get("generated_by_command", "")
        if not command.startswith(_COMMAND_PREFIX):
            unresolvable.append(f"{entry['path']}: not a module invocation ({command!r})")
            continue
        module = command[len(_COMMAND_PREFIX) :].split(" ")[0]
        try:
            resolved = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError) as error:
            resolved = False
            unresolvable.append(f"{entry['path']}: {module} raised {error}")
            continue
        if not resolved:
            unresolvable.append(f"{entry['path']}: module {module!r} does not resolve")
    assert not unresolvable, (
        f"{len(unresolvable)} of {len(entries)} commands cannot be run: {unresolvable[:6]}"
    )

    needle = "uv run python tools/inventory_orphan_code.py"
    assert not needle.startswith(_COMMAND_PREFIX), (
        "the legacy spelling started with the module prefix, so the check above would accept it"
    )


# Ruff's formatter takes these three kinds. The claim under test is that a published count is a
# census of exactly this set, so the set is written down here -- named, so it can be refuted.
FORMATTER_KINDS = ("*.py", "*.pyi", "*.md")
FORMATTER_SUFFIXES = frozenset({".py", ".pyi", ".md"})
FORMATTED_TALLY = re.compile(
    r"(?:(\d+) files? would be reformatted, )?(\d+) files? already formatted"
)


def test_the_formatter_walks_exactly_the_tracked_files_of_the_kinds_it_accepts() -> None:
    """V2-05: the line `N files already formatted` is a census of three kinds, and now it says so.

    That sentence is quoted by gate logs, phase reports and this repository's tools across most of
    the tracked tree, and every one of those quotations reads as a Python-formatting signal. Ruff's
    formatter also accepts Markdown, so the figure moves when a page is written -- and it moves when
    a file exists that is neither tracked nor ignored -- one mechanism by which two readings of one
    commit can differ by one. `docs/integrity_audit.md` 62(d) records such a pair and attributes it
    to the machine; this census makes that attribution testable rather than restatable, and leaves
    the historical reading alone, because the two trees it compared are gone. No count of the
    quotations is written here, because this phase's own edits moved the one it would have carried:
    the live reading is `formatter_census` in `tools/inventory_orphan_code.py`, and the ceiling that
    watches it is `tracked_files_outside_the_formatter_corpus`.

    So this compares two enumerations of the same walk instead of quoting a number: what `git
    ls-files` tracks of the three kinds the formatter accepts, and what the formatter's own resolver
    says it admitted. Both directions are asserted -- a walked file nobody tracks, and a tracked
    file the walk stopped seeing, are the two ways a formatter count can stay true while meaning
    nothing, the second one reachable by a single `exclude` line -- and the printed tally is the
    third reading of the same corpus.
    """
    listed = subprocess.run(
        ["git", "ls-files", "--", *FORMATTER_KINDS],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert listed.returncode == 0, listed.stderr[-300:]
    tracked_files = sorted({line for line in listed.stdout.splitlines() if line})
    assert len(tracked_files) >= 200, (
        f"the tracked corpus of formatter-accepted kinds holds {len(tracked_files)} files, small "
        "enough that an empty admission log would read as agreement rather than vanished corpus"
    )

    venv_ruff = REPO_ROOT / ".venv" / "bin" / "ruff"
    binary = str(venv_ruff) if venv_ruff.exists() else shutil.which("ruff")
    assert binary, f"no ruff at {venv_ruff} and none on PATH, so this census has no instrument"
    walk = subprocess.run(
        [binary, "format", "--check", ".", "--verbose"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    transcript = walk.stdout + walk.stderr
    tally = FORMATTED_TALLY.search(transcript)
    assert tally, f"the formatter printed no file tally: {transcript[-300:]}"
    counted = sum(int(group) for group in tally.groups() if group)

    admitted: set[str] = set()
    for line in transcript.splitlines():
        if "Included path via `include`" not in line:
            continue
        raw = line.split("`include`: ", 1)[1].strip().strip('"')
        try:
            admitted.add(str(Path(raw).resolve().relative_to(REPO_ROOT.resolve())))
        except ValueError:
            continue
    walked = {path for path in admitted if Path(path).suffix in FORMATTER_SUFFIXES}
    assert walked, "ruff's resolver admitted no formattable file, so the sets below prove nothing"

    assert not walked - set(tracked_files), (
        f"the formatter walks {sorted(walked - set(tracked_files))[:5]}, which nothing tracks: a "
        "file neither tracked nor ignored moves every published count, with no commit touching it"
    )
    assert not set(tracked_files) - walked, (
        f"{sorted(set(tracked_files) - walked)[:5]} is tracked and of an accepted kind, and the "
        "walk names none: an `exclude` line silences a corpus without changing a word"
    )
    assert counted == len(walked), (
        f"the tally counts {counted} files and the resolver admitted {len(walked)} of the three "
        "kinds, so one of the two readings is not describing this tree"
    )
