# V2 refactor ledger

This file is the refactor lane's working record. It is the first committed artefact of the lane, as
`REFACTOR_PROMPT.md` §7 step 8 requires: a later session resumes by reading it, re-running §7 step 4
first, and treating what is stored here as **history, not ground truth**. Every number below names the
command that produced it; none of them is a restatement of the prompt's prose.

Series status: V1 is `PROJECT_SPEC.md` (executed, locked by K3). This lane is V2, running beside it.

## 1. The revision this baseline was taken on, and the vantage

| Item | Reading | How it was produced |
|---|---|---|
| Revision | `7d4f656` (`Phase 59 record: …`), which descends from the release commit `2441c5c`, the freeze `b2dda33` (tagged `v1.9.0`) and the post-tag accounting commit `58b6c22` | `git rev-parse HEAD` |
| CI verdict on that revision | run `39432183143`, all three jobs `success` | each job's own log, not the workflow badge |
| Working directory | a detached export created by `git worktree add --detach <sibling-directory> 7d4f656` — the path is a parameter of the machine, not a fact of the lane; every measurement below ran inside it, **not** in the development checkout | §7 step 1's isolation procedure and L13's single-vantage rule |
| Tree state at measurement | `git status --porcelain` empty | it stayed empty apart from §7 step 5's documented trap, handled in §3 below |
| Interpreter | `.venv` created inside the export by `uv sync --frozen` (exit 0): Python 3.12.14 | `sys.version` |
| Instrument identity (L8) | `sys.prefix = <export>/.venv`, `quantrisk.__file__ = <export>/python/quantrisk/__init__.py`, extension `<export>/.venv/lib/python3.12/site-packages/quantrisk/_quantrisk.cpython-312-darwin.so`; no path resolves into the development checkout | a `python -c` probe printing `sys.prefix`, `module.__file__` and the `.so` glob, then asserting nothing contains the other root |
| Environment content | `dev` group installed (pytest, ruff, mypy, cmake, ninja, clang-format, pybind11, scipy, matplotlib, sympy, pyyaml); `oracles` extra **absent** — `sklearn`, `QuantLib`, `pypfopt`, `cvxpy` all fail to import | `python -c` import probe per module; this is exactly what CI's second job builds with plain `uv sync` |

The export was chosen over measuring in the development tree for two reasons, both of which are the
prompt's: L13 forbids a baseline over a tree carrying another session's work, and §7 step 4's lane list
*is* CI's lane list, which means the offline lane has to run in an environment where the oracles are
genuinely absent. The development checkout keeps its `oracles` install untouched.

## 2. Exit codes, captured per command

Each line is one command's own status, taken with `"$@" > log; rc=$?` inside a driver
(`build/v2-step4.sh`, gitignored scratch) rather than read off a pipeline's last stage. The commands are
`REFACTOR_PROMPT.md` §7 step 4 verbatim, run with the export as cwd.

| Step 4 lane | Command | rc | Wall | What the tool said |
|---|---|---|---|---|
| Lint | `uv run --frozen ruff check .` | 0 | 1 s | `All checks passed!` |
| Format | `uv run --frozen ruff format --check .` | 0 | 0 s | `204 files already formatted` |
| C++ format | `find cpp bindings tests/cpp … \| xargs uv run clang-format --dry-run --Werror` | 0 | 1 s | silent; corpus reported by the same `find`: **77 files** |
| Types | `uv run --frozen mypy python/quantrisk` | 0 | 5 s | `Success: no issues found in 23 source files` |
| Configure | `uv run --frozen cmake --preset ci` | 0 | 16 s | writes `<export>/build/ci` |
| Build | `uv run --frozen cmake --build --preset ci` | 0 | 48 s | core + tests + bindings + reference tool |
| C++ tests | `uv run --frozen ctest --preset ci` | 0 | 12 s | `100% tests passed out of 204` |
| Install | `uv pip install -e .` | 0 | 25 s | `Prepared 1 package in 21.79s`, `~ quantrisk==1.9.0 (from file://<export>)` |
| Python tests | `QUANTRISK_REFERENCE_TOOL=<export>/build/ci/quantrisk_reference_tool uv run --frozen pytest -q` | 0 | 159 s | `470 passed, 4 skipped in 157.52s` |
| Evidence | `uv run --frozen python scripts/verify_evidence_manifest.py` | 0 | 1 s | `Evidence is intact.` |

| Step 5 / 6 | Command | rc | What happened |
|---|---|---|---|
| Suite binding | `uv run --frozen python scripts/run_benchmark_suite.py --no-run` | 0 | read-only in intent, **not in bytes**: it rewrote three tracked aggregates and printed `suite: 0/19 executed and passed, 19 aggregated from disk, 0 failed, 0 skipped, 0.0s total` |
| Evidence, re-run | `uv run --frozen python scripts/verify_evidence_manifest.py` | **1** | `CHANGED benchmarks/suite/results/suite_run.json expected 072db34187b2… found e828635b7a80…`, `CHANGED …/suite_summary.md expected 6ae00d0d4914… found 56eabe2069a6…`, `Evidence does not match the manifest.` |
| Restore | `git checkout -- ` the three paths `git status --porcelain` named, by name | 0 | tree empty again |
| Evidence, third run | `uv run --frozen python scripts/verify_evidence_manifest.py` | 0 | `Evidence is intact.` |
| Plant inventory | `uv run --frozen python scripts/run_mutation_suite.py --list` | 0 | **172** declared plants; the full sweep is §10 P3.2's proof and will be read from its own summary line |

**The baseline is green.** Nothing in the lane starts from a red lane, so §7's "a red baseline is
information" branch was not exercised — except for the one rc=1 above, which is the prompt's own trap
firing as designed and is the strongest evidence in this section: it proves the manifest verifier can
fail, and that a suite invocation with exit 0 had still corrupted the ledger.

## 3. Environment readings that the prompt says are facts and the tree says are not

Recorded here rather than discovered later, each with the command that read it.

- **`--no-run` dirties three tracked files, not two.** §7 step 5 says "restore exactly the two files it
  rewrites". `git status --porcelain` after the invocation names three:
  `benchmarks/suite/results/suite_headline.csv`, `…/suite_run.json`, `…/suite_summary.md`. The manifest
  verifier only rejects two of them, because the third is byte-identical after re-aggregation — which is
  exactly how a "two" becomes a "three" without anybody noticing. Finding **V2-04**, lane `facts-protocol`.
- **The same revision, two pytest readings, one difference, and it is owned.** Local export:
  `470 passed, 4 skipped`. CI job 2 on `7d4f656`: `469 passed, 5 skipped`. Both sum to 474, which is
  `#91`'s reconciliation against the 470 collected offline. The extra skip is
  `tests/python/test_artifact_metadata.py:4897: latexmk is not installed, so the report cannot be
  re-typeset here` — present on the runner, absent here because this machine has `latexmk`. No lane is
  environment-blind by accident; this one declares its own skip.
- **The formatter count is a census, but not of the corpus anyone assumes.** `ruff format --check .`
  printed **204** in this export and CI's `Format and static checks` job on the same `7d4f656` printed
  **204** — so the two vantages agree, and the first draft of this bullet, which claimed they disagreed,
  was wrong. It is superseded here rather than deleted because the wrong reading is itself the lesson:
  the number was compared across **three different revisions**, not three environments. The 203 belongs
  to `b2dda33`, where `docs/phase_reports/phase-59-v1.9.0.md` does not yet exist (`git cat-file -e
  b2dda33:docs/phase_reports/phase-59-v1.9.0.md` fails), and the 205 the development checkout printed
  later is `7d4f656`'s 204 plus this file. The instrument that answered the question was
  `ruff format --check . -v`, which logs every admission as `Included path via 'include'`; the earlier
  probes (`ruff ls`, and grepping for `Examining`) failed to answer it, and naming a failed probe is not
  a finding.
- **What that census actually counts, and the hazard that survives the correction.** Ruff 0.16.9's
  formatter traverses **Markdown as well as Python**: `ruff format --check docs` reports 103 files where
  `find docs -type f -name '*.py'` reports none, and the verbose log admits `.md` paths by name
  (`Included path via 'include'`). The 204 is therefore exactly the tracked corpus: 86 `.py` + 8 `.pyi` +
  110 `.md` (`git ls-files` for each, and `git status --porcelain --untracked-files=all` empty in this
  export), and the 205 this development tree printed after §7 step 8 is 204 plus this file. So the figure
  *is* a census and *is* stable per revision — it just counts the documentation, which moves at every
  phase. The residual hazard is narrower and still real: a file that is neither tracked nor ignored is
  counted too, so scratch markdown can move the number with no commit — the mechanism `docs/integrity_audit.md`
  62(d) and Phase 30 §4(e) were reaching for when they called the reading "a tool's output for a different
  machine". It is not a different machine; it is a different file set, and the guard that should own it is
  a count of *tracked* documents, not of a formatter's walk. Finding **V2-05**, lane `facts-protocol`.
- **The repository is bigger than the prompt's own size ratchet assumed.** §0 ratchets V2's prose against
  V1's line count; `wc -l PROJECT_SPEC.md REFACTOR_PROMPT.md` reads **1,724** and **683**, so the ratio
  this lane is allowed to grow against is a subtraction away from any reader. Recorded so that no later
  step mistakes the ratchet for permission to grow prose. Not a finding: the ratchet holds.

## 4. The three premises, and why this section is not yet closed

§0 demands all three premises re-derived from a fresh measurement before anything is touched, and §7 step 8
demands the ledger committed **before any instrument or source file is written**. The collector §7 step 3
names is an instrument. The two instructions cannot both be satisfied in the order written, and the lane
resolves it the only way that keeps both: this file is committed first, then `tools/inventory_orphan_code.py`
is written, then the premise readings land as a dated entry in this ledger's §9. Recorded as finding
**V2-01**, lane `facts-protocol`, so the contradiction is the document's defect and not a silent improvisation.

What can be stated without an instrument, because it is a direct filesystem reading of the export:

| Premise | Reading available now | Reading still owed |
|---|---|---|
| P1 — executable Python outside the package reaches it by `sys.path` hacks or by-path loads | 86 tracked `.py`, of which **63 live outside `python/quantrisk`** (`git ls-files '*.py'` and the same list filtered). Whether each reaches the package by bootstrap, by-path load, installed import, or not at all is the collector's classification, not an inference from a count. | the per-file classification, and the bootstrap census with the directory each site injects |
| P2 — recorded reproduction commands are not uniformly executable, and no guard polices their form | **Confirmed, and worse than the premise claims.** The census over all 95 entries: 52 name a file that exists from the root; 16 carry prose inside the command field (verbatim: `uv run python scripts/record_data_fixtures.py (source: FRED fredgraph.csv (live response, current revision))`); 15 give a bare filename that exists only inside a task directory (`uv run python run.py`, `… monte_carlo_validation.py`); 11 are two-token mangles (`uv run python pricing_validation run.py`, `… performance monte_carlo_speed.py`); 1 has no interpreter prefix at all. **43 of 95 cannot be pasted into a shell at the repository root, and 27 of those name no file.** The collector will own this as policy; the reading above is a probe, and its command is in §6's V2-03 row | the executability census per entry (done), and the writer attribution: `scripts/build_evidence_manifest.py:120` copies `command`/`generator_command` straight out of each artifact's own `summary.json`, so 27 unrunnable strings are the studies' own prose re-frozen verbatim at every release. The premise's second half is verified rather than assumed: `grep -rl generated_by_command --include=*.py .` matches **one** file, the builder — no test, no guard and not the verifier reads the key, so nothing in the lane can currently disagree with a command that names no file |
| P3 — static checking covers the package but not the code outside it | `mypy python/quantrisk` reports **23 source files** against a **63-file** corpus outside the package; the gap is 40 files by subtraction, but subtraction is not a census. | the per-file bucket table (mypy-covered / ruff-covered / declared exemption) with each bucket's corpus printed |

**No premise is yet void, and none is yet measured.** If the collector returns an empty bootstrap census,
P1 weakens into a layout complaint and §5's motivation has to be re-scoped with the maintainer before any
move (§0's own instruction).

## 5. Declared scope

**Lanes** — all eight of §8, no lane skipped, no finding outside these lanes fixed without extending this
declaration first: orphan code and import hygiene; reproducibility contract; registry and hand-maintained
lists; test and verification validity; documented claims versus code; artifact reconciliation; packaging and
developer experience; security and CI. Plus the `facts-protocol` lane §4.4 grants for defects in the prompt
itself, which V2-01 and V2-04 already occupy.

**Tasks in scope** — §10's P3.1 registry, P3.2 verification instruments, P3.3 the experiment absorptions
(one commit per task), P3.4 the `tools/` package and the CI step that consumes it, P3.5 the single suite
re-run under L1's digest invariant, P3.6 the CLI `run` subcommand, P3.7 static-check parity; then §11's
installed-user proof, documentation coherence, dead-glue deletion and DX residue; then §12's report.

**Locked, at cost** — K1 `cpp/`, `bindings/`, `CMakeLists.txt`, `CMakePresets.json`; K2 every
`experiments/*/results/**` and `benchmarks/*/results/**` path; K3 `PROJECT_SPEC.md`; K4
`evidence/manifest.json` (builder-only; the rc=1 in §2 is the proof it is not a rubber stamp); K5 every
formula, tolerance, threshold and RNG contract.

**Survey** — §6 runs before the §9 gate, ≥5 maintained candidates across ≥3 classes, scored A1–A4 against
exact files, implementation never absorbed. Its notes are gitignored until the section it produces is
written into `docs/ecosystem_research.md`.

**Budget** — a wall-clock envelope of 12 hours of agent time across sessions, of which Phase 0 consumed
about 45 minutes (the gate suite itself: 4 minutes of tool time in one export). The gate suite is the
dominant cost: every §10 commit pays it in full, so the sequence is committed one finding at a time (L2)
and never bundled to save a run. CI minutes are the repository's existing free hosted allowance; external
spend for this lane is **$0.00** (L12), and the only paid-capable network call in the repository, a FRED
fetch, is not used by anything in scope.

**Outward actions** — pushes to `origin/main` happen because the standing instruction for this lane names
them. Creating the public GitHub Release object for `v1.9.0`, opening a PR, commenting on an issue, or
moving any tag requires its own approval and will not be inferred from this file.

## 6. Findings table

Schema, every field, per §8. `probe` is mandatory: it is what lets a later run re-derive the result
without trusting this ledger's prose. Rows are in **discovery order**, not rank order — §9's gate presents
the same findings ranked by impact × effort × risk, and re-sorting this table before that ranking exists
would put a judgement in the ledger that nothing has made yet.

| ID | lane | severity | evidence | probe | impact | root cause | proposed fix | verification | cost | blast radius | confidence |
|---|---|---|---|---|---|---|---|---|---|---|---|
| V2-01 | facts-protocol | Low | §7 step 8 requires the ledger committed before any instrument; §7 step 3 requires the collector's premise readings inside that ledger | `sed -n '343,394p' REFACTOR_PROMPT.md` | the ordering is unsatisfiable as written; an executor either writes an instrument first or commits a ledger missing mandated content | the two steps were written against different drafts and neither names the other's dependency | resolve in the order that preserves the harder rule: ledger first, instrument second, premise readings as a dated §9 entry | the ledger's §9 entry cites the collector's own snapshot path and revision | 0 $, one commit | `REFACTOR_PROMPT.md` untouched (a prompt edit needs §4.4's leak test and maintainer approval); this file only | high |
| V2-04 | facts-protocol | Low | §7 step 5 says "restore exactly the two files it rewrites"; the export's `git status --porcelain` after that command named three, and the verifier rejected two of them | `uv run --frozen python scripts/run_benchmark_suite.py --no-run && git status --porcelain` | an executor who restores "the two" by a remembered list leaves one tracked aggregate dirty, and the next lane's green would then certify a dirty tree | the count of rewritten aggregates is a property of the run, not of the prose: whether a re-aggregated file is byte-identical depends on what changed since the last suite execution | the lane's rule is "restore the paths `git status --porcelain` names, by name" — already §14's rail; step 5's "two" is the defect, and the collector records the set rather than its size | §9's entry records the three named paths and the verifier returning to exit 0 after restoring them | 0 $, no file change | prose only | high |
| V2-05 | facts-protocol | Medium | 91 quotations of `… files already formatted` sit in 62 files, and none is in a living front-page document — `grep -r "already formatted"` over `README.md`, `docs/architecture.md`, `docs/reproducibility.md`, `docs/interview_defense.md`, `docs/validation_matrix.md` and `CONTRIBUTING.md` finds nothing, so every quotation is a dated record; the count is a census of `.py` + `.pyi` + **`.md`**, so it moves with the documentation, and a file neither tracked nor ignored moves it with no commit | `ruff format --check docs -v \| grep "Included path via" \| grep '\.md$'`; and `git ls-files '*.py' '*.pyi' '*.md' \| wc -l` = 204 = the printed count, with `git status --porcelain --untracked-files=all` empty | a published verification line can be re-derived only by someone who knows the corpus includes prose; Phase 30 §4(e) mis-attributed a real difference to "a different machine", and `docs/integrity_audit.md` 62(d) records that mis-attribution | Ruff's formatter accepts Markdown by default and nothing in this repository names that corpus; every quotation took the number at face value as a Python-formatting signal | the collector (§4.1 #4) prints the three tracked buckets and the exclusions, so the claim's producer names its own corpus; a future quotation is then traceable to a named file set instead of to a terminal, and `docs/integrity_audit.md` 62(d) gains a dated clause rather than a restatement | the census line and the formatter's own count compared in one command, both directions; a plant that adds a scratch `.md` and must be rejected by the census guard | 0 $ | `tools/inventory_orphan_code.py`, `tools/refactor_ceilings.json`, `docs/integrity_audit.md` (one dated clause), one plant | high |
| V2-03 | reproducibility-contract | **High** | 43 of the 95 frozen artifacts' `generated_by_command` strings cannot be run as written from the repository root, and 27 of those name no file at all: 16 `… (source: …)` prose-in-command, 15 bare filenames (`uv run python run.py`), 11 two-token mangles (`uv run python pricing_validation run.py`), 1 with no interpreter prefix (`benchmarks/quantlib/pricing_validation.py`) | the classifier probe in §4's P2 row, whose input is `evidence/manifest.json` and whose corpus is all 95 entries printed by name; and `grep -rl generated_by_command --include=*.py .` → one file, the writer | the project's central claim is "every published number traces to the command that produced it". For 43 artifacts that command is not runnable, so the trace ends at the ledger rather than at a shell — and the verifier's green proves only that the bytes match, never that the reproduction exists | each study writes its own `command` field into `summary.json`, and `scripts/build_evidence_manifest.py:120` copies it verbatim; no schema constrains the field and no guard parses it | D3/D4: the registry owns the canonical invocation and the builder *derives* `generated_by_command` from it, so the manifest can no longer hold a hand-typed command; the collector's §4.1 #3 census becomes a ceiling that must reach zero, with the fixture-provenance category declared and its annotation moved into a separate field | after P3.5's one re-run, the census prints 95 resolvable commands and a plant that corrupts one is rejected by L4's dry-resolve guard | 0 $ | `python/quantrisk/experiments/registry.py`, `scripts/build_evidence_manifest.py` → `tools/build_evidence_manifest.py`, every `experiments/*/results/summary.json` `command` field (regenerated, not hand-edited), `evidence/manifest.json` (rebuilt by the builder only, K4), one plant | high |
| V2-02 | orphan-code | **High** | 10 `sys.path` sites all inject `<root>/python`, which the editable install already provides — but 6 of the 14 studies load *published sibling studies* by repository path — 7 edges, four of them at module import time (`experiments/fourth_order_crossing_map/run.py:104`, `…/second_book_crossing_map/run.py:102` and `:103`, `…/fifth_order_crossing_map/run.py:64`, `…/sixth_book_crossing_map/run.py:72`, `…/restrike_gamma_map/run.py:295`, `…/two_factor_error_bound/run.py:180`), which no installed wheel can satisfy | `cd / && .venv/bin/python -c "import quantrisk; print(quantrisk.__file__)"` (resolves: the bootstrap adds nothing); and import a bootstrap-stripped copy of `experiments/sixth_book_crossing_map/run.py` from `/` → `FileNotFoundError: …/experiments/fifth_order_crossing_map/run.py` | D1's destination is unreachable by moving files alone: an importable `quantrisk.experiments.<task>` must import its siblings as modules, and the dependency order is a constraint on the whole of P3.3 — restrike_gamma_map before second_book/fourth_order, those before fifth_order, that before sixth_book, and stress_testing before all of them | the studies compose by path because the repository path is the only name they have for each other outside a package; nothing declares the edges, so no tool can see the chain | each absorption converts its sibling loads to `from quantrisk.experiments.<task> import …`, keeping the "load the definition, do not copy it" property that the comment insists on; P3.3's per-task order follows the measured dependency graph, and the registry records the edges | after P3.3, `python -c "import quantrisk.experiments.sixth_book_crossing_map"` from a clean venv with a neutral cwd must succeed, and the study's own guard test must still pass unmodified | 0 $ | the 6 coupled study modules and their 7 edges, the 8 independent studies, the tests that load them by path (`test_fifth_order_crossing_map.py`, `test_fourth_order_crossing_map.py`, `test_restrike_gamma_map.py`, `test_second_book_crossing_map.py`, `test_sixth_book_crossing_map.py`, `test_two_factor_bound.py`), the suite runner's member tuple | high |
| V2-06 | static-check-parity | Medium | the collector's coverage census: 23 files reached by mypy **and** ruff, 63 reached by ruff only, 0 uncovered; mypy's reported 23 equals an independent enumeration of `python/quantrisk`, so the gap is real and measured, not inferred | `uv run python -m tools.inventory_orphan_code` → `static_check_coverage.corpora` (printed with both corpora and `tracked_not_admitted_by_ruff`) | every study, every tool script and the mutation harness is type-checked by nothing, while D7's end state promises exactly one bucket per file | `mypy`'s target list in §7 step 4 and in CI is `python/quantrisk`, written when that was the whole Python surface; the corpus grew around it | D7: extend mypy's targets to the destination modules and `tools/`, and let the collector's per-file bucket table be the artifact the ceiling is read against, printing the corpus in both directions | the census must show each tracked file in exactly one bucket, and `mypy`'s own reported file count must keep agreeing with an independent enumeration — a disagreement is the instrument failing, not the code | 0 $ | `.github/workflows/ci.yml`, the §7 step-4 command in `REFACTOR_PROMPT.md` as quoted by `docs/reproducibility.md`, and whatever type errors the newly-covered 63 files reveal | high |
| V2-07 | reproducibility-contract | **High** | the recorded reproduction command is invisible to the ledger's own invariant: `command` and `command_source` are members of `VOLATILE_KEYS` (`python/quantrisk/experiments/evidence.py:43-61`), `_strip` drops them before the content digest (`:78`), so the verifier files a byte-differing, content-equal artifact as `volatile` (`scripts/verify_evidence_manifest.py:74-79`), counts volatile as a failure **only** under `--strict` (`:112`) and otherwise exits 0 printing "Evidence reproduces: the numbers are identical, only run metadata and timings moved." (`:116`) | `grep -n '"command"' python/quantrisk/experiments/evidence.py`; `sed -n '74,79p;112,122p' scripts/verify_evidence_manifest.py` | a frozen command can be wrong, or become wrong by a move, and both the manifest freeze and L1's digest invariant stay green — which is why §0's P2 and §13's L4 cannot be satisfied by the existing machinery and need a guard that did not exist before | the volatile set was drawn to make *timings and provenance* tolerable in 2026-09 and `command` was put in it because the string moved between machines; nothing then required the string to be executable | L4's guard dry-resolves every entry's command (module importable, or file present) and fails the build otherwise, with one plant corrupting a command; the ceilings file then keeps `commands_unrunnable_from_the_root: 0` honest | the guard rejects a planted command that names a nonexistent module, and `--check-ceilings` returns to exit 0 | 0 $ | one new guard test, `tools/build_evidence_manifest.py`, one plant | high |
| V2-08 | artifact-reconciliation | **High** | 18 of 95 frozen entries have `content_sha256: null` — 17 `.png` plus `benchmarks/suite/results/suite_summary.md` — because `canonical_text` returns None for anything that is not JSON or CSV; for them the verifier's only comparison is raw bytes, so any regeneration is `CHANGED` and exits 1 | the collector's ceilings path; reproduced by `.venv/bin/python -c "…Counter(a['category'] for a in arts if a['content_sha256'] in (None,''))"` → statistical_experiment 16, suite_aggregate 2; extensions png 17, md 1 | **P3.5's single re-run cannot satisfy L1 as written.** `suite_summary.md` carries wall-clock seconds, so re-running the suite necessarily changes its bytes; L1 compares *content* digests, and a null content digest has no content to compare, so the only movement the lane can observe is a byte change on an artifact that holds no number | the digest was designed for the two formats that carry measurements; the aggregate markdown and the plots were folded into the same ledger later, with byte-hash as their only owner | declare the byte-only set in `tools/refactor_ceilings.json` as measurement-of-machine with the reason (which is exactly the escape L1 grants), and keep `sha256` byte comparison for them; then P3.5's expected movement list is derived, not remembered | P3.5's digest report shows content unchanged for every JSON/CSV artifact, and names the 18 byte-only paths as declared movers | 0 $ | `tools/refactor_ceilings.json`, the P3.5 digest comparison | high |
| V2-09 | registry-parity | **High** | the repository's only two-sided enumeration guard gets its independence from the filesystem glob, which D1 deletes: `test_artifact_metadata.py:698` discovers with `glob("experiments/*/run.py")` + `glob("benchmarks/*/*.py")`, asserts `len(on_disk) >= 15` **before** comparing to `MEMBERS`, and loads the suite module by path | `sed -n '698,725p' tests/python/test_artifact_metadata.py` | if the registry becomes the source of truth and the test reads the registry on both sides, L5 passes by construction — the anti-pattern §15 names — and the floor that today catches a narrowed glob disappears with the glob | parity was proved against the one artefact that could disagree with a hand-maintained tuple: the filesystem layout the tuple was written from | keep the sides independent after the move: one side enumerates importable task modules through the package's own module finder, the other enumerates the registry table, neither calls the other, and each prints what it enumerated; a floor statement survives as a corpus print | the test fails when an entry is added to one side only, and the two enumerations are shown to be computed from different sources | 0 $ | that one guard, `python/quantrisk/experiments/registry.py`, the suite runner | high |
| V2-10 | verification-instruments | **High** | 26 of the 172 declared plants edit a file under `scripts/`, and **23 of those anchor on `scripts/run_mutation_suite.py`'s own source lines**; the harness resolves `REPO_ROOT = Path(__file__).resolve().parents[1]` (`:73`) and joins every plant path onto it, so its destination must stay at depth 1 | `grep -c 'path="scripts/' scripts/mutation_plants.py` → 26; `grep -c 'path="scripts/run_mutation_suite.py"' scripts/mutation_plants.py` → 23; `sed -n '73,76p' scripts/run_mutation_suite.py` | moving the harness into `python/quantrisk/verification/` (depth 3) silently repoints `REPO_ROOT` at the package root and invalidates all 172 anchors at once — the failure mode Phase 30 §4(c) recorded six times, here in its largest form and caused by the move itself | plant anchors are literal source text in the file they mutate, which is what makes them precise, and the same property makes them brittle to a relocation | P3.2 re-keys all 23 harness anchors in the commit that moves the harness, then runs the full sweep and reads its own summary line as the proof; `PLANTS_PATH`/`REPO_ROOT` are computed once from a declared root, not from `__file__` depth | `172/172 planted defects were rejected by their guard.` printed by the sweep at the post-move commit, plus the anchor self-test green | 0 $ | `scripts/run_mutation_suite.py` → its destination, `scripts/mutation_plants.py` (23 anchors), 11 `experiments/` anchors | high |
| V2-11 | packaging-dx | **High** | a published study cannot find its own inputs once installed, and fails silently: `FIXTURE_ROOT = Path(__file__).resolve().parents[3] / "data" / "fixtures"` (`python/quantrisk/data/fixtures.py:27`), `available()` returns `[]` when that directory is absent, `data/` is outside `wheel.packages`, and there is no `MANIFEST.in` | `sed -n '27p;54,60p' python/quantrisk/data/fixtures.py`; `git ls-files \| grep -i manifest.in` → empty (second check: `find . -maxdepth 2 -name MANIFEST.in` → empty) | the real-data study is a published artifact whose input the wheel does not carry; the §11 installed-user proof says such a task must **fail loudly naming the missing path** — today it would report "no fixtures" and could be tempted to synthesise, which V1 §4 forbids | the data layer was built as a repo-root convenience with the cache beside the checkout; packaging was never a target for it | `available()` distinguishes "root absent" from "root empty" and raises with the path; the registry entry declares whether its task needs a packaged fixture; Phase 4's proof exercises exactly one offline study and one that must fail loudly | the installed-user proof shows a loud refusal naming the missing path, and never a fabricated dataset | 0 $ | `python/quantrisk/data/fixtures.py`, one new guard test, Phase 4's proof | high |
| V2-12 | packaging-dx | **High** | 10 of 14 studies compute their artifact directory as `Path(__file__).resolve().parent / "results"`; the other 4 pin `REPO_ROOT / "experiments" / <task> / "results"` with `REPO_ROOT = parents[2]` plus a `sys.path` insert — both forms stop meaning anything once the module lives in site-packages | `grep -l 'RESULTS = Path(__file__).resolve().parent / "results"' experiments/*/run.py \| wc -l` → 10; `grep -c 'RESULTS = REPO_ROOT' experiments/*/run.py` → 4 files | K2 freezes the artifact paths while D1 moves the code that derives them; without a fix every moved study would write into site-packages, and the manifest's 66 `statistical_experiment` entries would name files that no longer exist | the studies were written to sit next to their output, which is right for a repo directory and wrong for an installed module | the registry entry carries the artifact path (D3 already says so), the module receives the output root as a parameter, and the default is resolved from the working tree when there is one and from an explicit `--out` when there is not; no study may fall back to its own package directory | P3.3's per-task gate: the task's artifact is still written to the frozen repo path, its bytes' content digest unchanged, and `-m` invocation from a neutral cwd writes only where told | 0 $ | all 14 study modules, the registry, `tools/run_benchmark_suite.py` | high |
| V2-13 | packaging-dx | Medium | an installed user can run nothing: `[project.scripts]` exposes `quantrisk.cli:main`, whose `build_parser()` registers exactly `validate`, `benchmark`, `demo` with `add_subparsers(required=True)`; there is no `run` or `--list`, and no study is importable from the package | `grep -n "add_parser" python/quantrisk/cli.py` → 3 | §2's whole promise — "a user who has installed the package runs one command to list every published study" — is false today, and the README's reproducibility section is written for the maintainer's layout | the CLI was built as a validation harness, not a distribution surface | D6 adds `run` with `--list`, its output asserted against the registry by a test that shares no source with the registry's enumeration (V2-09's discipline), and the three existing subcommands asserted byte-identical | `quantrisk run --list` enumerated in a clean venv equals the registry; the three old subcommands' outputs unchanged | 0 $ | `python/quantrisk/cli.py`, one guard test, `docs/reproducibility.md`, `CONTRIBUTING.md` | high |
| V2-14 | verification-instruments | Medium | a **shipped** module shells out to git: `python/quantrisk/experiments/metadata.py:93-103` runs `["git", *arguments]` with `cwd=REPO_ROOT` and returns `None` silently when the root is not a repository | `sed -n '90,104p' python/quantrisk/experiments/metadata.py` | artifact fields produced by this function describe the checkout, so an installed run records an environment truthfully only where a `.git` exists; the silent `None` is the difference between a missing field and a missing claim | provenance was written when every producer ran in the checkout | keep the behaviour, make the absence declared: the field names the command that could not answer, and the Phase 4 identity proof (`L8`) prints `module.__file__` beside it | the installed-user proof shows the field either populated or declared absent, never silently empty | 0 $ | `python/quantrisk/experiments/metadata.py`, the Phase 4 proof | high |
| V2-15 | documented-claims | Medium | the move's documentation blast radius is ~195 path or command quotations over 8 files (`README.md` 4, `CONTRIBUTING.md` 8, `docs/reproducibility.md` 15, `docs/architecture.md` 6, `docs/validation_matrix.md` 27, `docs/interview_defense.md` 41, `docs/project_scope.md` 16, `paper/technical_report.tex` 80); `CONTRIBUTING.md` is policed by **no** claim inventory, and `docs/architecture.md` is policed only for path existence (`test_artifact_metadata.py:445`) | `grep -cE 'experiments/\|run\.py\|scripts/\|uv run python' <file>` per file; `grep -rn CONTRIBUTING tests/python/*.py` → empty (second pattern: `grep -rln "CONTRIBUTING" tests/` → empty) | P3.3/P3.4 re-derive prose in the same commit as each move, and two of those documents have no guard to tell them they missed one; the architecture document will go red on the first task moved, which is correct but must not be mistaken for a defect | inventories were extended document by document against real reds (the project's own rule), and these two never produced one | each move's commit re-derives the documents it touches and adds any new counted claim to its inventory in the same commit (§13 L10); `docs/architecture.md`'s layout section is re-derived wholesale in P3.4, not patched | the repo's claim-inventory guards green at the final commit, and the architecture document's paths all exist | 0 $ | the 8 documents, `CONTRIBUTING.md`'s first inventory entry, `docs/architecture.md` | high |
| V2-16 | security-ci | Medium | two CI/guard surfaces can certify their own input's absence, both verified by reading them: `clang-format` is invoked through `find … \| sort \| xargs uv run clang-format --dry-run --Werror` with **no `-r`**, so an empty glob runs the formatter with no files and reads stdin; and the offline lane's reference tool resolves through a `pytest.skip` fallback (`tests/python/conftest.py:82-92`), so a missing binary silently removes a whole comparison rather than failing it | `sed -n '37,40p' .github/workflows/ci.yml`; `sed -n '74,92p' tests/python/conftest.py`; `find cpp bindings tests/cpp \\( -name '*.cpp' -o -name '*.hpp' \\) \| wc -l` → 77 today, which is why the first is latent rather than live | the xargs form is one token from being a dead gate the moment a refactor empties a directory, and the skip is honest only while somebody reads the skip count | add `-r`; keep the reference-tool skip's declared sentence and have the collector's ceilings file record the skip set, so a growing skip list is visible rather than silent | the CI step names paths that exist at the final commit; the lane's skip list is printed by name in §12 | 0 $ | `.github/workflows/ci.yml`, `tests/python/conftest.py` | high |
| V2-17 | facts-protocol | Medium | D1's class table assigns only `experiments/<task>/run.py` to the package, but 9 of the 95 frozen commands are produced by `benchmarks/*/*.py`, so five producers would sit outside the registry that owns the command string | classify every `generated_by_command` in `evidence/manifest.json` by its target path and read the prefix — 4 `monte_carlo_validation.py`, 2 `benchmarks/pyportfolioopt/optimisation_validation.py`, 1 `path_dependent_validation.py`, 1 bare `benchmarks/quantlib/pricing_validation.py`, 1 `performance monte_carlo_speed.py` | read literally, the packet's P3.3 (14 commits) leaves `commands_not_module_path` at 9 forever and L4 can never pass; the ceiling would be met only by exempting the five, which is the exemption-hides-the-defect-class trap | apply D1's own instruction — members are "by role, not by count, derive the list in Phase 1". The benchmark validators are published studies by role, so the registry declares 19 tasks and P3.3 is 19 commits | the parity test compares the registry against a filesystem walk that recognises both layouts, and `commands_not_module_path` must reach 0 over all 95 entries in P3.5 | 0 $ | registry (5 extra entries), P3.3's commit count, `docs/architecture.md`'s layout section | high |
| V2-18 | facts-protocol | Medium | §7 step 6 prescribes `uv run --frozen python scripts/run_mutation_suite.py --list`, and §7 step 4's lane list names other pre-refactor paths; after P3.2b those commands exit 2, because the harness is `python/quantrisk/verification/runner.py` | the gate driver ran §7 step 4 verbatim and reported `plant-list rc=2`; re-running the same lane as `uv run python -m quantrisk.verification.runner --list` gives rc 0 and 172 lines | a session resuming from §7 literally will read its own baseline as broken, and the easiest way to "fix" that red is to skip the lane — which is §15's "a gate stopped running while the lane stayed green" | the prompt's command list was written against the tree it was approved on and never scheduled to be re-derived, because editing it needs maintainer approval and §4.4's leak test | the driver's lane list is now the post-move form, and this section's §9 entry records which §7 commands were measured where | 0 $ | `REFACTOR_PROMPT.md` §7 steps 4 and 6, pending approval — not edited in this commit | high |

| V2-20 | artifact-reconciliation | **High** | studies write the **code path that produced a figure** into the artifact body: `experiments/restrike_gamma_map/run.py:777` records `"source": "experiments/stress_testing/run.py:run_linearisation"`, `experiments/two_factor_error_bound/run.py:437,743` do the same, and nothing asserts them — the two
lines first read as assertions are the fake-checkout file sets in
`tests/python/test_second_book_crossing_map.py:371` and `test_fifth_order_crossing_map.py:397`, while
what does compare them is the replay guard `_assert_same_result`, which walks `.source` leaf by leaf | `grep -rn '"source": "experiments/' experiments/*/run.py`; `grep -n "stress_testing/run.py" paper/technical_report.tex` (line 1378 quotes it as the study's prose too) | `source` is **not** in `VOLATILE_KEYS`, so it is hashed into `content_sha256`. The moment the cited file moves, the honest regeneration changes the digest of artifacts in the `statistical_experiment` category — and L1 as written permits movement only in categories declared machine-measurement, so **P3.5's single re-run would halt the lane** on a provenance edit, or the absorb-commits would be forced to leave stale paths that name files which no longer exist | the artifacts conflate "which number" with "which file computed it", and the second half was written when the file was the only name the code had | options and their costs, for adjudication before P3.5: (i) re-express provenance as a registry reference (`stress_testing:run_linearisation`), re-derive once, and declare that named field's movement in the ceilings file with its reason; (ii) add `source` to `VOLATILE_KEYS`, which weakens a gate and needs an explicit yes; (iii) re-run per absorption commit, which breaks D5's one re-run and multiplies volatile-field noise | whatever is chosen, the digest report must enumerate every entry whose content moved and its reason, and the replay guard must normalise the citation to the registry reference — narrowing a comparison, not deleting one | 0 $ | the 2 studies' 3 provenance strings, the shared replay guard in `tests/python/test_two_factor_bound.py`, 3 frozen artifact fields, `evidence/manifest.json` (rebuilt by its builder), `paper/technical_report.tex` line 1378, the ceilings file | high |

| _(the low-severity hygiene from lane 4 — 24 `spec_from_file_location` sites in `tests/python/` that switch to imports as their targets move — is carried in the commit sequence rather than as its own finding; V2-19 is deliberately absent because it would restate V2-04)_ | | | | | | | | | | | |

| V2-21 | citation-resolution | Medium | `paper/technical_report.tex` carries 315 `\src{}` / `\srcin{}` repository-path citations (a brace pass over the tex that skips only the macro's own definition lines) and **no guard proves any of them resolves**. Six named files that do not exist at this commit's parent: four `experiments/<task>/run.py` for studies the lane had already absorbed (lines 1475, 1510, 1539, 1550), this study's own line 1401, and `scripts/derive\_fifth\_order\_partials.py` at 1530 -- the last created by P3.2's own move five commits back. The first four survived because §11 step 9's probe matched the plain spelling while LaTeX writes `fourth\_order\_crossing\_map` | `git show HEAD:paper/technical_report.tex` through the brace pass: 315 read, 6 unresolved; the same pass over this commit's tex reads 315 and resolves 315 | the report is the artifact a reader opens, and a citation to a file that is not there is the defect class V2-20 just declared for `source` fields inside artifacts -- with the difference that nothing here can see it, because what *is* guarded over the paper is numeric, not structural | the claim inventory keys on numbers and counted nouns; path existence is guarded for `docs/architecture.md` alone (`test_every_path_the_architecture_document_declares_exists`), and nothing extended that loop to the paper | extend that same loop-guard to the paper: parse the tex for `\src{}` / `\srcin{}`, un-escape `\_`, drop any `:line` suffix, resolve each against `checkout_root()`, and keep an explicitly named exemption list for dated records (`docs/phase_reports/**`, `docs/release_notes_v1.*.md`, the numbered findings of `docs/integrity_audit.md`) rather than a pattern that silently absorbs them | the guard reddens when one cited path is renamed -- proven by the falsification probe on a single citation, with the enumerated count and the exemption set printed in the failure. The pass that wrote this row already does the resolution half and is the seed for it | 0 $, one commit | `tests/python/test_artifact_metadata.py` plus the fifteen quotations of the test-count pair (the same cascade any added case pays), `paper/technical_report.tex` read-only | high -- measured at absorption 7, where six stale citations were found this way and all six re-derived |

| V2-22 | guard-denominator | **High** | `test_every_registered_experiment_is_named_in_the_report` asks whether the report names every registered experiment, and built its denominator as `{experiments/<dir>/ for member in suite if member.script.startswith("experiments/")}`. P3.3a made `member.script` a property over the registry, so each absorbed task started reporting `python/quantrisk/...` and **fell out of the filter** -- six commits later the guard checked 7 of the 14 studies under `experiments/`, while passing every run and keeping its own plant green | set difference between the registry's artifact directories and the set the guard constructs: `dropped out of the guard: fifth_order, fourth_order, restrike, second_book, sixth_book, stress_testing, two_factor` | a gate that lost half its coverage is the L3 failure this lane is not allowed to have caused, and it caused it without touching a `skip`. The report can now omit any absorbed experiment and stay green -- and the plant that exists to catch exactly that was anchored on the stale citation, so it proved the *old* denominator only | the guard keyed its population on the shape of the pre-refactor path rather than on the registry, and the refactor changed that shape one task at a time -- which is precisely the case V2-09 registered for the disk-to-member guard, where the same trap was avoided by walking both layouts and printing each pattern's count | fixed in absorption 7: the denominator comes from `Task.artifact` parts, and the token carries no trailing slash so `experiments/<dir>/run.py`, `experiments/<dir>/results/...` and `python/quantrisk/experiments/<dir>` all name the study. The plant was re-keyed to the new citation and proved to fire by applying it in-tree (guard rc 1), restoring under a SHA-256 check (`b70cca9ac01e`) and seeing rc 0 again | the two other prefix classifiers -- `tests/python/test_task_registry_parity.py:35` and `tools/inventory_orphan_code.py:332` -- were read and are layout-safe, which is how `filesystem_units` reaches 19 with 7 units in the package | 0 $, carried by absorption 7's commit | this one guard, one plant anchor, `paper/technical_report.tex` read-only | high -- measured, fixed and negative-controlled at absorption 7 |

| V2-23 | artifact-reconciliation | Medium | `content_digest` waives the keys in `VOLATILE_KEYS`, which covers `environment` -- but four committed artifacts record the **package version outside** that block, under `oracles.versions.quantrisk` or `oracle.versions.quantrisk`, and neither container is in the set. The replay guards already know this: `tests/python/test_two_factor_bound.py` waives `oracles` by name in its own comparison list. So an artifact's *content* hash moves when the version moves, with no number in the study changing, and P3.5's L1 digest report would have to explain a difference that is pure release metadata | walk every committed artifact through `strip(VOLATILE_KEYS)` and keep paths ending in `quantrisk`: four hits -- `linearisation_error_bound.json`, `two_factor_bound.json`, `var_backtesting_validation.json` all at 1.8.0, `real_data_risk_study.json` at 1.9.0, each under a `.or…cle.versions.quantrisk` path that survives the waiver | `quantrisk_version` is volatile *information* under an ad-hoc key name, and the two instruments that compare artifacts -- the digest and the replay guard -- disagree about it. That disagreement is the finding, not a residual to caveat: one of the two is wrong about what an artifact's content is | the version block was named study by study in Phases 2 to 13, before `VOLATILE_KEYS` existed, and the set grew by listing what each phase happened to notice rather than by a rule about environment | decide at P3.5 with the other declared movements: either add the two container spellings to `VOLATILE_KEYS` with the reason recorded in `tools/refactor_ceilings.json`, or move the field inside `environment`, where it is already waived. The second is a producer change to four studies and re-derives their artifacts; the first is one line and a declaration. Neither is this lane's call to make silently | whichever is chosen, the digest report must not enumerate these four as "numbers moved", and the waiver must live in one place -- the replay guard's local list is deleted or replaced by the shared set, not duplicated | 0 $ | `python/quantrisk/experiments/evidence.py`'s set, four artifacts, the replay guard's local waiver list, `evidence/manifest.json` digests | medium -- population measured, instrument disagreement read, the fix is a P3.5 decision |
| V2-24 | installed-surface | **High** | `quantrisk run --list` advertises 19 registered tasks to an installed user, and 15 of them do not run from a wheel: measured on `3f5245b` through `build/p41-surface.sh` (clean venv outside the checkout, empty extras, neutral cwd), 4 pass (`fifth_order_crossing_map`, `linearisation_error_bound`, `mc_speed`, `second_book_crossing_map`), 8 die on `No module named 'matplotlib'`, 2 on `scipy`, 1 on `cvxpy`, 3 exit 2 inside the QuantLib validators, and 1 (`sixth_book_crossing_map`) raises `RuntimeError: ... is not inside a QuantRisk++ checkout` because it validates against the committed fifth-order artifact | the census runs every id through the installed CLI and records each exit code and last line; the wheel resolves inside the venv (`in-checkout: False`), so the failures are the install's, not the laptop's | the list is a promise, and a promise that holds for 4 of 19 is the class of defect this register exists for: a reader follows the documented command, gets a `ModuleNotFoundError` naming no remedy, and cannot tell a broken install from an unsupported task | optional extras were introduced as a *test* concern (`oracles` keeps CI offline) and the studies that draw figures grew a hard dependency on `plot` without any surface naming that; the registry owns paths and invocations but was never asked to own requirements | declare each task's requirement set in the registry, derived-and-pinned against the imports its module tree actually makes (AST, not a second hand list), and let `quantrisk run <id>` name the missing extra from that declaration rather than from a traceback | `tools/verify_installed_surface.py` classifies all 19 and a guard compares its classification with the declaration both ways, so a task that declares `base` and fails -- or declares `plot` and runs -- reddens | 0 $ | `python/quantrisk/experiments/registry.py`, `python/quantrisk/data/fixtures.py` (the path shape), `tools/verify_installed_surface.py`, one plant, `docs/reproducibility.md` | high -- the fix touches the surface P3.6 froze, so the `run --list` contract must be widened deliberately, not as a side effect |
| V2-25 | gate-silence | Medium | `tests/python/test_linearisation_bound.py:23` bound the registry with `pytest.importorskip`, and it is the **only** skip-family marker added anywhere in the V2 range. That module's guard is line 346: it asserts the published artifact's recorded `command` equals the registry's live `invocation`. Under the marker, a registry that has been renamed or deleted makes the assertion *skip* -- so the guard against a stale command goes quiet in precisely the state it exists to catch. The skip is not needed for the purpose its neighbours have: the oracle-gated modules at `tests/python/test_pricing.py:21` and twelve like it skip because a distribution the `dev` group does not install is absent, and line 22 of this module already skips it when the compiled package is missing. Binding the registry by name adds no environment in which the suite legitimately knows less; it adds only the environment in which it says nothing | `git diff 7d4f656..HEAD` filtered to `pytest.(skip\|skipif\|xfail\|importorskip)`: one added line, landed by `211bc3f` (absorption 13); `grep -rn importorskip tests/python/` prints the family it joined, and `git log -S` names the commit | L3 is "no gate weakened", and its predicate asks each added marker for a declared intent. This one had none written, and its effect is to make a red unreadable rather than to make it green in an environment that cannot run -- the difference between the two is what the audit was for | the marker was copied from the line above it while absorption 13 was switching the study's path handling to the registry; nothing re-read whether the second skip was load-bearing | bind it inside the test that uses it. A module-level `from quantrisk.experiments import registry` would sit after the `importorskip` and read as E402, and a `# noqa: E402` would be the same silence written in a different font. The module keeps the skip it already had (`quantrisk` absent), and the registry's absence becomes an error rather than an absence of evidence | measured after the change: 13 cases pass in the dev tree, the offline probe still collects **490** with the same 4 module skips and 0 collection errors, `ruff` and the formatter are green, and re-running the L3 filter over the range returns no added marker. The change was falsified the way the finding describes: with `sys.modules["quantrisk.experiments.registry"] = None`, the case fails with `ModuleNotFoundError: import of quantrisk.experiments.registry halted`, where before it skipped | 0 $, one line | `tests/python/test_linearisation_bound.py`, this row, one dated entry | high -- both environments were re-measured, and the marker's whole behavioural difference was tested rather than argued |
| V2-26 | facts-protocol | Low | §7 step 4 calls its command block "the CI lanes, runnable offline on a development machine", and after V2-16 one line of it is no longer the lane: the block still prints `find ... \| sort \| xargs uv run clang-format --dry-run --Werror`, the form that passes when the corpus is empty, while the step in `.github/workflows/ci.yml` refuses an empty enumeration before it pipes anything. A reader who runs §7 gets a different guarantee from the one the lane gives, which is the exact divergence §4.4's precedence rule is written about | `sed -n '344,359p' REFACTOR_PROMPT.md` against `sed -n '37,48p' .github/workflows/ci.yml`; no guard reads the prompt's block, so nothing reddened | the prompt is the definition of "green" for L3 and L13, and a recipe that lags the lane makes those laws cite a check that no run performs -- the same shape as V2-18, which this lane did fix | V2-16 changed the lane from inside a fix commit, and the document that describes the lane is policed by nothing: the verbatim-invocation guard added at P4.4 compares `CONTRIBUTING.md` with CI, and §7 was never in its corpus | replace the two-line form with the three-line enumeration-and-refusal the step runs, and state the ratchet reading the growth touches (§1–§3 plus §6–§15 measure 431 lines against V1's 1,732, so one line is not a licence question) | the block and the step now differ only in how the refusal is spelled (`test -n ... \|\| exit 1` against the step's `if [ -z ... ]`), and in the `--frozen` flags every other line of §7 already differs by. Both were executed on this machine: the three-line form enumerates **77 files** and exits 0, and macOS' `xargs` accepts `-r` and ignores it, which is harmless precisely because the refusal above it makes an empty list unreachable | 0 $, one prompt line group | `REFACTOR_PROMPT.md` §7, this row, one dated entry | high -- both texts read in the same command, and the ratchet measured rather than assumed |
| V2-27 | evidence-declaration | Medium | V2-08 asked for the 18 manifest entries that carry no `content_sha256` to be **declared** in `tools/refactor_ceilings.json` before the single re-run, and the declaration never landed: the file has no byte-only key, note or movement, while the manifest still holds **18** such entries (17 `.png` plus `benchmarks/suite/results/suite_summary.md`) measured at `e696472`. What retired the risk instead was the re-freeze itself -- P3.5's `--require-all` run rewrote the bytes and the builder re-hashed, so nothing halted. And the number that was supposed to certify the declaration matched a different set: V2-08's 18 null-digest entries and the digest report's **18 with content movement** are unrelated populations sharing a count, which is exactly how a done-when gets read as satisfied | `.venv/bin/python` over `evidence/manifest.json`: `entries: 95, null content digest: 18`, `Counter({'.png': 17, '.md': 1})`; the ceilings file's top-level keys read in the same command -- `schema, purpose, source_of_readings, baseline, ceilings, notes, declared_movements`, none of them byte-only | L1's exemption is a licence to ignore byte changes on 18 artifacts, and a licence with no enumerated holder is the class this register keeps finding: the gate passes because the thing it exempts was never named, and a count is the one shape of agreement that cannot tell two different 18s apart | the blocking risk was real, and the phase that removed it removed it by re-freezing, so the absence of a halt read as the presence of the declaration. §14 covers a declared exemption; it does not cover an exemption inferred from an exit code | add `byte_only_evidence` to the ceilings file with the census **by extension** (`.png: 17`, `.md: 1`) and the criterion that produces it, and make the manifest guard compare the declaration with the manifest in both directions, printing each side -- so a drift reddens instead of licensing byte changes nobody reads | measured: the guard passes on the declaration as written; deflecting `.png` to 18 reddens it with `the manifest holds no content digest for {'.png': 17, '.md': 1} by extension, while tools/refactor_ceilings.json declares {'.md': 1, '.png': 18}`, and the file was restored byte-identically (`327e06eee698`); `byte-only-evidence-declaration-drifts-from-the-manifest` carries the mechanism into the sweep, and the inventory moves **181 -> 182** with the rehearsal annotation and its own anchor re-keyed in the same pass | 0 $, one key plus one clause | `tools/refactor_ceilings.json`, `tests/python/test_artifact_metadata.py`, `python/quantrisk/verification/plants.py`, `docs/interview_defense.md`, this row | high -- both populations measured, the drift falsified, the restore proven |
| V2-28 | lane-coverage | **High** | §7 step 4 introduces its fenced block with "These are the CI lanes, runnable offline on a development machine", and one command in it has never been executed by a lane: `uv run --frozen python -m tools.verify_evidence_manifest` appears in the block and nowhere in `.github/workflows/ci.yml`, which runs `tools.inventory_orphan_code` and `tools.run_benchmark_suite` and no verifier at all. The evidence chain is the repository's answer to "how do I know these numbers are the ones the repository produced", and for the whole of V2 it was gated only where somebody remembered to type the command -- a push that corrupted a committed artifact would have been green | set difference of the `-m tools.*` invocations in the step-4 block against those in the workflow's steps, read from the two files in one command: documented `['.inventory_orphan_code', 'verify_evidence_manifest']` (as `tools.` names), executed `['inventory_orphan_code', 'run_benchmark_suite', ...]`, and the difference is exactly `tools.verify_evidence_manifest`; no guard read either file for this before V2-28 | L1, D5 and K4 are all claims about the manifest, and the lane that is supposed to hold them is the one that never opens it. §13's L13 says a lane verified on no runner is "unverified, not green" -- this is the stronger case: a lane that exists in no runner | add a step named `evidence manifest` running the module path, and extend the existing CI-shape guard with a clause that takes the step-4 block and the workflow as its two sides, refuses an empty documented set, and prints both enumerations on failure | the verifier exits 0 on a `git archive HEAD` export (`Evidence is intact.`, nothing on disk outside the manifest), so the new step cannot be the first run that fails; deflecting the module name in ci.yml reddens the guard with both sets printed and the file came back byte-identically (`f5b467a2e492`); `ci-lane-stops-running-a-command-the-prompt-calls-a-lane` carries it into the sweep and the inventory moves **182 -> 183** with the rehearsal annotation and its own anchor re-keyed | 0 $, one step plus one clause | `.github/workflows/ci.yml`, `tests/python/test_artifact_metadata.py`, `python/quantrisk/verification/plants.py`, `docs/interview_defense.md`, this row | high -- both sides enumerated, the export proven, the drift falsified |
| V2-29 | lane-coverage | Medium | `quantrisk validate` -- the CLI's seven-check smoke test over the installed build, the surface D6 froze byte-for-byte because it is what an installed user can run -- is executed by no CI job and claimed by no lane. `grep -n validate .github/workflows/ci.yml` matches nothing; §7 step 4's block does not list it either, so V2-28's documented-lane clause cannot see it: that clause compares `-m tools.*` module paths, and `validate` is a console script nobody claimed. The only instrument that runs it is `tools.verify_installed_surface.py`, whose ceiling row declares it dev-only and SKIPs on the runner | three corpora read in one command: the workflow's step list (no `validate`), `pyproject.toml`'s `[project.scripts]` (the CLI exists), and the local reading `7/7 checks passed` | a build that compiles, passes ctest 204/204 and passes the suite, but breaks the public smoke surface, ships green. This is V2-28's class one step wider: not a document that lagged a lane, but a lane that was never written for a surface the package advertises | found at Phase 5, after the Phase 3 queue had closed; the series' remaining authorised scope was the report and the release, so it is registered and handed rather than started and left half-done | add a `validate` step after the editable install in `build-and-test`, and extend the CI-shape guard to name the public CLI surface the lane exercises against the subcommands `[project.scripts]` declares, so a declared command run by no step reddens with both sets printed | the step is green on the runner and the new clause is rejected by its own plant (dropping the step reddens it); inventory 183 -> 184, the pytest pair unmoved | 0 $, one step plus one clause plus one plant | `.github/workflows/ci.yml`, `tests/python/test_artifact_metadata.py`, `python/quantrisk/verification/plants.py`, `docs/interview_defense.md` | high -- the absence measured in three independent corpora, not inferred from one grep |

One investigator's claim was **refuted by reading the code** and is not carried: that
`test_artifact_metadata.py:917`/`:927` compare a glob against the README with no floor. They do have one —
`assert listed, "no rows were read out of the experiments table"` and
`assert claim, "README.md no longer states the experiment count"` — so both-sides-empty goes red, not green.
The record of the lanes is `build/v2-phase1-lanes.md`, which marks every row re-run here with `[V]`.

## 7. Liveness of the laws, as of Phase 0

§13's table is produced at the end of Phase 1, after each `check:` has been executed. What Phase 0 can
already settle, and what it cannot:

| Law | Status at Phase 0 | The reading that decided it, or why it cannot be read yet |
|---|---|---|
| L3 no gate weakened | ACTIVE | the §2 table's rc=1 is a gate that fired; nothing in this lane adds a skip, and the skip delta in §3 is the runner's declared `latexmk` skip, not a new one |
| L6 no bootstrap hacks | ACTIVE, unmeasured | the census is the collector's; the 63-file corpus outside the package is the denominator §4.3 demands be printed |
| L10 counted claims owned | ACTIVE | the repository's own inventory guards pass inside the 470-test lane measured here |
| L12 zero external spend | ACTIVE | no dependency added; the export was built with `--frozen` from the committed lock |
| L13 baseline purity | ACTIVE | this file's §1 names the revision **and** the environment per lane, taken from a single export of a CI-verified revision, with no foreign work in it |
| L1, L4, L5, L7, L8, L9 | VOID until their precondition exists | L8 is partially exercised (§1's identity probe) but its check is the Phase 4 wheel proof; L1/L4/L5/L7/L9 require §5's architecture steps |
| L2, L11 | ACTIVE from the next commit | findings now exist |

## 8. How to resume this lane

1. `git fetch && git log --oneline -1` — if `origin/main` moved, re-read this file's §1 against the new
   head before trusting any stored exit code.
2. Re-run §7 step 4 in a fresh detached export, exactly as §1 describes — **except** that two of its
   commands name paths this lane has already moved (V2-18): the plant inventory is
   `uv run python -m quantrisk.verification.runner --list`, and any `scripts/…` invocation in that list
   is the pre-refactor spelling. If a lane is red that this file recorded green, that is a finding, not
   noise, and it is entered in §6 before anything is fixed.
3. Write `tools/inventory_orphan_code.py` (one collector, nothing else), run it, read `§4`'s three
   premises from its snapshot, and append the readings to §9 of this file in the same commit that adds the
   ceilings file `tools/refactor_ceilings.json`.
4. Phase 1 diagnosis in §8's lanes, findings in §6's schema, then **stop at §9's approval gate**: silence
   is not approval.

## 9. Dated entries

### 2026-10-20, the collector and the premise readings (`tools/` + this section)

The instrument is `tools/inventory_orphan_code.py`, invoked as `uv run python -m
tools.inventory_orphan_code`, writing `build/orphan_inventory.json` (gitignored telemetry). The policy
file is `tools/refactor_ceilings.json`, and `--check-ceilings` now *compares* rather than prints: at
this revision it exits **1** with four named violations — bootstrap 10, by-path sites 19,
commands-not-module-path 95, commands-unrunnable-from-the-root 43 — and two oks
(`external_spend_usd` 0, `tracked_python_files_in_no_static_check_bucket` 0). Its two-sided key check was
proven to fire by declaring a key the collector does not compute and reading the failure back:
`FAIL ceilings file declares 'zzz_not_measured' but the collector computes no such metric`, the file
then restored byte-identical (`diff -q` → identical). **It is deliberately not a CI lane yet**: §16
requires the committed suite green at every commit, and a ceiling that measures the debt this lane exists
to remove is red by construction until P3.4/P3.5 clear it. The key that must not rot is the flip — three
ceilings carry `may_be_unmeasured: true` today (registry parity, plant verdict, installed identity), and
each one has to be flipped to measured, in the phase that makes it measurable, or the checker's own
absence rule reports it.

All three premises are **ACTIVE**, and one of them is active for a reason the prompt did not state.

- **P1 — confirmed, with a different cause.** `git ls-files` outside `python/quantrisk` is 63 files:
  10 inject a path into `sys.path`, 12 load a file by naming its path, 35 import the package normally,
  6 reach nothing. Every one of the ten injections adds the same directory, `<root>/python`, and the
  editable install already puts the package there: from `cwd = /`, `.venv/bin/python -c
  "import quantrisk; print(quantrisk.__file__)"` resolves inside the checkout, so those ten lines are
  dead weight — which is what lets L6's ceiling be zero rather than "one declared bootstrap site". The
  live coupling is elsewhere. Deleting the bootstrap line from a scratch copy of
  `experiments/sixth_book_crossing_map/run.py` and importing it from `/` does not fail on `quantrisk`;
  it fails on `FileNotFoundError: …/experiments/fifth_order_crossing_map/run.py`, because that study
  loads a *published sibling study* at import time — and does so on purpose:
  `experiments/fourth_order_crossing_map/run.py:104` says the phase-15 module "is the definition of the
  book… loading it rather than copying four functions out of it is what makes 'the same truncation plus
  the order-four terms' a statement this file cannot quietly break". The graph, read off the 14 studies
  that carry a `run.py`: **7 edges over 6 studies** — `stress_testing ← restrike_gamma_map ←
  fourth_order_crossing_map ← second_book_crossing_map ← fifth_order_crossing_map ←
  sixth_book_crossing_map`, plus `stress_testing ← two_factor_error_bound` — and the other 8 studies are
  independent. Four of the seven loads run at module import time, so an installed package would fail on
  *import*, not on run. The refactor's real problem is therefore not that scripts cannot find the
  package — it is that **studies find each other by repository path**, and a repository path means
  nothing inside a wheel. Finding **V2-02**, High.
- **P2 — confirmed and quantified in §4 and finding V2-03.** The collector's own census is the policy
  now, and it reads 52 resolvable, 16 annotated, 15 bare-filename-does-not-exist, 11 mangled, 1 with no
  interpreter prefix, and **zero** in the canonical `python -m` form.
- **P3 — confirmed, lopsided rather than absent.** The two-sided construction holds: mypy reports 23
  source files and independent enumeration of `python/quantrisk` finds 23, so the instrument is not
  lying about its own corpus. Ruff's resolver log admits all 86 tracked Python files (and 112
  non-Python ones — the markdown that V2-05 is about), and `tracked_not_admitted_by_ruff` prints empty,
  so the zero in the "uncovered" bucket is a measurement, not an absence. But the split is 23 files with
  both tools against 63 with ruff only, and those 63 include every study, every tool script and the
  mutation harness. Finding **V2-06**, Medium.

Two readings this session owes rather than hides. The `--check-ceilings` comparison is enforced only by
the collector's exit code; no test in `tests/python/` runs it yet, so nothing stops it being deleted
from a CI step without anything noticing — that belongs to P3.7's gate, and it is the reason this entry
says *not a CI lane yet* in as many words. And the plant verdict key reports `None` even though the last
full sweep printed `172/172` on `58b6c22`: the sweep's line is the only acceptable evidence and it was
read on a different revision, so the collector refuses to launder it.

### 2026-10-21, Phase 1 complete — the §9 gate packet

The survey §6 requires is written into `docs/ecosystem_research.md` §10: seven candidates read in their own
repositories at a named ref, each mechanism cited to the file that carries it, every cited URL opened
rather than constructed, and the negatives kept as evidence — `Riskfolio-Lib`'s `linters` job installs
requirements and lints nothing, which is the failure mode this lane is one token from. Two §5 decisions
change on that evidence, and both change because of a finding measured here rather than a fashion. **D4′**:
the registry owns the canonical *prefix* and the producer appends the argv it actually received, because a
registry that templates the whole string would erase `--paths 200000`, and a recorded command carries
exactly such a flag. **D3′**: a registry entry validates itself against a declared key set, and discovery
that cannot resolve is a build failure rather than a warning. No new dependency — the boundary contract the
survey admires (kedro's `[tool.importlinter.contracts]`, read at `pyproject.toml:176-222`) is implemented as
a hand-written guard over the AST walk the collector already performs.

**Findings ranked by impact × effort × risk.** "Blocking" means it must be settled before the first Phase 3
commit, not merely during it.

| rank | id | severity | why it ranks here | effort | risk |
|---|---|---|---|---|---|
| 1 | V2-08 | High | **blocking.** L1 cannot be satisfied as written: 18 of 95 entries have a null content digest, so their only owner is a byte hash, and the mandated single re-run necessarily moves `suite_summary.md`. Decide before the run, or the run halts the lane on an artifact that holds no number | declare a set in the ceilings file | cheap to declare, fatal to discover late |
| 2 | V2-07 | High | **blocking.** `command` is a `VOLATILE_KEY`, so no existing gate can disagree with a reproduction command that names nothing; L4 needs a guard that does not exist yet, and premise P2 is exactly this | one guard plus one plant | low |
| 3 | V2-09 | High | **blocking.** If the registry becomes both sides of L5's parity test it passes by construction, and today's guard draws its independence from a glob D1 deletes | shapes P3.1 | high if discovered after the move |
| 4 | V2-10 | High | 23 of 172 plants anchor on the harness's own source lines and `REPO_ROOT` is `parents[1]`; a deeper destination silently disarms every plant | re-key inside the move commit, prove by sweep | high — silent by nature |
| 5 | V2-12 | High | 10 studies take their artifact directory from `__file__` and 4 from `parents[2]`, against a K2 that freezes those paths | per task in P3.3 | medium |
| 6 | V2-02 | High | 7 sibling-study edges over 6 studies, 4 of them at import time; this fixes the absorption order rather than a directory listing choosing it | per task in P3.3 | medium |
| 7 | V2-03 | High | 43 of 95 recorded commands are unrunnable; D4′ plus P3.5's re-derivation closes it | in P3.5 | medium |
| 8 | V2-11 | High | fixtures are not in the wheel and `available()` answers `[]` instead of naming the missing path, so the installed-user proof would otherwise be a lie | code change in P4.1 | medium |
| 9 | V2-13 | Medium | the mission's user-facing claim is false today: three subcommands, no way to run a study | P3.6 | low |
| 10 | V2-15 | Medium | the documentation blast radius, including two living documents no claim inventory covers | per-commit re-derivation | medium |
| 11 | V2-06 | Medium | 63 of 86 files are type-checked by nothing | P3.7 | low |
| 12 | V2-05 | Medium | the formatter census counts prose, and an audit record explains a spread by machine rather than by file set | dated clause plus census | low |
| 13 | V2-16 | Medium | `xargs` without `-r`; a reference-tool skip that can quietly remove a whole comparison | one-token CI change | low |
| 14 | V2-14 | Medium | a shipped module shells out to git and returns `None` silently off-repo | P4.1 | low |
| 15 | V2-04 | Low | §7 step 5's "two files" is three | record | none |
| 16 | V2-01 | Low | the prompt's own step-3/step-8 ordering | record | none |

**Proposed Phase 3 sequence** — one line per commit: finding → change → verification. Each commit's gate is
the full §7 suite plus the named check; `S` marks a commit after which a ceiling key must move.

| # | commit | finding → change | verification |
|---|---|---|---|
| 1 | P3.1a | V2-09/D3′ → `python/quantrisk/experiments/registry.py` with a declared key set, a canonical-prefix builder, artifact path and category; an unresolvable entry raises | L5's two-sided test lands **in this commit**, one side from the module finder and one from the registry table, neither calling the other, each printing what it enumerated; full suite |
| 2 | P3.2a | V2-10 → `scripts/mutation_plants.py` to `python/quantrisk/verification/plants.py`; the harness's `PLANTS_PATH` follows; every by-path loader of the plant module updated | anchor self-test green; full suite; the sweep is not yet run |
| 3 | P3.2b | V2-10 → harness to `python/quantrisk/verification/`, with the root declared rather than inferred from `__file__` depth; re-key its 23 self-anchors in the same commit | `--list` still enumerates 172; full suite |
| 4 | P3.2c | V2-10 → `scripts/derive_fifth_order_partials.py` to verification; re-point the 11 `experiments/` anchors P3.3 invalidates | **the full sweep, once, at this commit**, its own summary line as the proof; L7 recorded |
| 5–18 | P3.3 ×14 | V2-02 and V2-12, **one study per commit in the measured order** `stress_testing`, `restrike_gamma_map`, `fourth_order_crossing_map`, `second_book_crossing_map`, `fifth_order_crossing_map`, `sixth_book_crossing_map`, then the 8 independents | each: registry entry added; `run(argv) -> dict` plus a thin `__main__`; the bootstrap line dies; sibling loads become package imports; its tests switch from path-load to import; command-string assertions become the canonical invocation **declared as an intent change in the message**; the artifact still lands on the frozen repo path; full suite |
| 19 | P3.4a | V2-15 → `tools/` receives the 11 repo scripts; the suite runner consumes the registry; the CI step's path changes in the same commit | the survey's "guard the CI file" test; full suite; `S: bootstrap_sites → 0` |
| 20 | P3.4b | V2-16 → `xargs -r`, the reference-tool skip's declared sentence, ceilings corpus prints | full suite |
| 21 | P3.5 | V2-03, V2-07 and V2-08 → declare the byte-only artifact set; **the one** suite re-run; the builder re-hashes from registry-derived commands; the verifier proves nothing else moved; re-derive every document that quotes a moved path | L1's digest report: which categories moved, which could not, matched against the ceilings file; `S: commands_not_module_path → 0`, `commands_unrunnable_from_the_root → 0` |
| 22 | P3.6 | V2-13 → CLI `run` with `--list`; the three existing subcommands byte-identical | `--list` asserted against the registry by a test sharing no source with its enumeration; old outputs compared byte for byte |
| 23 | P3.7 | V2-06 and V2-05 → mypy targets extended to the destination modules and `tools/`; the census written into the ceilings file; a dated correction to `docs/integrity_audit.md` 62(d) | full suite including the extended `mypy`; the uncovered bucket prints what it counted and stays structurally able to fail |
| 24+ | Phase 4 | V2-11 and V2-14 → wheel, clean venv, neutral cwd, identity asserted; a loud refusal naming the missing fixture; documentation coherence; dead-glue deletion; the canonical invocation in the contributor guide | §11's four items, each with its own reading |

**Declared blast radius**, derived from the findings rather than guessed: 14 study modules and their 14
registry entries; 11 `scripts/*.py` into `tools/`; 3 verification instruments; **21** test files that load
code by path and **9** that assert a command string; **37** plant anchors naming a path that moves (26 under
`scripts/`, 11 under `experiments/`); `.github/workflows/ci.yml`; `pyproject.toml` for mypy targets only;
nine living documents carrying the path or command quotations counted per file in V2-15; the 95 artifact
`command` fields, regenerated by their producers and excluded from content digests by design (V2-07); and
`evidence/manifest.json`, rebuilt by its builder and never hand-edited (K4). **Dated records are outside
this radius deliberately:** `docs/phase_reports/*`, the release notes and the release bodies keep the paths
they were written against, because they are records of a run rather than instructions for one.

**Not proposed:** moving any artifact path (K2), touching `cpp/`, `bindings/`, `CMakeLists.txt` or
`CMakePresets.json` (K1), changing a tolerance or a formula (K5), adding a dependency (L12), or a new
manifest field. `docs/ecosystem_research.md` §10 records the field gaps the survey found — `seed`,
`config_hash`, a quarantined state — as V3 candidates, each with the reason it was declined in this lane.

### 2026-10-21, the §9 gate: approval, one scope correction, and where this lane commits

The maintainer approved the packet in full — the ranking, the ceilings dispositions for V2-08 and V2-07,
the D3′/D4′ amendments, and the flow deviation that runs the 172-plant sweep once after P3.2c rather than
after each of its three moves. That approval is the reason Phase 3 code exists; nothing in Phase 3 was
started on the standing authorization alone.

One scope fact the packet undercounted, found while writing the registry rather than assumed: D1's class
table names only `experiments/<task>/run.py`, but **9 of the 95 frozen commands are produced by
`benchmarks/*/*.py`** (probe: classify every `generated_by_command` and read its prefix — 4
`monte_carlo_validation.py`, 2 `benchmarks/pyportfolioopt/…`, 1 `path_dependent_validation.py`, 1 bare
`benchmarks/quantlib/pricing_validation.py`, 1 `performance monte_carlo_speed.py`). Under the literal
class table, `commands_not_module_path` could never reach zero, because five producers would sit outside
the registry that owns the command. D1's own instruction — *"by role, not by count — derive the list in
Phase 1"* — resolves it: those validators are published studies by role, their outputs are hashed
evidence, so the registry declares **19 tasks** and P3.3 is 19 commits, not 14. Finding **V2-17**; no §5
decision changes, because deriving the list is what §5 asks for.

**Branch decision, recorded because the executing skill's default differs.** This lane commits to `main`.
The repository is trunk-based by practice: 59 phases landed there, CI's three lanes (the oracle-backed
suite, the tag/history Phase 33 gave the runner) trigger on push to `main`, and §16 requires the gate suite
green *on CI for the final commit*, proven from the run's own log. A long-lived branch would make P3.5's
single re-run and L1's digest comparison provable only on a revision that never executed. The maintainer's
approval of the packet, whose verification column reads "full suite" and "CI", covers this.

### 2026-10-21, P3.1a — the registry lands, and its own guard was written first

Red captured before any registry existed: `tests/python/test_task_registry_parity.py` failed 4/4 with
`ModuleNotFoundError`, then 6/6 green with `python/quantrisk/experiments/registry.py` present. Both sides
print their enumeration (`filesystem 19 units`, `registry 19 tasks`), the registry is a literal table and
not a glob, and the ceiling key `registry_parity_mismatch` went from skipped to **measured 0** with its
`may_be_unmeasured` flag removed in the same commit — the rule §9 states for every such key.

Six new tests moved the published pytest pair, and the lane's own count guards refused the stale
quotation, exactly as `REFACTOR_LEDGER.md` §5 predicted: `539/470 → 545/476` across five living documents,
four plant anchors and three census gold lists. The cascade ran from a script that verifies each pair
occurs exactly once before writing, and is resumable — it reports the sixteen already-applied pairs rather
than refusing. The report PDF was rebuilt (`bundle 5fab6f2fb74b`, `pdf 79b30ec30f2c`, 1,005,809 bytes)
because the tex changed, and the two freshness guards then passed. Full §7 suite on the committed tree:
ten lanes, every exit code 0, `545 passed`, offline probe `476 tests collected`.

Two of my own defects are part of this record. The collector imported the registry under the name built
from the **repository** path (`python.quantrisk`), which resolves to a shadowing namespace and dies on the
compiled extension — the import path is `quantrisk`, and the fix is a named constant rather than a
`replace('/', '.')`. And the first version of the canonical-command test used a `task_id` containing a
hyphen, so it tripped the identifier rule and passed while proving nothing about invocations; the id is
now `hand_typed` and the assertion exercises the rule its name claims.

### 2026-10-21, P3.2a–b — the verification instruments are inside the package

`scripts/mutation_plants.py` → `python/quantrisk/verification/plants.py` and
`scripts/run_mutation_suite.py` → `python/quantrisk/verification/runner.py`, invoked as
`uv run python -m quantrisk.verification.runner`. The harness imports the list as a package module, and
so does its test, which is what the census reports: by-path load sites **19 → 17** across the two moves,
files classified `by_path_importlib_load` **12 → 10**, and the harness's own class now
`installed_import`. The 23 plants that anchored on the harness name its new path; the anchor self-test
and the 172-line `--list` are green, and the sweep's own summary line remains the proof and is scheduled
once, at the end of P3.2, per the approved packet.

`REPO_ROOT` is no longer `parents[1]`. It walks up to the first ancestor holding both `pyproject.toml`
and `.git` and raises, naming the path it gave up on, if none exists — the alternative V2-10 warned about
is a silent two-levels-deeper root that points all 172 plants at nonexistent files and reports that as a
sweep of missing targets. mypy's corpus is **27 files** with its two-sided agreement intact, and the new
coverage found one genuine defect rather than a style complaint: at `runner.py:795` the pairing audit
iterated `record["others"]`, typed `object`, so the fix narrows with an assertion naming what it found
instead of letting a `join` over nothing print a clean line.

Nine living command and file quotations moved with the harness (`CONTRIBUTING.md` 3,
`docs/interview_defense.md` 6); the dated rows that record *where the sweep was promoted to* in Phase 14
and the register items that describe that phase keep the old path, because they report an event, not an
instruction. Two things this commit did not do: edit `REFACTOR_PROMPT.md` §7, whose step-6 command is now
stale and is recorded as **V2-18** pending approval, and run the sweep — the gate driver's
`plant-list rc=2` after the move was this lane's own instrument lagging one revision, now repointed and
reading rc=0 with 172 lines.

### 2026-10-21, P3.2's proof — the sweep's own line, read from the sweep

`uv run python -m quantrisk.verification.runner --all`, on the committed tree `32b76d5`, printed:

> `172/172 planted defects were rejected by their guard.`

exit 0, wall 708 s, and no line in its output carries any of the non-caught statuses
(`guard-stayed-green`, `sweep-stopped-early`, `anchor-not-unique`, `mutation-was-a-no-op`,
`target-already-modified`, `restore-mismatch`, `probe-file-already-in-the-tree`); `git status
--porcelain` is empty afterwards with one exception the sweep has always left — the empty
`experiments/_mutation_probe/` directory its two `tree` plants unlink files from but never remove, which
Phase 30 §4(f) recorded and git cannot see.

That is L7 satisfied for the instruments as they now stand, and it is the only acceptable evidence for it.
The collector deliberately does **not** grow a sweep-reading key: the sweep's output is gitignored
scratch that CI never has, and a ceiling satisfiable only on the machine that ran it is §4.3's "never
ratchet a key that cannot fail where it runs". What the collector measures is the declaration (172, by
`--list`), and the repository's own guard already fails any document mis-quoting it;
`plants_not_rejected_by_their_guard` keeps `may_be_unmeasured` with its corpus text naming where the
proof lives.

Two numbers moved as a consequence rather than as prose: mypy's checked corpus **23 → 28** source files,
because the instruments are now inside a checked target — and the newly-covered code produced one real
defect at the pairing audit's print, fixed by narrowing rather than by silencing; and the by-path load
census **19 → 17**. No plant escaped and none lost its anchor across the two moves, because the 23
harness anchors were re-keyed in the commit that moved the harness: that is V2-10's discipline observed,
not a lucky outcome.

### 2026-10-22, P3.3a — the suite stops storing paths the registry owns

Reading `stress_testing`'s dependents for absorption #1 turned up a step §8's lane summaries had not:
`scripts/run_benchmark_suite.py`'s `Member` tuple carried its own `script`, `artifact` and `kind` for all
19 tasks. Those three fields are exactly what D3 gives to the registry, so every absorption commit would
have retyped a path in a second file — V2-03's mechanism, reproduced 19 times — and
`test_every_experiment_and_benchmark_script_on_disk_is_a_suite_member` would have needed rewriting once
per move. It also decides, before the first move, how an absorbed task is *executed*: `[sys.executable,
member.script]` would run a package `__main__.py` as a file, which puts a repository directory on the
subprocess's `sys.path` and is the thing L6 counts.

The member now stores its key and its own claims (title, headline key paths, requires, summary, plot) and
reads the three registry-owned fields through `Member.task`; a key with no entry raises at import rather
than inside a subprocess loop. `execute()` runs `-m <module>` for an absorbed task and the script path for
one not yet absorbed, and that second branch is scheduled to die with the lane's last commit.

**The verification, both directions.** The equivalence claim is that this changes no published number, so
it was measured rather than argued: `--no-run --out build/p33a-before` at `75d6e81` and
`--no-run --out build/p33a-after` at this commit produce `members` arrays that compare equal field for
field, all 19, and a byte-identical `suite_headline.csv`; `suite_summary.md` differs only in its header
block, which names the run's own `--out` path, its timestamp and the dirty-tree banner. The two guards
were shown able to fail before they were believed: hard-coding `Member.script` to a literal reddens the
structural guard *and* the disk-to-registry guard (with its per-pattern print reading
`experiments/*/run.py=14, benchmarks/*/*.py=5, …__main__.py=0, …*.py=0`), and adding a phantom task to the
registry reddens the missing-member guard. Both probes were undone by copying a snapshot taken before
them and verifying the restored file's SHA-256 equals the snapshot's, and the only files the commit
touches are the ones its own `git status` named.

Two counts moved as the cost of adding guards, not as prose: the pytest pair **545 → 547** with the
oracles and **476 → 478** collected without, cascaded through 17 named quotations in five files
(`docs/interview_defense.md`, `docs/limitations.md`, `docs/reproducibility.md`,
`paper/technical_report.tex` and four *plant anchors* that quote those documents, which is V2-10's
re-keying rule applied to a documentation edit), then the report rebuilt and both freshness guards re-run.
Red first was observed: the structural guard failed with `the member list still stores its own ['artifact',
'kind', 'script']` before the runner changed.

### 2026-10-22, P3.3 absorption 1 of 19 — `stress_testing`

`git mv` of the 620-line study into `python/quantrisk/experiments/stress_testing/__init__.py`, with a
`__main__.py` of three lines. Red first was observed twice: the new absorbed-task guard failed with
`cannot import name 'checkout_root'`, and the parity walk could not see the moved file until it was
staged. `git diff --stat -M` reports a rename, not a rewrite, which is the only form of that claim
worth having.

The entry point split into `run(argv) -> dict` and `main(argv) -> int` with no behaviour added between
them: the payload's keys are the artifact's keys, and the print statements moved to the shim. Output
resolution went from `Path(__file__).parent / "results"` to `results_directory(TASK, --out or the
checkout)`, and the refusal was exercised: from `/tmp`, `python -m quantrisk.experiments.stress_testing`
exits with `RuntimeError: /private/tmp is not inside a QuantRisk++ checkout: no ancestor holds
pyproject.toml and .git; refusing to guess at a root`. The replay into a temporary root wrote
`build/stress-replay/experiments/stress_testing/results/` — the published layout under whatever root it
is handed — and every artifact's **content digest matched the committed one**: the three CSVs and the
JSON agree on content (the JSON's bytes differ only in the volatile timestamp/command fields), and the
PNG is byte-identical. That is the move proved as behaviour, not as a file operation; the frozen
artifacts stay frozen until P3.5's single re-run, as D5 requires.

Three things the recipe had listed arrived as larger than they sounded:

* **The two sibling edges.** `restrike_gamma_map` and `two_factor_error_bound` loaded the study by
  repository path; both now import it, and the import stays *inside* `published_scenario()` because
  the stress module needs matplotlib for its figure and the two bound studies must not need it to be
  read. The "load the definition, do not copy it" property survives, and the depth-derived
  `REPO_ROOT = parents[2]` in both files died with the loader that was its only user. The by-path load
  census moved **17 → 14** in one commit: the two study loaders plus the guard in
  `test_two_factor_bound.py:494`, which now imports the package the way the experiment does.
* **V2-20's citation.** The three `"<path>:<symbol>"` provenance strings became
  `stress_testing:<symbol>`. Reading the finding again at the collision, its evidence was wrong about
  half the blast radius: the two test lines it cited are fake-checkout file sets, not assertions, and
  what the change actually lands on is `_assert_same_result` — the shared replay guard compares
  `.source` leaf by leaf, so two of the six replica tests went red on the first move. §6 is corrected
  in place and disclosed here rather than papered over. The guard now normalises a citation to its
  registry reference *prefix only*; that narrowing was shown to be narrow by misspelling the symbol in
  the study, which still fails the replay with
  `as registry references 'stress_testing:run_linearisation' != 'stress_testing:run_linearisatn'`, and
  the probe was undone from a snapshot with the SHA-256 compared afterwards.
* **Two guards that knew only the old layout.** `test_the_readme_experiment_count_agrees_with_the_experiments_on_disk`
  counted `experiments/*/run.py` and read the move as a lost experiment (14 rows against 13 files);
  it now counts study directories in whichever layout each sits, as the disk-to-member guard already
  does after P3.3a. Both are permanent fixes — without them, each of the 18 remaining moves would have
  needed the same rescue.

`checkout_root()` went to a new leaf module, `python/quantrisk/checkout.py`, rather than becoming a
second marker walk beside the harness's: the instruments start from their own file, a study starts from
the working tree, and one list of markers now answers both. `quantrisk.verification.repo_root` is gone,
its two callers repointed; no plant anchored on it and no test imported it.

Numbers the culture demands: the pytest pair **547 → 548** with the oracles and **478 → 479** offline,
cascaded through 17 named quotations in five files including four plant anchors, with the census gold
lists re-keyed beside them and the report rebuilt; mypy's checked corpus **28 → 31** files with its
two-sided agreement intact, and ruff still admitting every tracked Python file. The ceilings gate
stays exit 1 by design, with `by_path_load_sites` now named at 14 rather than 17.

### 2026-10-22, P3.3 absorption 2 of 19 — `restrike_gamma_map`

Moved, split, and re-imported, with three discoveries that were not in the recipe.

The move itself followed §11: `git mv` into `python/quantrisk/experiments/restrike_gamma_map/__init__.py`
plus a three-line `__main__.py`, `run(argv) -> dict` and `main(argv) -> int`, the recorded command now
`TASK.invocation`, and the replay compared by content digest. The two sibling edges it owns --
`fourth_order_crossing_map` and `second_book_crossing_map` both load it at module scope -- became
package imports, while restrike's own import of `stress_testing` stayed inside `published_scenario()`
because that study needs matplotlib for its figure and this one must not need it to be read. The test
that had been loading restrike by path at module scope now imports it, and its replay runs the canonical
`-m … --out tmp_path` instead of copying the file into a fake tree -- the temporary root turned out to
make the whole fake-checkout apparatus unnecessary, which is worth knowing before the remaining twelve.

**Discovery 1: the registry now owns the artifact's filename, not only its directory.** A study writing
`results / "restrike_gamma_map.json"` next to a registry entry naming that file is two declarations that
nothing compares. `artifact_path(task, out)` returns the registry's path and the study writes there, so
the disagreement is impossible rather than policed; `parse_out(argv)` became the shared reader of the
one flag every study accepts, and `stress_testing` was back-ported to both in the same commit so no
second spelling of either survives.

**Discovery 2: V2-20's citations are prose as often as they are fields.** The finding names the
`"source"` strings; `second_book_crossing_map` carries the same citation inside
`procedure.shared_with`, a sentence. A normalisation keyed on the field name `source` would have covered
one artifact and missed the other -- the partial-re-derivation trap, where an exemption list licenses
everything outside it. So `_assert_same_result` now maps a *runnable unit's file path* to its registry id
on every string leaf, in either layout and with or without the `experiments/` prefix, and the same helper
waives the values of `VOLATILE_KEYS` (whose presence it still asserts) because D4-prime makes every
absorbed study re-record its command. The hatch was shown narrow twice over on the committed tree, each
probe undone from a snapshot and the restore verified by SHA-256: citing the wrong task still fails the
replay (`as registry references 'stress_testing:run_linearisation' != 'fourth_order_crossing_map:…'`),
and so does changing two words in an unrelated sentence -- the normalizer touches path forms and nothing
else.

**Discovery 3: the collector mis-read a red type check, and the newly-covered module had two real
defects in it.** mypy's corpus is `python/quantrisk`, so a study only becomes type-checked when it moves
in; this one arrived carrying `found = {"equity": None, …}` inferred as `dict[str, None]` and a
signed-bias field guarded on `zero_distance is None` while subtracting two values that are `float | None`.
Both are annotation/narrowing fixes with no numerical change -- the replay proves it -- and they are the
same class as the pairing-audit defect P3.2's move surfaced. Reading them out of mypy exposed the
instrument's own bug: `mypy_reported_count` scanned for the first `in <n>`, so a failing run printing
`Found 5 errors in 1 file (checked 33 source files)` reported a *one-file* corpus and set
`mypy_two_sided_agreement` false for the wrong reason. It now reads the `(checked N source files)` tail or
the success line's `found in N source files`, carries `mypy_exit_code` beside the count, and requires
exit 0 for agreement. Both branches were exercised: green reads 33 against an enumerated 33 with
agreement true, and a planted type error reads 33 with `mypy_exit_code: 1` and agreement false -- the
failure is now named as a failure rather than as a suspicious number.

Readings and re-derivations: the by-path load census **14 → 12** (two loaders), mypy's checked corpus
**31 → 33**, `registry_parity` 19 against 19, one plant re-keyed with the file it mutates
(`producer-docstring-quotes-a-stale-restdike-share`, whose anchor text moved verbatim with the docstring).
The pytest pair stays **548 / 479** -- this commit added no test, it re-pointed six. Documents re-derived:
the report's `\src{}` for the study, its reproduction line in `docs/analysis/restrike_gamma_map.md`, and
the rehearsal sheet's source list; the PDF rebuilt and both freshness guards re-run.

### 2026-10-22, P3.3 absorption 3 of 19 — `fourth_order_crossing_map`

Third move, and the first that took a `sys.path` bootstrap with it: `fourth_order_crossing_map` was one
of the four studies that pinned their root at `parents[2]` and inserted `<root>/python` so they could
import the package. Inside the package both are dead -- the census drops to **bootstrap 9, by-path 10**
-- and `REPO_ROOT` went with them, its last uses being the results directory and a `relative_to` print
that `repo_relative` already does honestly.

The entry point split like the others, with one wrinkle worth recording: this study's console report is
three narrative lines built from locals (`fits`, `headline`, `published`, the disagreement lists), so
moving them to `main()` meant reading them back out of the payload instead of out of scope. The values
are the same objects the artifact carries -- `headline["fits"]`,
`headline["columns_where_the_cubic_zero_count_disagrees"]`, `payload["published_scenario"]` -- and the
replayed console text matches the published one, so the print moved without inventing a second source.
The digest check then found exactly one non-volatile difference: `.book.source`, the V2-20 citation this
lane re-expresses. Nothing else moved.

`second_book_crossing_map` imports it now, which was that study's last by-path sibling load: its `_load`
helper is deleted rather than left unused, because a dead loader in a published study is the kind of
code that gets copied forward. Its own absorption is next-but-three, and it keeps its own root pinning
until then.

Newly type-checked code produced one more real defect, fixed by annotation rather than by exemption: a
`lambda o, field=name: …` inside a dict comprehension that mypy cannot infer, replaced by a small
`mixed_field(field)` factory that binds the name by argument -- same closure semantics, one less trick.
`mypy_two_sided_agreement` stayed true across it: 35 reported against 35 enumerated.

`test_fourth_order_crossing_map` was the last test in the chain loading its study by path at module
scope; it imports now, and its replay runs `-m … --out tmp_path` like restrike's, so no file is copied
and the fake-tree list for this study is gone. The `second_book` and `fifth_order` fixtures each dropped
one entry from their travelling sets -- 2 files, then 1 -- which is the chain dissolving as intended.
Documents re-derived: the analysis note's reproduction command, the rehearsal sheet's source line, and
one plant re-keyed with the file it mutates. No test was added; the published pair stays **548 / 479**.

### 2026-10-22, P3.3 absorption 4 of 19 — `second_book_crossing_map`

Fourth move. This was the study the chain hangs on: it owns the books, the grid, the tolerance and the
radius rule that v1.9.0's two later studies import, so taking it into the package removes a by-path load
from *each* of them rather than one. Census after this commit: **bootstrap 8** (its `sys.path` insert died
with the move) and **by-path 10 → 8** -- its own loader helper and `fifth_order`'s `_load`, both deleted
rather than left unused, because a dead by-path loader in a published study gets copied forward.

The entry point split like the others, and its console report was already payload-derived, so the shim
took the five per-book lines and the summary line unchanged. One non-volatile difference in the replay,
`.procedure.shared_with`, is the V2-20 citation the P3.5 re-run replaces; the CSV is content-identical.
The print line at the end moved from `json_path.relative_to(REPO_ROOT)` to `repo_relative`, which is the
same claim made by the helper that already knows how to say it.

Two of the six plants in this lane's cross-study set sit on this file
(`radius-reads-one-signed-column-at-a-time`, `sixth-book-grid-bound-claim-reads-a-narrower-grid`) and
were re-keyed with it; both anchors were confirmed present in the moved file before the sweep is re-run
against them.

`fifth_order` and `sixth_book` cite it in artifact prose, not only in `source` fields -- `books`,
`machinery_equality_with_v150_and_v160`, `reused_from` -- which is the second confirmation that a
citation normaliser keyed on a field name would have covered one artifact and silently missed three.
`test_fifth_order_crossing_map:331` asserts the sentence *inside the committed artifact*, so it was
re-pointed through the same `_sibling_reference` the replay uses rather than at a literal spelling: it
must be true against the artifact on disk today and against the one P3.5 writes, without being edited
twice.

Newly type-checked code produced the same defect as its neighbour's: a `lambda o, field=name: …` default
argument carrying a comprehension variable, which mypy cannot infer. Replaced by a `_mixed_field` static
method on the book class that binds the name by parameter -- the comment in the module says plainly why
the trick was dropped. `mypy_two_sided_agreement` held at 37 reported against 37 enumerated.

Documents re-derived: the analysis note's reproduction command, its sixth-book neighbour's prose citation,
two `docs/validation_matrix.md` rows, and the rehearsal sheet's source cell; dated records
(`docs/phase_reports/*`, `docs/integrity_audit.md`) keep the path they were written against, per §11's
rule that a record states the revision it describes. No test added, so the published pair stays
**548 / 479**.

### 2026-10-22, P3.3 absorption 5 of 19 — `fifth_order_crossing_map`

Fifth move, and the last one inside the radius chain: `sixth_book_crossing_map` imports it, so its
`_load` helper went too, which is why the census drops further than one move would suggest --
**bootstrap 8 → 7, by-path 8 → 6**. `fifth_order` also borrows its library namespace from its sibling
(`quantrisk = P18.quantrisk`), a shape that survives this commit untouched: it is not a path problem, and
retyping it here would mix a stylistic change into a move.

The replay's console line -- the claim sentence -- matches what row 22 of the validation matrix publishes
("2 of 5 books, published ladder 0.15 → 0.20, a factor of 1.33, 2 books at the swept grid edge"), and
the six CSVs it writes are content-identical to the committed ones. The JSON carries exactly the two
declared differences from absorption #4's citations (`procedure.books`,
`controls.machinery_equality_with_v150_and_v160`), both waiting on P3.5's re-run, and nothing else.

The entry point split took the one print statement with it rather than leaving it in the computation:
`run(argv)` now returns the payload and `main(argv)` prints the claim, so importing the module for its
numbers stays silent -- which matters because `sixth_book` imports it. mypy found nothing new this time
(39 source files, two-sided agreement holding), and the two plants on this file
(`fifth-order-radius-judged-by-another-orders-range`, `fifth-order-sums-drop-the-book-quantity`) were
re-keyed with anchors confirmed present in the moved file.

One test changed in kind rather than in spelling: `test_fifth_order_crossing_map` asserted the artifact's
recorded command against a literal path. `command` is volatile by declaration, and Phase 3.3 changes it
for every study it absorbs, so the assertion is now an explicit set of the two spellings that both name
this task -- the one the frozen artifact carries today and the registry invocation the code writes --
with the legacy alternative commented for deletion at P3.5. That keeps the guard honest across the re-run
instead of pinning a string that the lane has already decided must move.

Documents re-derived: the analysis note's prose citation and its reproduction command. No test added; the
pair stays **548 / 479**.

### 2026-10-22, P3.3 absorption 6 of 19 — `sixth_book_crossing_map`

Sixth move and the chain's tail: nothing imports it, so this one is a move plus an entry-point split,
with **bootstrap 7 → 6** (its own `sys.path` insert died with it) and **by-path 6 → 5** (its test's
`_load`, deleted rather than left unused). mypy added it to its corpus clean -- 41 source files, nothing
new to fix -- which is the first absorption where the newly-covered module produced no defect.

Two things this file does that the previous five did not, and both needed stating rather than working
around. Its control reads a *published input*: the five prior books' radii come back from
`experiments/fifth_order_crossing_map/results/...json` bit for bit. That read is now
`checkout_root() / CONTROL_TASK.artifact` -- `--out` moves outputs, never the evidence a control is
compared against -- and the `published_artifact` field the payload records is the registry's own
relative string, so it stayed byte-identical while the path constant that produced it disappeared. Its
other quirk is that `main` printed a banner *before* computing and a "wrote" line after, so the split put
the banner and the five narrative lines in the shim with `run(argv)` doing the work -- the order of the
printed lines is unchanged, which is what the frozen `suite_summary.md` and the rehearsal sheet quote.

The replay found a defect I had written into the split: the closing print used
`landed.relative_to(checkout_root())`, which raises when `--out` is a *relative* path -- exactly what I
passed. `repo_relative` is the helper that already handles both spellings, and §11 step 4 now says so,
because the remaining thirteen will each print a line and each may be handed a relative root. The failure
was a nonzero exit on the replay, caught before the gate suite ran, not a red lane afterwards.

Documents re-derived: the analysis note's reproduction command and the citation inside limitation #88,
which names this study as the thing that cannot tell in advance whether its verdict is grid-bounded -- a
register entry states current behaviour, so it follows the file it points at, and the register's count is
unchanged. The same grep turned up two rows of `docs/validation_matrix.md` that still named a `run.py`,
one for this study and one for `restrike_gamma_map` -- the latter is absorption 2's miss, and it sat for
four commits because step 9 looked for command lines while the matrix names the study in prose. Both rows
now cite the module. No test added; the pair stays **548 / 479**. The replay's only non-volatile
differences are the three declared citation spellings (`controls.control`, two `procedure.reused_from`
entries), each waiting on P3.5.

### 2026-10-22, P3.3 absorption 7 of 19 — `two_factor_error_bound`, and the report's citations have no owner

Seventh of 19, and the first move that changes nothing in the two counters the lane has been watching:
bootstrap stays 6, by-path load sites stay 5, because absorption 1 converted this study's sibling loader
and its `sys.path` insert four commits ago. What did move is the checked corpus -- mypy 41 to 43 source
files, ruff's tracked-python denominator 98 to 99 -- and the report, for a reason that is its own finding.

Finding first. `paper/technical_report.tex` carries 315 `\src{}` / `\srcin{}` path citations and nothing
proves any of them resolves. Six named files that do not exist at this commit's parent: four still pointed
at `run.py` for the studies absorbed in commits 3 to 6, this study's own line 1401 pointed here, and line
1530 cited `scripts/derive\_fifth\_order\_partials.py` -- moved into `python/quantrisk/verification/` by
P3.2 five commits back, which means the lane that widened step 9 today had itself made the hole earlier.
The escaped spelling is a second axis of blindness in a probe that had just been widened for a first one:
the tex writes `fourth\_order\_crossing\_map`, so a pattern containing an underscore does not match it.
Step 9 now says to run the probe twice, and the missing owner is registered as **V2-21** with its fix and
its cost named (one loop-guard over the tex, and the fifteen-quotation cascade any added pytest case pays).
All six are re-derived in this commit and the same pass resolves 315 of 315 afterwards. The PDF is rebuilt
after the last of them, not before: the first build of this commit recorded bundle `74d9ca04aa4c` / pdf
`bcc58f914e82` and is superseded; the pair the tree ships is bundle `913dd5752889`, pdf `0e93bd19a0ab`.

The re-derivation is what a guard was for, and the second one it exposed is worse than the citations. The
plant `report-drops-an-experiment-from-its-own-account` anchors the tex citation, so its anchor going stale
was the lane's own signal that `test_every_registered_experiment_is_named_in_the_report` had stopped
covering what its name says: its denominator was built from `member.script` filtered by
`startswith("experiments/")`, and P3.3a had made `member.script` the registry's path -- so every absorbed
task moved
out of the filter, and by this commit the guard checked **7 of the 14** studies under `experiments/` while
passing every run and keeping its plant green. Registered as **V2-22**, because a gate that loses half its
population without a `skip` in sight is the L3 failure this lane is not allowed to have caused; the
denominator now comes from `Task.artifact` parts with no trailing slash, so all three spellings the report
uses name the study. The re-keyed plant was proved to fire rather than assumed: citation removed in-tree,
guard rc 1; file restored, SHA-256 `b70cca9ac01e` equal to the snapshot, guard rc 0. The sweep's own
`--only` for that plant refused to run against a staged tree (`target-already-modified`, rc 2), which is
the harness's precondition working as designed, not a defect -- and the full sweep at the end of P3.3 is
where the re-keyed anchor gets its verdict. The two other prefix classifiers,
`tests/python/test_task_registry_parity.py:35` and `tools/inventory_orphan_code.py:332`, were read and are
layout-safe; that is how `filesystem_units` reaches 19 with 7 units already inside the package.

`figure_status` is new to the lane. This is the first absorbed study that draws a PNG and records where it
landed *inside* the payload, so a replay under `--out` moves a field that `VOLATILE_KEYS` does not name --
which is why the digests differ and why the reproduction guard waives the key by name, a waiver that
predates the move because the tmp-tree copy hit the same thing for the same reason. It is deliberately not
promoted into `VOLATILE_KEYS`: that set decides what `content_digest` certifies for all 95 artifacts, and
widening it is a policy change with a declared reason, belonging to P3.5's ceilings entry, not to a commit
whose only mandate is to move a file.

Two defects surfaced in the newly-covered code, both in `published_scenario()`, and both of the same shape
the lane has now seen four times: `found = {"equity": None, "volatility": None}` infers `dict[str, None]`,
so the assignments at the loop body are rejected, and the guard that proves both legs were found narrows
nothing when it reads through the dict subscript. The fix types the dict and reads the two values into
locals before the check, which is what makes the `return` well-typed; the behaviour is the same bytes, and
the replay plus the study's own 20 guards say so.

The three prose citations this study owned inside `restrike_gamma_map` became registry references --
`two_factor_error_bound:terms_at_base` and `:engine_map`, both confirmed to exist as module-level functions
at lines 253 and 201 -- except the book comment, which now names the `linearisation_error_bound` and
`two_factor_error_bound` studies *without* a symbol, because that one has no `run` function to cite and a
reference that does not resolve is the thing this whole lane is trying to remove.

Absent at HEAD, proved by running it: `python -m quantrisk.experiments.two_factor_error_bound --out build/probe`
exits 1 with `No module named quantrisk.experiments.two_factor_error_bound`. After the move the same
invocation exits 0, and its artifact differs from the committed one in exactly three classes: the two
provenance citations absorption 1 re-expressed (`book.source`, `published_scenario_bound.source`), the
`command` field every absorption rewrites, and `figure_status` naming the temporary root. The analysis
note's reproduction command and the `reproducibility.md` sentence about the conditioning band are
re-derived; no plant targets this file's source (`grep -c` of the path in `plants.py` is 0 before and
after); no test added, so the pair stays **548 / 479**.

### 2026-10-22, P3.3 absorption 8 of 19 — `pricing_grid`, whose module is not named `pricing_grid`

Eighth of 19 and the first from the Phase-2 generation, and it taught the lane something the radius chain
could not: a task id and a directory are different names. `pricing_grid` lives in
`experiments/pricing_validation/`, and `_study` composes the module from the *directory* -- "named by its
directory in both layouts the lane moves between", its own docstring says -- so the destination is
`quantrisk.experiments.pricing_validation`. A package directory named after the task id instead was refused
by the registry itself, on the replay's first run: `ValueError: pricing_grid claims to be absorbed but
quantrisk.experiments.pricing_validation does not resolve`. That is L5's parity check acting as a
precondition rather than a post-hoc test, and it is why the three documents re-derived here say
`-m quantrisk.experiments.pricing_validation` while the suite still calls the member `pricing_grid`. The
same trap is live for `mc_convergence` (monte_carlo_convergence) and `portfolio_estimation_cost`
(portfolio_optimization).

Neither ceiling counter moved: bootstrap stays 6 and by-path load sites stay 5, because this study loads no
sibling and inserts no path. What died instead was an orphan of the V2-01 class -- `REPO_ROOT = parents[2]`,
declared and never read -- and an `import sys` whose only consumer was the command string,
`f"uv run python {' '.join(Path(sys.argv[0]).parts[-2:])}"`. Under `-m` that interpolation yields
`pricing_validation/__main__.py`, which is a file, not an invocation, and was never a command a reader could
type; D4' replaces it with `TASK.invocation`, and the study's self-reference `"artifact"` with `TASK.module`.
That self-reference is a new kind of declared movement: `artifact` is not in `VOLATILE_KEYS`, so P3.5's single
re-run changes this artifact's *content* digest for a reason that must be enumerated -- the first artifact
whose pointer to its own producer moves, not merely its timestamp.

mypy found 14 defects in the newly-covered file, 13 of one shape and 1 of another. The thirteen are
`float(row["steps"])` and its neighbours read out of rows typed `dict[str, object]`; the convention elsewhere
in the package is `dict[str, Any]`, so the row annotations were widened -- annotations only, with identical
CSV and PNG digests on both sides of the replay as the proof. The fourteenth is the one worth reading:
`slopes: dict[str, dict[str, float]]` while its field `deviations_in_standard_errors` is
`abs(...) / fit[1] if ... else None`. The annotation was false rather than merely loose, and false in the
direction that hides a null from every later reader; the slope map is now `dict[str, float | None]`.

Two smaller things this file needed that the previous seven did not. `build_figures` derived its output
directory from the module's own location, so it takes `results` as a parameter now -- the one signature
change, and the only way the destination stops being a function of `__file__`. And its closing print was
`print(f"wrote {json_path}")`: an absolute machine path on stdout where every other study prints
`repo_relative`. §11 step 4's lesson from absorption 6 was applied before the replay this time rather than
caught by it.

Documents re-derived: the interview-defense command block, the CRR model card's Level-3 citation, and the
report's reproduction command -- with the PDF rebuilt after all three, bundle `557da79a185e`, pdf
`f3d11c3cef61`. No plant targets this file (`grep -c pricing_validation` in `plants.py` is 0 before and
after), and no test was added, so the pair stays **548 / 479**. The replay's only volatile-free difference is
the `.artifact` self-reference above; everything else it reports lives under `artifacts`, `environment` or
`command`, each volatile by declaration.

### 2026-10-22, P3.3 absorption 9 of 19 — `mc_convergence`, and the citation shape that cannot survive a move

Ninth of 19. Last commit's rule was applied before the move this time, so the package directory was created
as `monte_carlo_convergence` -- the name the registry composes the module from -- and the absent-at-HEAD
probe ran first as written: `-m quantrisk.experiments.monte_carlo_convergence` exits 1 with `No module
named`, then exits 0 after the move. Bootstrap stays 6 and by-path load sites stay 5 again: this study takes
no sibling path and inserts none. Its dead `REPO_ROOT = parents[2]` is the second one deleted, and its
`import sys` existed only to build `"command": f"uv run python {Path(sys.argv[0]).name}"` -- under `-m` that
interpolation yields `__main__.py`, so the recorded command would have become one that names no file at all.
D4' replaces it with `TASK.invocation`.

mypy found 5 defects, all the class the lane now recognises at once: `float(row["paths"])` read out of rows
annotated `dict[str, object]`. Eight annotations widened to `dict[str, Any]`, no behaviour touched. Unlike
absorption 8 there was no lying annotation here -- this file's slope map really does hold only floats, and
mypy's silence on it is the evidence, not an assumption.

The one thing worth recording is a defect the split introduced and review caught before any run. The old
`main` printed `{"slopes": slopes, ...}` from a *local*, while the payload stores that same dict under
`convergence_slope_fit`; a first cut of the shim printed `summary["slopes"]`, which is a KeyError waiting on
the CLI path the study's guards never exercise -- no test loads this file, and no plant targets it (`grep`
of the path in `tests/` and `plants.py` both return 0), because the Monte Carlo claims are all checked
against the artifact. The shim now reads `summary["convergence_slope_fit"]` and prints it under the key the
banner always used, so stdout is unchanged. A split that moves a print across a function boundary has to
re-find every value that print read from a local, and this is the case where the local was never in the
returned payload under the name the print wanted.

Two documents carried the most fragile citation shape in the repository:
`experiments/monte_carlo_convergence/run.py:60-78` and `run.py:93-95` in the interview defense. A line range
names a file *and* an offset, and a move changes both, with nothing to guard it -- confirmed by grepping the
plant list and the census for those ranges, which is V2-21's hole in a second form. Both are now registry
references to the symbols the ranges enclosed, `monte_carlo_convergence:fit_log_log_slope` and
`monte_carlo_convergence:convergence_rows`, each read in the moved file before being cited. Commands
re-derived in the interview defense and the report; the PDF rebuilt after them, bundle `6bfad07e6505`, pdf
`0b6802d8aced`.

The replay is the lane's strongest determinism evidence so far: this study is seeded at 42, and every fitted
slope, z-score and coverage cell is bit-identical to the committed artifact -- a single volatile-free
difference, the `.artifact` self-reference P3.5 will re-derive. mypy's corpus is 47 source files with the
two-sided agreement holding; no test added, so the pair stays **548 / 479**.

### 2026-10-22, P3.3 absorption 10 of 19 — `variance_reduction`, and a statement written twice

Tenth of 19. Id and directory agree here, so the move is the plain shape, and the ceilings counters stay
where they were (bootstrap 6, by-path 5) -- this study takes no sibling. mypy added it to its corpus, 47 to
49 source files, and found the four familiar `float(row[...])` / `int(row[...])` defects against
`dict[str, object]` rows.

Whether an annotation change is load-bearing was measured rather than assumed: the widening was reverted and
mypy re-run, which produced 4 errors, then restored, which produced none. So four annotations moved because
a check demanded them, not because the file looked inconsistent next to its neighbours -- and the diff says
so.

The finding this file carries is older than the lane. Two adjacent lines read
`worst_reduction = min(reductions.values())` twice. Nothing notices that: ruff has no duplicate-statement
rule, mypy never saw the file until this commit put it in its corpus, and the 548 tests all read the
artifact, where the second assignment produces exactly what the first did. It survived eight phases and six
releases. Removed as part of the split, and the proof it changed nothing is the byte-identical
`realised_error.csv` on both sides.

The replay is the lane's clearest illustration of what "volatile" means in this repository. The JSON differs
from the committed artifact in one volatile-free field -- the `.artifact` self-reference, third of its kind.
The `variance_by_method.csv` differs in bytes, but cell by cell it is only `mean_runtime_seconds` and
`seconds_per_path`, 36 rows of each, while every statistical column matches exactly: variance
11.1237619281, standard error 3.412623e+02, and the rest, identical to the published run. Those two columns
are the wall-clock family `content_digest` already treats as volatile, and the guard
`test_content_digest_treats_wall_clock_csv_columns_as_volatile` is what licenses reading a timing table that
disagrees as the same evidence. `realised_error.csv`, which carries no clock, is byte-identical.

Documents re-derived: the interview-defense reproduction command and, in the same document, the citation
`experiments/variance_reduction/run.py:108-123` -- the second line-range citation, absorbed into
`variance_reduction:run`, the function that now encloses the block it pointed at. The report's command line
moved too; the PDF was rebuilt after both, bundle `4d5b082be827`, pdf `1382159ce6dc`. No plant mentions this
study at all (`grep -c variance_reduction` in `plants.py` is 0), so step 8 had nothing to re-key here, and
the falsification coverage of this study is the artifact's own guards rather than a planted edit. No test
added, so the pair stays **548 / 479**.

### 2026-10-22, P3.3 absorption 11 of 19 — `var_backtesting`, and an instrument disagreement about what "content" is

Eleventh of 19. Id and directory agree, the probe ran first (`-m quantrisk.experiments.var_backtesting`
exits 1 with `No module named`), and the counters stay at bootstrap 6 / by-path 5: this study takes no
sibling path. It is, though, one of the three places the report says optional-oracle imports actually live --
and that sentence, `\srcin{experiments/var_backtesting/run.py}` in the limitations paragraph, was itself a
stale citation of exactly the kind V2-21 registered. Re-derived with the reproduction command two thousand
lines later, along with the VaR/ES model card and the docstring of `tests/python/test_risk_measures.py`,
which names this study as where its quality claims are measured. The PDF was rebuilt after all four: bundle
`8aad76b3d940`, pdf `ccaf730f69ce`.

mypy found 4 defects of a new shape for the lane. `ARMS = {...}` at line 266 mixes a string (`"kind"`) with
floats, so it infers `dict[str, dict[str, object]]` -- and that `object` does not merely sit in a dict: it
flows into `rng.random(BACKTEST_LENGTH) < spec["rate"]`, where numpy has no `__lt__` overload for `object`,
and into two positional `float` parameters of `markov_flags`. The fix is one annotation at the declaration
rather than four casts at the uses, and it is the honest one: the values *are* floats, the inference was the
accident. Two helpers gained a `results` parameter for the same reason `build_figures` did in absorption 8 --
their output paths were derived from `__file__`.

One print needed thought rather than a mechanical split. The old banner read `wrote {len(artifacts)}
artifacts to {repo_relative(RESULTS)}`, and `artifacts` is a local the returned payload does not carry under
that name. Dropping the count would have changed what a reader sees, so the shim reads
`len(summary["artifacts"])` -- the manifest the run just wrote -- and the replay's stdout confirms the line
still says "wrote 5 artifacts to …".

The replay is the lane's cleanest: all three CSVs are **byte-identical** to the committed evidence, and the
JSON has one volatile-free difference, which this commit did not cause. `oracle.versions.quantrisk` says
1.8.0 in the frozen artifact and 1.9.0 in the replay, because this study records the package version
*outside* `environment`, under a container `VOLATILE_KEYS` does not name. `content_digest` therefore treats
release metadata as content while the replay guards waive `oracles` by name in their own comparison lists --
two instruments in this repository disagreeing about what an artifact's content is, and the disagreement is
the finding. Registered as **V2-23** with the population measured (four artifacts, two container spellings,
three still reading 1.8.0) and the decision -- widen the set, or move the field inside `environment` --
deferred to P3.5 with the other declared movements, because neither is a call a move-only commit should make.

mypy's corpus went 49 to 51 source files with the two-sided agreement holding; ruff admits every tracked
file; no plant mentions this study at all (`grep -c var_backtesting` in `plants.py` is 0), so step 8 had
nothing to re-key and the coverage here is the artifact's own guards. No test added, so the pair stays
**548 / 479**.

One ceiling counter moved the wrong way, and the reason is measured rather than assumed:
`commands_unrunnable_from_the_root` went 71 to 77. The census reads one recorded command per **manifest
artifact**, not per study -- the corpus is 95 entries because `evidence/manifest.json` lists 95 files -- so a
move re-classifies one entry per artifact that study publishes. `var_backtesting` publishes six (three CSVs,
two PNGs, the JSON), all carrying the same string, which is why six flipped at once where earlier moves
flipped one to nine each: `fifth_order` 9, `stress_testing` 5, `restrike` 4, `two_factor` 4, `fourth_order`
3, `second_book` 2, `sixth_book` 1, all now `bare-filename-does-not-exist-from-root`. Same declared
staleness as `commands_not_module_path` (flat at 95, because none of these were ever module paths), and it
clears with the single re-run at P3.5.

The three Phase-2/3 studies absorbed at 8, 9 and 10 flip nothing in this counter, and the reason is its own
defect: their recorded commands were *synthesised* at write time as `uv run python run.py` -- the bare
`Path(sys.argv[0]).name`, never a path that resolved from the root -- so they sat in the does-not-exist
bucket before this lane touched them and stayed there. D4' replaces all three with `TASK.invocation`, which
P3.5's re-run will turn into runnable strings; until then the artifacts say a command that no reader could
have typed, and that is a fact about the frozen evidence rather than about the move.

### 2026-10-22, P3.3 absorption 12 of 19 — `portfolio_estimation_cost`, and a replay with nothing to declare

Twelfth of 19. Task id `portfolio_estimation_cost`, directory `portfolio_optimization`, so the module is
`quantrisk.experiments.portfolio_optimization` and the registry's `validate_task` is what makes an
id-named package unshippable: the probe confirmed the absence first (`-m
quantrisk.experiments.portfolio_optimization` exits 1), and after the move it exits 0.

This is the lane's cleanest reproduction -- **zero volatile-free differences** in the JSON, and every artifact
the study publishes, three CSVs and the PNG, byte-identical to the committed evidence. It records no
self-path in its payload, so unlike 8, 9, 10 and 11 there is no `.artifact` movement to declare, while
`commands_unrunnable_from_the_root` moves 77 to 82: five more manifest entries name the file that just moved,
which is this study's artifact count rather than a coincidence, and `commands_not_module_path` stays at 95
because none of them were ever module paths.

mypy found 1 defect, in a loop the type checker had never read. `row` names the dict being built in the first
pass and is then reused for `index.get(...)`, which is `dict | None`, so mypy rejects the assignment because
the variable was already bound to a bare dict. The None *was* guarded -- `if row is None: continue` sits on
the next line -- so nothing was wrong at run time, but the shadowing made a correct guard read like a bug,
and the fix is the rename: the looked-up row is `target`, and the two roles no longer share a name.

The shim needed the container hunt absorption 9 only hinted at. The old `main` printed two blocks from
locals, `by_cell` and `objective_summary`; both are in the payload, but under parents that are not their own
names -- `estimation_cost.by_window_and_estimator` and `objective_comparison.by_objective`. Those paths were
found by walking the committed artifact rather than guessed from the code, and the replay's stdout carries
the same two blocks, so the banner is unchanged.

One mechanical fix worth saying rather than hiding: this file's import block lists `quantrisk` alongside the
third parties, so inserting `from quantrisk.experiments.registry import ...` produced a third block and
`ruff check --fix` folded it back. The insertion was mine, so the disclosure is too.

Documents re-derived: the portfolio model card's reproduction command, its comment column kept aligned, and
the report's; the PDF rebuilt after both, bundle `b1f55b9a149b`, pdf `bd266889182f`. No plant mentions this
study (`grep -c` of either name in `plants.py` is 0), so nothing was re-keyed. mypy's corpus is 51 to 53
source files with the two-sided agreement holding, and no test was added, so the pair stays **548 / 479**.

### 2026-10-22, P3.3 absorption 13 of 19 — `linearisation_error_bound`, and a frozen assertion that had to learn both spellings

Thirteenth of 19, and the first absorption whose *test* had to change in kind rather than spelling.
`tests/python/test_linearisation_bound.py:343` asserted the artifact's recorded command with `==` against
the literal pre-refactor string -- the one command assertion in the suite written as an equality rather than
a membership, and it had been invisible to absorptions 1 to 12 because no study it guards had moved since
Phase 12. Pinning the old string would have failed the moment the artifact was honestly regenerated; pinning
only the new one fails today, because K2 keeps the frozen bytes until P3.5's single re-run. The assertion now
names both spellings and says why, the same shape `test_fifth_order_crossing_map.py:340` has carried since
absorption 5, and it reads the new one from the registry rather than retyping it.

Eight mypy defects, and they are the lane's first lesson in *type* rather than annotation arithmetic. Six of
them were one variable name carrying two roles: `direction` is a str in four dict comprehensions (the sweep's
`"down"`/`"up"`) and then a float in the dense-grid loop at line 392, so mypy reported `str * float`, `str >
int` and an assignment of float to str from one collision; `values` was a dict in the fit loop and a list in
the correction loop. Both were correct at run time -- each loop rebound the name before using it -- and both
were unreadable, so the fixes are renames (`polarity`, `corrections`) rather than casts. The seventh is
`dense_grid` returning `list[float]` while `np.geomspace` yields `np.float64`: the elements are now
explicitly `float(size)`, and the replay's PNG is byte-identical (`78c28e042a52` on both sides), which is the
proof that converting the container changed no number. The eighth is the fit dict that mixes a `list`
(`window`) with floats, annotated at the declaration.

The replay's single volatile-free difference is `.oracles.versions.quantrisk`, 1.8.0 against 1.9.0 -- the
V2-23 finding arriving exactly as registered, in one of the four artifacts it named, and not caused by
anything this commit changed in the study's arithmetic. `linearisation_bound.csv` and the figure are
byte-identical.
`commands_unrunnable_from_the_root` moves 82 to 85 for the three manifest files this study publishes;
bootstrap stays 6 and by-path load sites stay 5.

No LaTeX citation names this study's source: the report cites its results path, which K2 freezes, and the
model-card and analysis-note prose was already on `results/...`. The analysis note's two reproduction
commands are re-derived. No plant targets the moved file (`grep -c` of the path form in `plants.py` is 0).
mypy is 53 to 55 source files; no test added, so the pair stays **548 / 479**.

One measurement to record honestly rather than quietly: the gate wrapper's wall clock for the pytest lane
read 17995s while pytest's own summary on the same tree reads 228.82s. The machine was suspended between
launch and completion, so the wrapper's elapsed includes sleep. The per-lane exit codes are taken from the
commands and stand; the wall column in that log is not a measurement of anything about this commit.

### 2026-10-23, P3.3 absorption 14 of 19 — `real_data_risk_study`, and a test that broke its own stated rule

Fourteenth of 19. No living document had to change: the only three citations of
`experiments/real_data_risk_study/run.py` are dated records -- the phase-11 report twice and the numbered
integrity-audit finding at 190 -- and a dated record says what was true when it was written. Step 9's probe
found nothing else, escaped spelling included.

mypy was clean on the file's first entry into its corpus (55 to 57 source files), the second absorption
where the newly-covered arithmetic held up. `run()` became silent and the shim took all three summary
blocks, whose payload paths were measured by walking the committed artifact --
`A_estimator_validity.per_estimator`, `B_coverage_tests` and the `D_covariance` ranking key -- because the
banner's keys are not the locals' names. The replay's stdout is 2201 bytes with the same 2000-character
truncation the old `main` applied, and all three artifacts -- two CSVs and the PNG -- are byte-identical,
with **zero** differences anywhere in the JSON: this is the one artifact V2-23 listed that already carried
1.9.0, so even the version field agrees.

The finding is the test. `test_a_fresh_run_reproduces_the_committed_artifact_exactly` went red, and the
single field it disagreed on was `command`. Its own docstring has always said it strips "the same rule as
the evidence manifest's content digest", and the list it actually kept was four hand-written keys --
`generated_utc`, `environment`, `oracles`, `artifacts` -- which is not that rule: the digest waives
`command`, this test did not. So the guard was failing on a field the lane had already declared free to
move, and the interesting part is that the divergence pre-dated Phase 3.3 entirely; nothing could see it
until a commit moved the field for real. The waiver list now reads `VOLATILE_KEYS` from the digest's own
module, unioned with `oracles` -- the one key this test waives that the shared set does not, which is
exactly the gap V2-23 registered -- and the comment says so rather than letting a second list drift
silently again. The guard's falsifiability is not an assumption here: it failed minutes earlier for a
reason, and it still compares every number, verdict and ranking of the study.

`commands_unrunnable_from_the_root` moves 85 to 89 for this study's four manifest artifacts; bootstrap
stays 6 and by-path load sites stay 5. No plant targets the study's source. No test added, so the pair
stays **548 / 479**.

### 2026-10-23, P3.3 absorption 15 of 19 — the first benchmark moves, and the layout question answers itself

Fifteenth of 19 and the first of the five benchmarks, which is where D1's "one package" meets a second
layout: a benchmark is a single file in a suite directory, not a task directory with an entry-point pair, so
the destination is `python/quantrisk/benchmarks/quantlib/pricing_validation.py`. The open question was
whether that needs `__init__.py` files, and it was settled by measuring rather than by arguing:

- **import**: `python -m quantrisk.benchmarks.quantlib.pricing_validation` resolves and runs with no
  `__init__.py` anywhere under `benchmarks/` -- PEP 420 makes a directory inside a regular package a
  namespace portion, so `-m`, `importlib.import_module` and the suite runner all work.
- **typing**: mypy checked the file anyway -- 57 to 58 source files -- so no `__init__.py` is needed to keep
  it inside the static-check bucket, which is the ceiling
  `tracked_python_files_in_no_static_check_bucket` guards and which stays ok at 0.
- **parity**: the guard's side A walks `python/quantrisk/benchmarks/*/*.py`. Adding
  `benchmarks/quantlib/__init__.py` would make that glob report a runnable unit the registry does not
  carry, so the parity guard would go red on a *package marker*. No `__init__.py` keeps the glob meaning
  "one file, one unit", which is what the benchmark layout actually is.

Two contracts had to be met rather than bent. `test_an_absorbed_task_is_invocable_and_writes_where_it_is_told`
requires `run(argv) -> dict` of every absorbed task, and the benchmark arrived as a `main()` that computed,
wrote and printed. It is now `run(argv)` returning the summary and `main(argv)` printing it -- the same shape
as the studies -- with `--quick`/`--out` parsed by one `_parse(argv)` helper shared by both, because the
original printed banner names the CSV, the row count and the JSON, and reproducing it from the payload
(`summary["csv"]`, `summary["rows"]`) is what keeps the shim honest without a second parser.

The other one is the interesting failure. `test_the_documents_that_count_python_tests_count_the_ones_that_exist`
went red reading `no test re-executes the published benchmark script` -- not because the test stopped
executing it, but because the claim inventory's own detector looks for the interpreter and the `--quick` flag
*on the same source line*, and wrapping the argument list across eight lines made its count zero. The guard
caught a real thing (it is a spawn, and the sheet counts spawns) and was defeated by formatting. The call
list is one line again, with a comment saying why, so the next person does not reformat it back into
silence.

Behaviour: `command` was `" ".join([sys.argv[0], *sys.argv[1:]])`, which recorded
`benchmarks/quantlib/pricing_validation.py` -- a fragment, no interpreter, and under `-m` it would have
become a full machine path with whatever flags the caller passed. Now `TASK.invocation`. The replay is
byte-identical on the 18 816-row CSV, and the JSON differs in exactly the two declared places: the
`artifact` self-reference, and `csv`, which records where the companion file landed and so moves under
`--out` for the same reason `figure_status` does -- a third in-payload output-path field for P3.5 to weigh
with V2-23.

Documents re-derived: the model card's Level-2 citation, the interview-defense command block, and the
report's; the PDF rebuilt after them, bundle `66c75781bc64`, pdf `ec5d58229bb4`. Both spellings of the
probe were run; the remaining citations of the old path are the phase-02 and phase-10 reports, which are
dated records. `commands_unrunnable_from_the_root` holds at 89 -- a benchmark's recorded command was already
a bare path in the manifest, so it was in the does-not-exist bucket before the move. No test added, so the
pair stays **548 / 479**.

### 2026-10-23, P3.3 absorption 16 of 19 — `monte_carlo_vs_analytic`, and a test that had the old `--out` meaning

Sixteenth of 19, the second benchmark, and it went through §11 step 3's benchmark shape without surprise:
one file at `python/quantrisk/benchmarks/quantlib/monte_carlo_validation.py`, no `__init__.py`, one shared
`_parse(argv)`, `run(argv)` returning the summary and `main(argv)` printing it, mypy 58 to 59 source files.

What was new is that a *test* carried the old `--out` meaning.
`test_published_monte_carlo_benchmark_script_runs_and_reports` spawned the script with `--out <tmp>` and read
`<tmp>/monte_carlo_validation.json` -- the pre-refactor semantics were "this is the results directory". The
registry's `--out` names a repository root, so the first gate run went red exactly there, and the fix was to
re-point the test at `tmp/benchmarks/quantlib/results/...` rather than fork the convention for one caller.
Two absorbed units now share a rule instead of one rule and one exception.

Its recorded command was `f"uv run python {Path(sys.argv[0]).name} --paths {arguments.paths}"` -- the bare
filename with the path count glued on, which under `-m` would have named `__main__.py`. D4' makes it
`TASK.invocation`, and nothing is lost by dropping the parameter from the string because the payload already
records it twice over as `paths_per_run: 200000` and `seeds: 40`; that was checked in the committed artifact
before the change, not assumed from the field names.

The replay's CSV is byte-identical and the JSON differs in the same two declared places as absorption 15 --
the `artifact` self-reference and the `csv` landing path. Everything the third yardstick decided is
unchanged: `quantlib_mc_engine_used` matches, so the run reproduced the same "QuantLib's own MC engine is
unavailable in this build" verdict the published artifact states, including the two `unknown MC traits: sobol`
lines on stderr.

Documents re-derived: the Monte Carlo model card's Level-2 citation, the interview-defense command (which
keeps its `--paths 200000`), and the report's; the PDF rebuilt after them, bundle `b184d7ff272f`, pdf
`9cd5762eaf19`. `bootstrap_sites_outside_package` stays 6, by-path load sites 5,
`commands_unrunnable_from_the_root` 89 and `commands_not_module_path` 95; offline collection is still 479 and
no test was added, so the pair stays **548 / 479**.

### 2026-10-23, P3.3 absorption 17 of 19 — `path_dependent_vs_quantlib`, and a splice the formatter caught

Seventeenth of 19, third benchmark, and the first of the three with **no test that spawns it**: the path
dependent oracle comparison is exercised by the suite and checked through its artifact, so the only test-tree
edit this commit makes is a C++ comment -- `tests/cpp/test_path_dependent.cpp:201` says the barrier
convergence is "checked quantitatively against AnalyticBarrierEngine in" that file, and the file has a new
name. mypy found 1 defect (the familiar `float(row["relative_error"])` against `dict[str, object]` rows; two
annotations widened), and the report, the model card and that comment are re-derived with it, PDF bundle
`92cc6ad1fc15`, pdf `8400d3de3c56`.

The lane's own mistake, recorded because it is the second instance of the same shape. The registry flip was
done by string surgery -- `old[:-5] + "        absorbed=True,\n    ),"` -- which left the new line indented by
nine spaces instead of eight. The first full gate run caught it as `ruff format --check` rc=1, and that was
the only red on the tree; nothing else would have noticed, because the file parses, imports and type-checks
either way. Absorption 16 got away with the identical splice by luck. So: registry flips go through the Edit
tool from here, and `ruff format --check` is what makes the splice safe to attempt at all -- it is a gate on
this lane's own mechanics, not a stylistic one.

The command field read `f"uv run python {Path(sys.argv[0]).name}"`, which under `-m` names `__main__.py`;
D4' makes it `TASK.invocation`, and the run's `--paths` value is not lost because the payload already records
`paths`. The replay was run **again after** the annotation change rather than argued to be unaffected by it:
same result -- the 25-row CSV byte-identical, the JSON differing only in `artifact` and in the `csv` landing
path, the two declared classes of this stretch of the lane.

`bootstrap_sites_outside_package` stays 6, by-path load sites 5, `commands_not_module_path` 95 and
`commands_unrunnable_from_the_root` 89 -- a benchmark recording a bare filename was already in the
does-not-exist bucket, so a move cannot make that counter worse. mypy 59 to 60 source files, offline
collection 479, and no test added, so the pair stays **548 / 479**.

Correction, added later the same day to this same-day entry rather than as a new one. The commit described
above (`ee9bde2`) was pushed **without the rebuilt render**: it carries this absorption's
`paper/technical_report.tex` and the previous absorption's PDF and build record -- bundle `b184d7ff272f` /
pdf `9cd5762eaf19` in the commit against `92cc6ad1fc15` / `8400d3de3c56` in the worktree, and the older PDF's
own digest in the committed blob proves which render landed there. The cause is a command order I wrote:
`git add … && build_report.py`, which re-dirtied the two generated files after the last staging; and the
`git status` I read in the same block as the commit showed both as ` M` and I did not act on it. The gate
suite stayed green because it measures the worktree, which was right -- so only the committed object was
wrong, and that is the exact failure #90's freshness pair exists to catch, one commit after it was used to
catch somebody else's. The fix is forward: the render is committed on its own, the pushed commit is not
rewritten, and CI's verdict on `ee9bde2` is recorded as it turns out rather than as I expect it. Two practice
changes follow, because a lane's own mechanics need gates too: the report is rebuilt *before* the staging
command, and the check after a commit is `git status --porcelain` empty against the file list the commit
needed, not a `--stat` that merely looks plausible.

Correction two, added later the same day, and this one is about the evidence in the paragraph above
rather than about the commit. The claim that the fix-forward commit re-ran "the same pair against a git
archive export of this commit" was measured wrong. `pytest` inside an export imports `quantrisk` from the
editable install, so `REPO_ROOT` -- `python/quantrisk/experiments/metadata.py:23`, `parents[3]` of the
*installed* module -- resolved to the live checkout, both guards read the live tree, and that is why they
printed `2 passed` about a broken commit. Re-measured with identity asserted before the verdict:
`scripts/build_report.py` loaded from each export (its own `REPO_ROOT` is `parents[1]` of that file, and the
replication refuses anything that resolves outside the tree under test) and every assertion of the guard
replayed against that export's bytes. `ee9bde2` fails two: `paper/technical_report.tex` hashes to
`a1f235f75a43…` where its record says `617bb08c3628…`, and the bundle to `92cc6ad1fc15…` against
`b184d7ff272f…`. `27b0edf` passes the whole set. CI then said the same thing about the same pair on its own
runner -- run `39921178271`, job "Configure, build, C++ tests, Python tests", `FAILED
tests/python/test_artifact_metadata.py::test_the_committed_report_pdf_is_bound_to_the_sources_that_rendered_it`
at `tests/python/test_artifact_metadata.py:4915` with exactly those two digests, while the benchmark-suite
and format/static jobs stayed green. So the guard can fail on a stale render, proven in the measuring
environment rather than only in a local replication, which is the claim #90's closure rests on; and a
run-from-copy probe that does not print the paths it resolved is not a probe of the copy.


### 2026-10-23, P3.3 absorption 18 of 19 — the last PyPortfolioOpt benchmark, and a census that reads earlier absorptions

Eighteenth of 19, fourth benchmark. `benchmarks/pyportfolioopt/optimisation_validation.py` becomes
`python/quantrisk/benchmarks/pyportfolioopt/optimisation_validation.py` in the same flat shape the other
three took -- one file, no package marker, so the parity glob counts a unit and not a directory. This one
took **no** flags at all before the move, so `--out` is new surface and the whole parser is the registry's
`parse_out`; the command field was a hand-typed literal rather than `sys.argv`, and D4′ replaces it with
`TASK.invocation`. mypy needed two annotations on import (`per_problem`, and the inner `worst`'s parameter,
which had been shadowing the `rows` it summarised) and found nothing else in 547 lines newly inside the
covered corpus.

The replay is the lane's fastest yet -- 5 s for 75 problems against three solvers -- and the proof is the
same shape: CSV byte-identical, and 117 leaf keys in the JSON of which 11 differ, every one inside a declared
class (`command`, the `artifacts` landing path under the temporary root, `generated_utc`, and the
`environment` block including `packages`, `provenance`, `uncommitted_paths` and both commit fields; plus
`our_side.version`). Every agreement number -- worst objective gap `4.484e-09`, worst weight gap `4.663e-07`,
worst budget residual `1.450e-12`, bound violation `0`, 75 problems -- is identical, which is the whole point
of a benchmark whose claim is "these solvers agree".

The step-9 probe, now a whole-tree census rather than a grep for the one path being moved, found two
documents the lane had already walked past. `docs/interview_defense.md`'s evidence table still cited
`experiments/monte_carlo_convergence/run.py:60-78,93-95` and `run.py:184-188`, four absorptions after
absorption 9 moved that study and converted its prose citations -- the table rows were prose of a kind the
per-task probe did not ask about. And a comment in `two_factor_error_bound` still named
`experiments/linearisation_error_bound/run.py`, the file absorption 13 itself deleted. Both re-derived here:
the rows now carry the new module path with line ranges opened and checked (`67-85,100-102` for
`fit_log_log_slope` and the nesting comment, `191-195` for `_binomial_band`), and the book comment names the
`linearisation_error_bound` study rather than a file that is gone. This is V2-21's class in a third corpus --
the paper's `\src{}` set, the artifact `source` fields, and now living prose and source comments -- and it is
the reason the census is the recipe's probe from here: a lag is only invisible while the question is asked
one task at a time.

The first attempt at the interview-defense fix was itself caught, by the instrument rather than by reading.
Converting those two rows to the `<task>:<symbol>` shape deleted the *digits* from two table cells, and the
claim-sampling frame is built by keeping only the units that contain a number -- so every index after them
shifted, and `test_the_claim_rules_recall_and_precision_are_estimated_on_a_sample` reported two new "false
positives" (`672 … two barrier rows`, `924 … twenty-two committed re-freezings`). Nothing had gone wrong with
the claim rule; the frozen gold had simply come to sit over different sentences. Re-doing the citation with
its digits intact made the frame and the test agree again, which is the lesson §11 step 9 now carries: a
living-doc edit in this corpus has to preserve the *number-bearing shape* of what it rewrites, or re-annotate
the gold rather than leave the estimator measuring a moved target.

`bootstrap_sites_outside_package` stays 6 (due P3.4), by-path load sites 5, `commands_not_module_path` 95.
`commands_unrunnable_from_the_root` moves **89 to 91**, and the reason corrects a generalisation this entry's
predecessor made: a move is neutral for a command that was already a bare non-existent name, but this
benchmark's manifest commands were `uv run python benchmarks/pyportfolioopt/optimisation_validation.py` --
runnable from the root until the file moved -- so its two manifest entries (`.csv` and `.json`) fell into the
does-not-exist bucket. The rule is one unit per frozen manifest entry whose recorded command named the moved
path, which is the same arithmetic that took the counter from 82 to 89 across the study absorptions. All of it
is P3.5's single re-run, already declared due. mypy 60 to 61 source files with the two-sided agreement still
true and 106 tracked Python files, ruff-format 225 files (one out, one in), registry parity 19 filesystem
units to 19 sources, ctest 204, `validate` 7/7, the evidence manifest intact, plants 172 with no anchor on a
moved path, and no test added, so the pair stays **548 / 479**.

Correction, same day, and it is the third instance of this lane's own staging defect. The gate run measured
the worktree, which already held the corrected citation rows; the commit captured what had been staged
*before* those rows were re-derived, so `1a231bc` carries the symbol-form rows this very entry describes as
wrong, and it would fail the claim-sample test on the runner. Step 10's check caught it -- `git status
--porcelain` was not empty after the commit, which is the check absorption 17's correction added and it
working as designed. Fixed forward as its own commit rather than by rewriting the candidate: documents are
re-derived first and the staging command comes after, so there is no window in which the measured tree and
the committed object disagree.

### 2026-10-23, P3.3 absorption 19 of 19 — the last benchmark moves, and the suite loses its second branch

Nineteenth of 19. `benchmarks/performance/monte_carlo_speed.py` becomes
`python/quantrisk/benchmarks/performance/monte_carlo_speed.py`, and with it the root-level task corpus is
empty: 19 tasks, 19 package modules, `registry_parity` still 19 filesystem units to 19 sources, and
`execute()`'s `[…, task.source]` alternative deleted because nothing can reach it any more. Step 5's promise
that the suite "needs nothing here" held all the way through -- the member follows the registry entry it
names -- but the branch it dispatches through is gone: the module docstring said "the module once the task is
absorbed, the script while it is not", and now says only the first thing.

This move is the one where step 4 was not housekeeping. The file computed its own root as
`REPO_ROOT = Path(__file__).resolve().parents[2]`, which is right at the repository root and **wrong at the
destination**: inside the package that expression is `python/quantrisk`, so a move that kept it would have
had the benchmark write `python/quantrisk/benchmarks/performance/results/monte_carlo_speed.json` while the
registry, the evidence manifest and every guard went on reading the frozen artifact at the published path.
The study would simply have stopped publishing, quietly. Replaced, as every other task was, with
`results_directory` / `artifact_path` over `--out` or `checkout_root()`.

The command field is also where the mangled token came from: `f"uv run python {' '.join(Path(sys.argv[0]).parts[-2:])}"`
produced the `uv run python performance monte_carlo_speed.py` the ledger has been quoting since Phase 10 -- two
trailing path components of `argv[0]`, not a command anyone could paste. D4′ makes it `TASK.invocation`, and
because the old spelling was already in the `mangled-token` bucket, `commands_unrunnable_from_the_root` does
**not** move this time: 91 stays 91, the counterpart of absorption 18's +2. `bootstrap_sites_outside_package`
6, by-path load sites 5, `commands_not_module_path` 95, mypy 61 to 62 source files with the two-sided
agreement true, `ruff only` 45 to 44 as the last file joins the both-checked set, 106 tracked Python files,
plants 172 with no anchor on a moved path, and no test added, so the pair stays **548 / 479**.

The replay took 0.5 s and is the lane's most interesting diff, because this artifact measures a wall clock.
Of 83 leaf keys, 53 are identical -- including every price: `measured_prices`,
`reported_standard_errors`, `z_score_vs_analytic` and the Black-Scholes reference all reproduce exactly,
which is the claim the file makes. The other 30 are 13 in the declared classes (`artifact`, `command`,
`generated_at_utc`, the `host_environment` block, the version fields) plus 17 timings: the five
`results_seconds` columns per implementation and the three speedup ratios. Those move on every run on every
machine -- that is what the artifact *is* -- so P3.5's digest report has to present them as measurement
noise rather than refactor movement, in the same neighbourhood as V2-23's version fields.

Living documents re-derived: the reproduction block in `paper/technical_report.tex`, the same line in the
rehearsal sheet, and `docs/model_cards/monte_carlo_gbm.md`, which named the script path in prose. The
phase-3 report keeps its spelling as a dated record. The report build pair is bundle `b78cb24adda9`, pdf
`34cb90361ee2`.

### 2026-10-23, P3.3 closes — 19 of 19 absorbed, one sweep for the whole phase group, CI green on the head

Phase 3.3 is done at `50309b0`: 19 tasks, 19 package modules, no runnable unit left at the repository root,
`execute()` down to one dispatch, `registry_parity` 19 filesystem units to 19 sources with the mismatch
ceiling still 0, mypy 41 source files at the phase's start and 62 now, `ruff only` down to 44 files, and the
test pair unchanged at **548 / 479** because the phase added no test -- every move was proved by replaying
the task, not by pinning it.

**The deferred sweep, paid.** The §9 packet approved one falsification sweep at the end of the phase group
rather than one per task, so the verdict is the whole group's: `uv run python -m
quantrisk.verification.runner --all` at `50309b0` reports **172/172 planted defects rejected**, rc=0, with the
tree restored (`git status --porcelain` empty after the run, which is the run's own teardown claim and it
held). One sweep over a tree that moved 19 times underneath it is the trade, and the price is only real if
the sweep can still see a stale anchor -- it can: a plant whose anchor text or target has gone missing
escapes or stops at the plant, which is #103 and Phase 46's finding, so 172 caught is also the evidence that
every anchor still resolves against the post-refactor layout. The per-commit proof this substitutes for was
the in-tree negative control run in each absorption's own commit, hash-verified before and after.

**CI, read from the runner rather than from expectation.** `39928290973` on `50309b0`: success, all three
jobs (build + C++ + Python, format and static, benchmark suite against live oracles). `39927130806` on the
absorption-18 follow-up: **cancelled** -- the next push superseded it under `cancel-in-progress`, and it is
recorded as cancelled rather than as passing, since its own pytest job had not finished. `39921178271` on
`ee9bde2`: failure, on `test_the_committed_report_pdf_is_bound_to_the_sources_that_rendered_it`, which is the
story in absorption 17's second correction arriving from the environment rather than from me.

**Carried into P3.4 and P3.5.** The ceilings at the close: `bootstrap_sites_outside_package` 6 (due P3.4),
`by_path_load_sites` 5 -- and this one is a disclosed miss, not a rounding: `tools/refactor_ceilings.json`
assigns it "P3.3 for tests and studies", but P3.3 moved studies and all five survivors load a *tool*
(`test_artifact_metadata.py:742`, `:4861`, `:5354` over `scripts/run_benchmark_suite.py`,
`scripts/build_report.py`, `scripts/measure_offline_collection.py`; `test_rewrap_docstrings.py:35` and
`test_shim_stubs.py:24` over their own two tools). They become package imports when P3.4 moves `scripts/`
helpers into a `tools/` package, and until then the ceiling stays red and says so. Then
`commands_not_module_path` 95 and `commands_unrunnable_from_the_root` 91 -- both due P3.5, where the single
suite re-run (D5) and the manifest rebuild (K4) are the only legitimate producers of movement in them. The declared-movement list P3.5's L1
digest report has to enumerate is now: `command`, `artifact` / `source` self-references, `figure_status`, the
`csv` landing path, the `oracles` / `oracle` version spellings V2-23 measured in four artifacts, and -- new
this phase, because the last task turned out to be the one that measures a wall clock -- the 17 timing
columns of `monte_carlo_speed.json`, which move on every run on every machine and must be labelled
measurement noise rather than refactor movement. What P3.3 deliberately did **not** do: no suite re-run, no
manifest rebuild, no artifact regenerated, and the two legacy command spellings still in
`tests/python/test_fifth_order_crossing_map.py:341` and `tests/python/test_linearisation_bound.py:349` as
two-sided assertions that P3.5's re-run retires.

### 2026-10-23, P3.4 — the repo tools become a package, and both L6 ceilings reach zero

The eight tools under `scripts/` move into the `tools/` package the census already lived in, every
invocation becomes `uv run python -m tools.<name>`, the CI step that runs the suite changes in this same
commit as P3.4 requires, and the six `sys.path.insert(0, ROOT / "python")` bootstraps in the moved code are
deleted rather than annotated -- with an editable install they were dead weight, and L6's ceiling on them is
0. `pyproject.toml` gains `pythonpath = ["."]`, which is the declared way of making the root importable; the
five guards that loaded a tool by path now import it, and the `sys.modules[spec.name] = module` dance each of
them carried -- needed only because a `@dataclass` cannot resolve its module otherwise -- goes with the load.
Both ceilings measure **0 sites** and read `ok` against 0 for the first time since the baseline.

Three findings came out of the move itself, and each is the same shape from a different layer.

* **A green existence check on a directory git cannot carry.**
  `test_every_path_the_architecture_document_declares_exists` parses §5 of `docs/architecture.md` and requires
  every declared path to be in the tree; it passed with `scripts/` still declared. It passed because
  `git mv` emptied the directory while `__pycache__` made `rmdir` a no-op, so an untracked **empty**
  `scripts/` sat on disk and satisfied the claim. The repository a reviewer clones has no such directory --
  git does not carry empty ones -- so the guard certified a state that cannot be reproduced. Removing it and
  declaring `tools/` makes the assertion read the truth: the parser yields 48 paths, `scripts` among them no
  longer.
* **The import leaked a stub the path load had quarantined.**
  `test_a_rewrite_that_loses_a_word_is_refused_and_nothing_is_written` assigns `tool.rewrap_source = lossy`.
  Loaded by path, that assignment died with the per-test module object; imported, the module is cached and the
  stub leaked into the next two tests, so the tool's *success* cases failed on a refusal case's forgery --
  two reds in the file, each green alone, and the only signal was that asymmetry. The test now takes pytest's
  `monkeypatch` fixture, so restoring the attribute is declared rather than a side effect of how the module
  was obtained.
* **The gate runner named a dead path.** `build/v2-*-gates.sh` invoked
  `scripts/verify_evidence_manifest.py` and `scripts/measure_offline_collection.py` and reported rc=2 --
  the instrument broken, not the repository, and one layer below the CI step P3.4 mandates fixing. Both now
  run as modules; the manifest verifier says `Evidence is intact` and the offline probe still measures
  479 collected with 4 module skips and 0 collection errors.

P3.4's gate -- *CI workflow's steps all point at paths that exist* -- is an added assertion inside the
workflow guard that already parses `ci.yml` as YAML, not a new test: extracting repository paths from every
`run:` string, requiring the set to be non-empty, and requiring each to exist. It is falsifiable on the real
step shape -- feeding the pre-P3.4 spelling back into the parsed workflow yields
`missing = ['scripts/run_benchmark_suite.py']` -- and it deliberately excluded what it cannot mean: `${{ … }}`
expressions, `-name '*.cpp'` globs, flags, and dotted module paths, which have no slash and are not files.
A new case was refused on purpose: the count pair carries fifteen quotations and P3.5 pays that cascade once.

The counters, again all measured rather than expected. `commands_unrunnable_from_the_root` moves **91 to 95**
and `bare-filename-resolves-from-root` 4 to 0: four frozen manifest entries recorded a tool command at the old
location, and a path that stops existing is one more unrunnable line -- the same arithmetic as absorption 18's
+2, in the bucket P3.5's single re-run empties. `commands_not_module_path` stays 95 because none of those
recordings is a module spelling yet. mypy holds at 62 source files (`tools/` is outside its target -- P3.7
extends it, and the moved tools are therefore *uncovered* by type checking today, which the coverage census
shows as `ruff only` 44), ruff-format 225 files, registry parity 19 to 19, plants 172 with two anchors
re-pointed at `tools/rewrap_docstrings.py` in the commit that moved it, the eight `.pyi` stubs regenerated by
their own producer for a one-line provenance header each, and no test added or removed: **548 / 479**.

Documents re-derived: `README.md`, `CONTRIBUTING.md`, `data/README.md`, `docs/reproducibility.md` (including
the sentence that named `scripts/` as one of the three directories a published number can come from),
`docs/validation_matrix.md`, `docs/architecture.md` §5, the four analysis notes' reproduction commands, three
living limitation entries, the two living architecture bullets of `docs/project_scope.md`, and the report's
reproduction block -- rebuilt as bundle `4950711def54`, pdf `235ac52a19ec`. The three *dated* project-scope
rows (Phases 26, 31, 37) were not rewritten: each got an "Amended 2026-10-23 by V2 P3.4" clause naming the new
path, the way Phase 39's row has carried since P3.1, because those sentences state what a phase did.

Left deliberately untouched, and recorded so it is not mistaken for oversight: `PROJECT_SPEC.md` §6's target
diagram still shows `scripts/` -- that block is the normative plan the phases build toward, not a description
of the tree, and changing a target is the prompt author's call; `REFACTOR_PROMPT.md`'s three `scripts/`
quotations need per-case approval to edit; and no guard yet checks that a command quoted in a *living
document* is runnable, which is precisely why the code and the docs could each be gated on their own -- the
L4 dry-resolve guard scheduled for P3.5 is that owner.

CI, read from the runner after the push. Run `39935282022` on `17d14b1`: success, all three jobs, and the
load-bearing line is the suite job's own aggregate -- `suite: 19/19 executed and passed, 0 aggregated from
disk, 0 failed, 0 skipped, 429.4s total`. That is the first proof the moved `tools.run_benchmark_suite` runs
from a clean checkout, on a machine where the editable install is the only thing that could have made the
package importable, and `--require-all` is what turns "0 skipped" into a claim rather than a colour. The
`optimisation_vs_oracles` row measured the objective gap at `4.288e-09 (assets=8, …)` where the committed
artifact says `4.484e-09 (assets=12, …)`, which is solver slack on a different run rather than a moved
number -- it is the same class P3.5's re-run will re-freeze.

### 2026-10-24, P3.5 — the one re-run, the two L4 ceilings, and the instruments that were lying

D5 ran once: `python -m tools.run_benchmark_suite --require-all` reported 19/19 executed and passed,
0 failed, 0 skipped in 199.8 s, the builder re-hashed, the verifier says the evidence is intact, and
`tools/report_refactor_digest --from 17df062` answers L1 -- **95 entries, 59 unchanged, 18 with content
movement, 0 undeclared, rc=0**. No correctness number moved. The 18 are the artifact self-reference, the
three V2-20 provenance-citation shapes, the `--out`-dependent landing strings, and the four
release-metadata version fields V2-23 named; the only measurement that moved is `mc_speed`'s two
wall-clock ratios, inside the committed band.

Then the instruments themselves turned out to be the finding, twice over.

* **L4's classifier had a dead branch with a live bug.** `split_command` tried the bare interpreter
  prefix before `-m `, so no canonical command ever reached the module branch -- and that branch, once
  reachable, resolved `quantrisk.*` against `REPO_ROOT.parent`, which cannot exist. Both fixed, and the
  two L4 ceilings move **95 → 0**: every one of the 95 manifest commands is now
  `module-path-resolves`. The classifier was proved on seven shapes (module under the package, module at
  the root as `tools.*`, a module that does not exist, a bare path that does not exist, a mangled token,
  an annotated prose command, and the `--frozen` prefix), so the ceiling is measuring commands again
  rather than its own parsing bug.
* **A note inside a command field made sixteen entries unparsable.** The fixture entries carried
  `(source: …)` inside `generated_by_command`, which the exemption list in `tools/refactor_ceilings.json`
  had been absorbing since P3.1. The note now lives where it was always authoritative -- the sidecar
  `command_recorded_in` points at -- and the exemption is retired in that file rather than left to rot.
* **An unreachable branch stays unmeasured.** Neither defect was caught by a test, because nothing ever
  called them; what caught them was the ceiling they govern going the wrong way after a change that
  should have improved it. That is the argument for a metric being read from a real corpus rather than
  from a fixture.

The re-run's own consequences were re-derived, not caveated, and every figure came out of the artifact or
the git history through its owner rather than being typed: the rehearsal sheet's three rate phrases, the
report's manifest totals (`7{,}210{,}363` bytes) and its re-freezing sentence, four census gold entries,
five plant anchors that named a superseded reading, a bytes count, and the run date. Two hazards showed up
on the way. The first re-derivation replaced the bare `10.31×` everywhere, which silently rewrote the
*band's upper edge* in three documents -- the old point reading happens to be the band maximum, so one
token was doing two jobs; restored from HEAD and redone with the band spans excluded. And the plant whose
lie was "the history is longer" became a no-op once the history grew, anchor equal to replacement; its
lie moved to `twenty-four`. The census also surfaced a gap that predates this commit -- `two versions` in
the rehearsal sheet was never in the gold list, and nothing noticed because an earlier assertion in the
same guard had always failed first, which is the shape of a masked finding rather than an absent one.

`bootstrap_sites_outside_package` 0, `by_path_load_sites` 0, `commands_not_module_path` 0,
`commands_unrunnable_from_the_root` 0, `registry_parity_mismatch` 0,
`tracked_python_files_in_no_static_check_bucket` 0, `external_spend_usd` 0 -- seven of nine ceilings at
zero, the remaining two skipped for want of their precondition (a built wheel, a sweep verdict living in
this file). mypy 62 files with the two-sided agreement true, ctest 204, `validate` 7/7, offline
collection 479, plants 172, and the pair stays **548 / 479**: no case was added, because V2-21's citation
guard and the pytest-side L4 dry-resolve are deliberately held for one cascade rather than paid twice.

## 10. Laws as of the end of Phase 1

§13 requires this table when Phase 1 closes. It is the lane's reading, not the prompt's authoring
reading: two laws the prompt recorded as VOID are now ACTIVE, and one it treated as a plan is still
unimplemented, which is what §12's premises audit will cite.

| Law | Status | The reading that decided it |
|---|---|---|
| L1 content-digest invariance | **ACTIVE, with a precondition it cannot yet satisfy** | both manifests exist to compare and the registry is the source of truth for invocations, but 18 of 95 entries have a null content digest (V2-08), so the check would halt the lane on `suite_summary.md` at P3.5 unless the byte-only set is declared first |
| L2 one finding, one commit | **ACTIVE** | every Phase 3 commit so far names its finding in its subject or body, including the one that exists only to complete a claim its predecessor overreached (3f78b2e → 32b76d5) |
| L3 no gate weakened | **ACTIVE** | no tolerance, skip or xfail was added; the two lanes that reddened (count guards, `plant-list rc=2`) were answered by re-deriving the corpus, not by loosening a check |
| L4 canonical invocation | **VOID until its guard exists** | D4 is now D4′ and one command uses the canonical form in a gate (`-m quantrisk.verification.runner` in the derivation's test), but the dry-resolve instrument V2-07 asks for is unwritten, so the check cannot be run and the law cannot be cited as satisfied |
| L5 registry parity, two-sided | **ACTIVE** | implemented and measured: registry 19 sources, filesystem 19 units, mismatch 0, each side printing its enumeration, neither reading the other |
| L6 no bootstrap hacks | **ACTIVE, unmet** | 10 `sys.path` sites and 17 by-path loads remain; both are ceilings due P3.4/P3.3, and the census prints its corpus rather than an empty success |
| L7 plant liveness | **ACTIVE, proven once** | the sweep's own line at `32b76d5`: `172/172 planted defects were rejected by their guard.`, exit 0, no non-caught status — which is also the proof that the two instrument moves did not disarm the 23 anchors they re-keyed |
| L8 instrument identity | **partly exercised, still VOID as a law** | the Phase 0 probe printed `sys.prefix`, the package file and the extension path and refused a foreign root, but the law's check is the Phase 4 wheel, which does not exist yet |
| L9 static-check parity | **ACTIVE, incomplete** | the census places all 91 tracked Python files in exactly one bucket — 28 covered by mypy and ruff, 63 by ruff alone, 0 uncovered — and mypy's reported 28 equals an independent enumeration of its target; the target list still omits `tools/`, which is P3.7 |
| L10 counted claims owned | **ACTIVE** | it fired twice in this lane and each time the corpus moved: `539/470 → 545/476` across five documents, four plant anchors and three census gold lists |
| L11 facts precedence | **ACTIVE** | five findings are the document losing to a reading (V2-01, V2-04, V2-05, V2-17, V2-18), and §3's own first draft was corrected in public when the measurement contradicted it |
| L12 zero external spend | **ACTIVE** | no dependency added; the lane's only network use is read-only GitHub transport, which costs nothing and is currently intermittent |
| L13 baseline purity | **ACTIVE** | the baseline names its revision and its export; two heads (`b8daf28`, and the queued pair behind the current tip) are recorded as never executed rather than as green |

## 11. How to absorb one task (the P3.3 recipe, derived from the first one's dependencies)

`stress_testing` was read end to end before this recipe was written, and the list below is what its
dependencies turned out to be — not what §8's lane summaries assumed. Run it per task, in
`ABSORPTION_ORDER`, one commit per task. Each step names the probe that shows it worked.

One prerequisite came out of reading the dependents rather than out of §8: `scripts/run_benchmark_suite.py`
stored its own copy of every task's source path, artifact path and category, so step 5 would otherwise
leave the suite naming a file that no longer exists and force a rewrite of the disk-to-registry guard once
per task. P3.3a made the member read those three from the registry, and proved the regenerated aggregate
identical in every member field before it moved anything.

1. **Red first.** Add the task's assertion that the module is importable and its artifact is still
   written to the frozen path, then watch it fail: `uv run python -m quantrisk.experiments.<task>` does
   not exist yet. Record the failure in the commit message.
2. **Move the body.** `git mv experiments/<task>/run.py
   python/quantrisk/experiments/<task>/__init__.py`, keep the module docstring verbatim (it is the
   study's claim prose), and re-point only its usage line to `-m quantrisk.experiments.<task>`.
   The `<task>` in the destination is the *directory*, not the task id: `_study` composes `module` from the
   directory, so `pricing_grid` lands in `experiments/pricing_validation/` and `mc_convergence` in
   `experiments/monte_carlo_convergence/`. Guessing from the id is caught, not silent -- `validate_task`
   refuses an absorbed task whose module does not resolve, and the replay exits 1 before anything is
   written. Probe: `git diff --stat -M` shows a rename, not a rewrite.
3. **Split the entry point.** `run(argv) -> dict` holds the work and returns the summary payload;
   `main(argv) -> int` is the CLI shim; `__main__.py` is `raise SystemExit(main())`. No behaviour may
   be added here: the payload's keys are the artifact's keys, byte-comparable except for volatile
   fields. Probe: the task's existing test suite, unchanged in assertion, green.
   Benchmarks take the same split but not the same shape: their destination is one file,
   `python/quantrisk/benchmarks/<suite>/<script>.py`, and `if __name__ == "__main__"` stays in it because
   `-m` executes the module itself -- no `__main__.py`, and no `__init__.py` under `benchmarks/`: the
   namespace import resolves, mypy checks the file regardless, and a package marker would make the parity
   guard's `benchmarks/*/*.py` glob count a unit the registry does not carry. Where a benchmark already
   parses its own flags, keep one parser and share it (`_parse(argv)`), because a shim that re-parses with
   the registry's `parse_out` rejects the study's own arguments.
4. **Output path.** `RESULTS = Path(__file__)...` and `REPO_ROOT = parents[2]` both die. Resolve the
   directory from `TASKS_BY_ID[<task>].artifact` against a root that is either an explicit `--out` or
   `checkout_root()`; refuse, naming the path, when there is neither. Never fall back to a temporary
   directory and never synthesise input data. A published *input* a study reads (a sibling's frozen
   artifact) comes from `checkout_root()` whatever `--out` says -- `--out` moves outputs, not the
   evidence a control is checked against. Probe: `run(["--out", tmp])` writes under `tmp`; `run([])`
   outside a checkout raises. Absorption 5 adds one line the first four did not need to learn: the
   closing print must go through `repo_relative`, because `--out` may be a relative path and
   `Path.relative_to(checkout_root())` raises on one -- the replay caught it before the gate did.
   Absorption 19 is the case that shows the rule is not cosmetic: its `REPO_ROOT = parents[2]` resolves to
   `python/quantrisk` once the file is inside the package, so a move that left it in place would have had the
   benchmark write `python/quantrisk/benchmarks/performance/results/` while the registry, the manifest and
   every guard kept reading the frozen artifact at the published path -- a study that stops publishing and
   stays green.
5. **Flip the registry entry** — `absorbed=True`, `source` now the package path. Probe: the parity test's
   two enumerations still agree, because side A already recognises `*/__main__.py`. The suite runner needs
   nothing here: it stopped storing its own copy of those paths in the prerequisite commit, so a member
   follows the entry it names. Absorption 19 removes the one thing that *was* per-task in the runner --
   `execute()`'s script branch, the last place the two layouts still diverged -- because with 19 of 19
   absorbed no task can reach it.
6. **Re-point the siblings that load it.** A dependent study's `spec_from_file_location(.../run.py)`
   becomes a package import of the same symbol — the "load the definition, do not copy it" property
   quoted in `experiments/fourth_order_crossing_map/run.py:101-103` must survive the move, so the import
   replaces the loader rather than duplicating functions.
   Probe: `grep -n "spec_from_file_location" experiments/<dependent>/run.py` returns nothing for the
   moved task, and the dependent's guard test still passes.
7. **Re-point the tmp-tree replicas.** Six tests build a fake checkout with hard-coded paths
   (`tests/python/test_second_book_crossing_map.py:368-372` and its neighbours). They are part of this
   commit, not a later cleanup. Probe: the mutation lane green.
8. **Re-key the plants that target the moved file.** `grep -c 'path="experiments/<task>/run.py"'
   python/quantrisk/verification/plants.py` before and after: the count must reach zero with each
   replacement pointing at `python/quantrisk/experiments/<task>/__init__.py`, and anchors that quote
   deleted lines are replaced, not relaxed. Probe: the anchor self-test green, and a full sweep at the
   end of the phase group rather than one per task.
9. **Re-derive the documents that quote the command.** `paper/technical_report.tex` quotes each study's
   invocation (its line 2080 is `stress_testing`'s) and its prose quotes the file path (line 1378);
   `docs/reproducibility.md`, `docs/validation_matrix.md`, `docs/interview_defense.md`,
   `docs/project_scope.md` and `CONTRIBUTING.md` quote commands too. A tex edit forces the PDF rebuild
   and both freshness guards. Probe: the docs lane green and the report build pair consistent.
   Absorption 6 found that probe too narrow, because a document can name a study in prose rather than as
   a command line, so it now ends with `grep -rn "experiments/<task>/run\.py" docs/ paper/ README.md
   CONTRIBUTING.md`. What may remain is a dated record -- `docs/phase_reports/**`,
   `docs/release_notes_v1.*.md`, the numbered findings of `docs/integrity_audit.md`, this ledger's own
   finding text -- because those state what was true when written. Living prose (the validation matrix's
   rows, a limitation entry) states current behaviour and follows the file. Absorption 7 found the same
   probe narrow on a second axis: inside `paper/technical_report.tex` every underscore is written `\_`, so
   a citation to `fourth_order_crossing_map` does not match a pattern containing `fourth_order_crossing_map`
   -- four report citations had sat through four commits that way, and the miss is registered as V2-21.
   Run the probe twice, the second with `\_` substituted, before believing a document tree is clean.
   Absorption 18 widened it on the third axis: instead of grepping the one path this task moved, enumerate
   every `experiments/*/run.py` and `benchmarks/*/*.py` shape in the tracked corpus, keep the hits whose
   path no longer exists, and classify each survivor as a dated record, a frozen artifact or a defect. That
   is a whole-tree question and it found two lags this recipe's per-task probe structurally could not: the
   evidence table of `docs/interview_defense.md` still cited `monte_carlo_convergence/run.py` with line
   ranges (absorption 9 converted its prose citations and missed the rows), and a comment in
   `two_factor_error_bound` still named `linearisation_error_bound/run.py` (absorption 13's own move). Both
   are fixed in absorption 18's commit, and the census is the recipe's probe from here -- a lag is only
   invisible if nobody asks the question across the whole tree. One cost to keep in mind: the claim-sample
   frame keeps only units that contain a digit, so a citation rewrite that drops a line range for a symbol
   name shifts every later index and makes the frozen gold score a different sentence. Preserve the
   number-bearing shape, or re-annotate the gold in the same commit.
10. **Gate, then commit.** Full §7 suite, `git status` empty, commit staged by path, the committed
    object verified (`git show --stat`) before the message is believed, then push. If a Dependabot or
    other session's commit lands first, rebase — never force.

**Deliberately untouched by these steps:** `experiments/<task>/results/**` (K2 — the directory stays
where it is and holds only results once `run.py` is gone), `evidence/manifest.json` (K4 — it is rebuilt
once, at P3.5), and every provenance string already frozen inside an artifact. V2-20 was adjudicated by
the maintainer on 2026-10-22 as option (i): a study cites a published sibling as a registry reference
(`<task>:<symbol>`), the artifacts re-derive once at P3.5, and that field's movement is declared in
`tools/refactor_ceilings.json` with its reason. The *code* of the citing study changes in the commit that
moves the cited file — a path that no longer resolves is not evidence — while the frozen artifact keeps
the string it was written with until the single re-run replaces it.

### 2026-10-24, authorization record — the maintainer granted the remaining V2 work in one go

CI on `cc8430e`: run `40061392783`, success, all three jobs, read from the runner.

The maintainer then authorized everything still outstanding in a single instruction -- "全部一起都授权，
直接一口气完成剩下所有任务". Recorded here because the two edits that previously needed per-case
approval are now granted in advance: `PROJECT_SPEC.md` §6's target-layout diagram (which still names
`scripts/`) and `REFACTOR_PROMPT.md`'s three `scripts/` quotations; and because the v1.9.0 public
Release object with its four assets, held back pending explicit go-ahead, is now within scope.

The work was **not** executed under that authorization in this session: the remaining steps (P3.5's two
new guards and the single test-count cascade they cost, P3.6's `quantrisk run --list`, P3.7's mypy parity
including `tools/`, Phase 4's clean-venv wheel proof and loud fixture refusal, Phase 5's report and V3
handoff, then the release) each require a measured gate cycle, and the session had too little budget left
to run one and read its verdict honestly. Starting them would have produced exactly the state this lane
refuses -- an unverified wide change described as done. Resume from §11's recipe with the authorization
above in hand.

### 2026-10-24, P3.5 remainder — the two guards were built, measured, and set down again

Both of the guards P3.5 still owed were written and run. V2-21's citation resolver reads the report
through the lane's own comment-blanking pass and, with the macro-definition lines dropped, counts **302
citations over 78 distinct targets, all of which resolve**; the floors that make a blind parser visible
(≥290 citations, ≥70 targets) came from that measurement rather than from a guess, and the negative
control injects `\src{python/quantrisk/experiments/no_such_unit_anymore.py}` into the same text and
requires the pass to return exactly one more citation, so the guard cannot pass by seeing nothing. L4's
dry-resolve guard asks every manifest entry a question the census does not ask — `find_spec`, import
without executing — and all 95 answer yes; its control asserts that the legacy
`uv run python tools/inventory_orphan_code.py` spelling still fails the prefix test, so the guard can
fail on a command that does not import.

Landing them then costs the test-count cascade, and the cost is now measured instead of estimated: two
cases move the pair 548 → 550 and 479 → 481, and a grep of the tracked corpus for those two numbers
returns **seven files** — `README.md`, `docs/interview_defense.md`, `docs/limitations.md`,
`docs/reproducibility.md`, `paper/technical_report.tex`, six plant anchors in
`python/quantrisk/verification/plants.py`, and the gold lists inside the guard file itself — which is
the project's recorded reason for not adding per-case tests casually, and why this session stopped
rather than carrying a half-cascaded tree: the guards pass in isolation while every counting document
in the repository disagrees with them, so committing them now would have shipped a red lane with a green
commit message. The work is not lost — `build/p35-two-guards.patch` holds the 112 added lines, and the
resume step is to apply it and re-derive the seven files in one commit, letting each guard name its own
stale quotations rather than transcribing digits.

Two hazards surfaced on the way and are worth carrying forward. The masked-text pass sees fewer
citations than the raw brace pass V2-21 used (318 → 302) because the report's commented preamble
*documents* the `\src{path}` macro; a floor copied from the earlier figure would have reddened the new
guard on its own first run. And `\\src{path}` with an unescaped `path` token appears in that preamble,
which is why the resolver splits citation arguments and drops units that are not path-shaped — a naive
splitter reports the macro's own documentation as a dead citation.

### 2026-10-24, P3.5 closes — the two guards landed and the counting pair moved to 550 / 481

The 112-line patch was applied and the cascade paid in the same commit, which is the only order that
leaves a green lane. Both guards pass and the counting documents agree with them: **550 pytest tests with
the oracles, 481 collected offline**, and the full §7 suite is green at those numbers (pytest 550 passed,
offline probe `collected: 481`, ruff/format/mypy/clang/ctest/validate/manifest/plant-list all rc=0).

Nine sites in seven files carried the old pair and each was re-derived to it rather than caveated: the
report's headline sentence (plus the PDF rebuild), four phrases in `docs/reproducibility.md`, three in
`docs/interview_defense.md` including its provenance row, two in `docs/limitations.md` #63, four plant
anchors in `python/quantrisk/verification/plants.py`, and six census-gold entries in the guard file.

Two ways that cascade nearly lied about being finished, both worth keeping:

* A `grep 548 | grep -v 368` census of the corpus -- written to exclude the unrelated C++ assertion total
  `548,368` -- hid the one line that carried both figures, because the line containing the stale test count
  *also* contained the assertion count. The filter built to reduce noise deleted the target. The figure
  survived until a guard named it, and the reason it was hard to see is that the prose wraps between the
  number and its noun, so the claim exists only in the folded view.
* The citation guard's floor had to be re-measured rather than inherited: the comment-blanked pass reads
  302 citations where V2-21's raw brace pass read 318, because the report's commented preamble documents
  `\src{path}` and `\newcommand` lines. A floor copied from the earlier number would have reddened the new
  guard on its own first run, which is the same mistake as a denominator that silently shrinks -- it just
  fails loudly instead of quietly.

Ceilings now: `bootstrap_sites_outside_package` 0, `by_path_load_sites` 0, `commands_not_module_path` 0,
`commands_unrunnable_from_the_root` 0, `registry_parity_mismatch` 0,
`tracked_python_files_in_no_static_check_bucket` 0, `external_spend_usd` 0; the two remaining rows
(`plants_not_rejected_by_their_guard`, `installed_user_identity_mismatch`) still skip for want of their
precondition, the first resolved by the end-of-Phase-3 sweep and the second by Phase 4's clean-venv wheel.
V2-21 is closed by its guard; V2-23 is closed by the declaration in `tools/refactor_ceilings.json`;
L1 holds with zero undeclared movement.

### 2026-10-24, P3.6 — the CLI gains `run` over the registry, and four commands get pinned

D6's one new subcommand is a projection of the task registry, not a second catalogue: `quantrisk run
--list` prints the registry's own `(id, module, artifact)` triples and the count of them, and
`quantrisk run <id> [--out DIR]` executes that entry through the interpreter (`runpy.run_module` with
`run_name="__main__"`, the `-m` semantics) rather than through a file beside the CLI, which is the only
thing that can work against a wheel with no checkout. `2` is a rejected request (unknown id, or no id)
and `1` is a study that ran and said so; collapsing them would make a typo look like a regression.

Four guards, four cases (550/481 → **554 with the oracles, 485 collected offline**), and every one of
them was shown to be able to fail before this was written:

* `test_cli_run_lists_every_registered_task_and_the_package_agrees` is the L5 parity question asked
  through the installed surface, two-sided as P3.1 established: the listing comes from the registry,
  the expected modules from a filesystem walk of the two shapes a runnable unit has
  (`experiments/*/__main__.py`, `benchmarks/*/*.py`), and neither enumeration reads the other. The walk
  caught a bug in its own first draft twice over: a filter that skipped every file whose name begins
  with an underscore deleted all fourteen `__main__.py` studies and left only the five benchmark
  modules, and deriving the module from the filename instead of the path's parts named what `-m`
  executes as `quantrisk.experiments.pricing_validation.__main__` when the runnable unit is the
  *package*. Both readings are now the shipped ones -- fourteen studies and five benchmarks, nineteen
  rows -- and the guard asserts the equality in both directions.
* `test_cli_run_executes_a_task_into_the_root_it_is_given` runs a real study into a `tmp_path` and then
  reads the artifact it wrote, asserting its recorded `command` is the registry's invocation. A `run`
  that executed some other program would still exit 0, so the exit code alone is not the evidence.
* `test_cli_run_distinguishes_a_typo_from_a_bare_run` pins the two rejection messages apart, because a
  reader who has already seen `--list` should not be told to consult `--list`.
* `test_cli_pre_existing_command_outputs_kept_their_contracts_when_run_landed` fingerprints the three
  earlier commands' printed shapes (11 lines for `validate`, 63 for its `--json`, 32 for `demo`, 8 for
  `benchmark`) and pins the parser's own usage set to the four names, so a fifth command cannot arrive
  quietly. The fingerprint is taken over a fold, not over bytes, and two machines taught the fold what it
  needs: a digit-only fold left `benchmark` fingerprinting **twice** across four runs of one unchanged
  build (`9db3461feed27779` / `87ebf00e4a8d43aa`), because its timings are right-aligned and a value
  gaining an integer digit shifts a pad space; and a digit-plus-space fold still failed **on the runner**,
  because `validate` prints this build's compiler, commit and host, which are letters. Absorbing
  `platform.platform()`, every `build_metadata()` value, every number with its sign and separators, and
  runs of horizontal space is what makes the contract the thing under test.

Falsification was done as a harness rather than as declared plants, and the difference is worth keeping:
`build/v2-p36-falsify.py` snapshots `python/quantrisk/cli.py`, applies one of five defects, runs the CLI
tests, and writes the snapshot back, asserting the file is byte-identical after every plant. Each defect
reddens exactly one test and names it -- drop the last listed task → the parity guard; make a bare `run`
repeat the unknown-id message → the exit-code guard; skip the `runpy` call but print PASS → the execution
guard; reword `validate`'s summary line, or add a fifth subcommand to the parser → the contract guard. A
plant that cannot fire is the failure mode this repo has been bitten by (`#103`), so the harness prints
`rc=` alongside the red count: a collection error exits 2 and prints no `FAILED` lines, which is not a
clean run.

The cascade was paid in the same commit as the guard, as P3.5 established: **23 changed lines across six
files** carry the new pair -- four in `docs/reproducibility.md`, five in `docs/interview_defense.md` (one of
them its provenance row), two in `docs/limitations.md` #63, two in `paper/technical_report.tex`, four plant
anchors in `python/quantrisk/verification/plants.py`, and six census-gold entries in the guard file. Line
counting is not claim counting here, and this repo already has a finding for why: in four of those six
files the pair sits on opposite sides of a line break (`554 pytest tests with the validation` / `oracles
installed, 485 collected without them`), so the 23 lines are fewer statements than they look, and only the
folded view the guards read sees the claim at all. The report was then re-typeset from the corrected tex
(bundle `d2d7be3ba44c`, PDF `daf891282ae2`, 6 sources).

Seven documents describe the command surface, and each says something different about it, so each was
edited for its own reason rather than by pattern: `README.md`'s front-page block and
`docs/reproducibility.md`'s fresh-clone sequence gained a `run --list` line (the front page is where a
reader decides what this is, the reproduce block is where they execute a study); `docs/architecture.md`'s
mermaid node now lists four; `CONTRIBUTING.md` now says the CLI's *four* subcommands are frozen;
`INTERFACE_ROADMAP.md:167` keeps its audit-time wording ("three subcommands already ship") and carries a
dated amendment beside it, because that row is the evidence for adopting the CLI at all;
`docs/interview_defense.md`'s one-line scope statement moved with it. `docs/project_scope.md` §10 gained
the Phase 9 block it never had. `CONTRIBUTING.md` has pointed at §10 as the list of frozen surfaces since
it wrote that sentence in Phase 14 (`f526171`), and the CLI was never in it -- so the instruction that
tells a contributor "extending a frozen surface means a new type, not a new field" was describing a
document that did not carry the surface it named. The new block states the contract the test enforces: the
output shapes are pinned, and `run` is a projection of the registry.

Two things this phase did **not** claim, both owned by Phase 4. The docstring originally said an installed
wheel can enumerate *and execute* the published studies; what was proven is every study executing in a
checkout (the 19/19 replay below), and a docstring is not a wheel test, so the sentence now states what is
proven -- the list and the targets are the registry's own entries, resolved by module path -- and Phase 4's
clean-venv wheel proof owns the rest. And
the four-command count is prose the claim inventory cannot see -- measured, not assumed. `command` and
`commands` are both in `_REPORT_NOUN_BODY`, yet `_extract_claims` over the rehearsal sheet returns nothing
for `the four-command CLI` while the same words written `the four commands` do extract: the rule needs
whitespace between the numeral and its noun, and a hyphen removes it. #100 closed the hyphen *before* a
number; this is the hyphen *after* one, and it is #102's recall boundary rather than a new claim. Rewriting
the phrase to be legible was declined for a specific reason: a legible claim must then be owned, cited or
declared, so the sentence would have pulled the census ratchet and the ownership table into a phase whose
subject is a command line. The document says four; the guard knows which four.

Ceilings unchanged and still zero where they were zero; no artifact content moved, because P3.6 ran no
study into a committed path -- the studies it executed wrote under `build/p36-all`, and the manifest
verified `0 on disk but not in the manifest` afterwards.

Gate lane after all of it, on this tree: ruff, ruff format (226 files), mypy over 62 source files,
clang-format, ctest 204/204, `quantrisk validate` 7/7, `pytest -q` **554 passed**, manifest "Evidence is
intact", offline probe **485 tests collected**, plant inventory lists with rc=0.

**CI, and the one guard it broke.** Run 40077546383 on `1313c51`: `Format and static checks` and the macOS
parity lane passed, `Benchmark suite against live oracles` passed, and `Configure, build, C++ tests, Python
tests` → *Python tests (pytest, fully offline)* failed on
`test_cli_pre_existing_command_outputs_kept_their_contracts_when_run_landed` with
`quantrisk validate` → `27de67ecc3ba5772` against the pinned `82047dafac7aa0a5`. The defect was in the
guard, not in the CLI, and it was the same class as everything else this phase has met: the fingerprint was
taken over a fold that collapsed digits and horizontal space, while `validate`'s second line prints this
build's **compiler, build type and commit** and `benchmark`'s first prints `platform.platform()`. Those are
letters. The guard had pinned the machine that measured it, so it could only ever be green on one machine
-- which is why the local lane said nothing.

**The fold, widened.** It now removes identity before it removes numbers: `platform.platform()` and every
`build_metadata()` value become `<id>`, then a number with its sign, thousands separators and exponent
becomes `#`, then runs of horizontal space collapse. The four pinned shapes re-measured to
`1641f50f239d95da` (`validate`), `0e920879a7834e6c` (`validate --json`), `e077aed0cd074780` (`demo`) and
`cb18d49dabffd62c` (`benchmark --iterations 2`), stable across two in-process passes, and the failure
message now prints the folded text so a future cross-environment red names its own line rather than two
opaque digests. Run 40155860918 on the correcting head `60ed21b`: **all four jobs success**, including the
offline lane that had failed, and the two figures in the entry above were corrected rather than caveated --
the fold's `9db3461feed27779` / `87ebf00e4a8d43aa` pair stays as the record of the *right-alignment*
problem it also solved, because that one was real and is a different thing.

**What the widened fold is tested against.** A fold that absorbs identity can also absorb a contract change,
so the guard simulates the other machine instead of trusting this one: it takes the captured text, swaps in a
second toolchain's identity -- different compiler, host, commit, arch, build type and flags, plus version --
and requires that text, folded against *that* identity, to equal the fold of this machine's text. Two details
keep that honest rather than tautological: `assert swapped != printed` fails if the substitution found nothing
to replace, so the simulation cannot silently degenerate into comparing a text with itself; and the stand-in
starts from `dict(build_metadata())`, this build's own key list, so a metadata field added by a future phase is
carried on both sides instead of going stale-and-green or stale-and-red. Two controls
run against it. `build/v2-p36-falsify.py` plants five defects in `cli.py` and restores the file byte-identically
after each (snapshot digest `66e7dca05e75204d`): drop the last listed task, repeat the unknown-id message on a
bare `run`, skip the `runpy` call but print PASS, reword `validate`'s summary line, and add a fifth subcommand
to the parser -- each reddens exactly one test, and the fifth fails on the *command-set* assertion inside the
contract guard rather than on its digests, which is the point of having it. `build/v2-p36-falsify-fold.py` then
attacks the guard itself in a copy under `build/`: it deletes the identity absorption, re-pins all four digests
under that weakened fold -- exactly the repair that would turn the CI red back to green while fixing nothing --
and asserts both directions. The honest copy comes back `rc=0`; the defective copy comes back `rc=1` at the
comparison line (`assert elsewhere == _fold_cli_output(printed)`) and *not* at the pinned loop. Attribution is
by the reported line number read against the copy's own text, because pytest echoes every assert statement's
source into the traceback and the message strings cannot say which one fired.

**D6's user-facing claim, measured.** `build/v2-p36-run-all.py` enumerates the tasks through
`quantrisk run --list`, executes all nineteen through `quantrisk run <id> --out build/p36-all`, and checks each
wrote the artifact its registry row declares: **19/19 rc=0 in 261 s**, and no committed path was touched -- the
manifest still verifies `0 on disk but not in the manifest`, and D5's one re-run remains the only one. Their
content digests were compared with the committed ones under the evidence chain's own volatile-stripping rule:
**15 of the 19 are identical**, and the four that are not (`monte_carlo_vs_analytic`,
`path_dependent_vs_quantlib`, `pricing_vs_quantlib`, `two_factor_error_bound`) each differ in **exactly one
leaf** -- three times `csv` and once `figure_status`, the fields by which an artifact quotes the root it was
told to write into (`benchmarks/quantlib/results/x.csv` → `build/p36-all/benchmarks/quantlib/results/x.csv`).
No result field moved anywhere in the nineteen, which is the strongest form of the claim this phase makes: the
CLI route reproduces the published mathematics. It also exposes a rule that is latent rather than broken:
`VOLATILE_KEYS` strips a path under the key `path`, so these two echo fields count as content, and a relocated
replay therefore reads as movement. Nothing committed is produced with `--out`, so no digest today depends on
it; deciding whether those fields should carry repo-relative paths -- the published bundle's actual fact -- or
whether the key list should learn the two names changes what a content digest covers, which is an adjudication
for Phase 5's ceilings review rather than a cleanup to slip into a refactor.

**One tool line, found by being misled twice.** `tools/rewrap_docstrings.py` without `--apply` prints the tally
of the rewrite it *would* make -- `docstrings reflowed: 1`, `lines still longer than 100: []` -- and writes
nothing. I read that as a completed repair twice, and nearly filed the tool as dishonest when ruff stayed red on
lines it never touches: the tally describes the proposed file, and the remaining E501s were comment and
f-string lines. It now prints `dry run: <path> not written; pass --apply to write the rewrite`, and
`test_a_second_run_finds_nothing_left_to_do` asserts both halves of that -- the sentence in the output and the
file byte-unchanged -- with the notice deleted to prove the assertion reddens (`rc=1`, one failed). No pytest
case was added there, so the pair above stays at 554/485.

### 2026-10-25, P3.7 — static checks follow the code, the census reads its own declaration, and the formatter says what it walks

D7 and L9, one commit's worth of work, plus V2-05's formatter corpus. Three things had to be true: every
tracked Python file sits in exactly one static-check bucket, the bucket table lives in the policy asset
rather than in the code that reads it, and the count that everyone quotes as "Python formatted" names the
corpus it actually walks.

**`mypy` extends, and four real errors come out of `tools/`.** The lane's target list is now
`uv run mypy python/quantrisk tools` -- `Success: no issues found in 73 source files`, where the same
command over `python/quantrisk` alone reports 62. The eight repository tools became a package at P3.4 and
the type checker never followed them, which is D7's exact failure mode: a migrated directory in no bucket
at all. Four errors surfaced on the first run over it, and they are named here from the instrument, not
from memory -- the fix had already landed, so the HEAD versions were exported to `build/p37-head-tools` and
checked there, which returns `Found 4 errors in 2 files (checked 3 source files)`:

- `tools/rewrap_docstrings.py:59` and `:212`, `"stmt" has no attribute "value"` [attr-defined]. The tool
  assumed the first statement of any defensible body is a string expression; mypy knows a `stmt` may be
  anything, so the walk now tests `ast.Expr`, `ast.Constant` and `str` before reading `.value`, and refuses
  a literal with no recorded line range.
- `tools/build_evidence_manifest.py:239` and `:241`, `Value of type "Collection[Collection[str]]" is not
  indexable` [index]. The manifest's `payload` literal is built by inserting `entries` (a list of dicts), so
  the inferred value type is `Collection[Collection[str]]`, and the two `payload["totals"]["bytes"]` reads
  below it index something mypy has no right to say is indexable. Annotated `dict[str, Any]`, which is what
  the JSON writer treats it as anyway.

**The census reads the declaration instead of being the declaration.** `static_check_coverage` used to
hard-code `PACKAGE_DIR` as "the mypy target", so the collector certified a scope the lane could change
without noticing. It now has three inputs, each from a different owner: the target list parsed out of
`.github/workflows/ci.yml` (and it raises if the workflow does not have exactly one `mypy` step, because a
census that has to *choose* between two lanes is inventing a policy), ruff's own inclusion log, and the
`bucket_expectations` table in `tools/refactor_ceilings.json`. The partition is asserted, not assumed --
`sum(buckets) == len(corpus)` and no file named by two targets -- and mypy's reported 73 is compared against
the enumeration of both targets (62 + 11), so a target list that stops matching the lane reddens the
instrument rather than the code. Buckets: **73 in "mypy and ruff", 34 in "ruff only", 107 total, 0
uncovered, 0 outside their declaration**. The first reading of this metric on this tree, before any
directory had a declaration, was **107 -- every file in it**, which is the difference between a measured
partition and an absence; that reading is in the row, and so is the reason `tests` is declared `ruff`-only:
`uv run mypy tests/python` at P3.7 reports **48 errors in 10 files** over 34 checked sources, none of them a
bug in a test. Declaring that is a decision a reader can disagree with; leaving it undeclared is the silence
L9 forbids.

**Two `measured_at_baseline` fields I wrote and then corrected.** Both new rows first said `0`, which claims
a reading at the Phase 0 baseline that nobody took. For the static-check key the claim is not merely
unsupported but impossible -- the metric *is* a comparison against this row's own declaration, and the row
did not exist at the baseline -- so both are now `null` with a `baseline_note` naming the first real reading
and where it was taken. The precedent the file already carries is the registry row's "unmeasurable at the
Phase 0 baseline because the registry did not exist"; the error was mine, made while writing the row, and it
was caught by re-reading the row rather than by a guard, which is the class of thing the guards here do not
cover.

**The ceilings file is measured on the runner for the first time.** CI gained `refactor ceilings` --
`uv run python -m tools.inventory_orphan_code --check-ceilings` -- which prints every key with its value,
its ceiling, and its phase, and exits non-zero on the first breach. Until this commit only a laptop ever
evaluated §4.3's policy asset, so a key whose corpus had silently shrunk -- P3.5's command-classifier
defect, exactly -- would have stayed invisible between sessions. The lane prints honest `SKIP`s for the two
keys whose corpora live in gitignored scratch (`installed_user_identity_mismatch`, awaiting Phase 4's wheel;
`plants_not_rejected_by_their_guard`, whose verdict is the sweep's own summary line). Rows: 9 to **10**.

**V2-05: the formatter count is a census of three kinds, and now it says so.** `formatter_census` differences
Ruff's inclusion log against `git ls-files '*.py' '*.pyi' '*.md'`, both directions named, with the printed
tally as a third reading. Measured: **226 = 226**, composed **107 `.py` + 8 `.pyi` + 111 `.md`**, and the log
admits **112** further paths that are of none of those kinds -- which is the fact that made `226 files already
formatted` a misleading quotation, and the reason `docs/integrity_audit.md` 62(d) gains a dated clause rather
than a restatement. Its own diagnosis there (spread = machine) was left un-reopened: the two trees that
produced 164 vs 165 are gone, and an unreconstructable reading is not a refuted one; what changed is that the
corpus is now the first suspect instead of the last.

**Two plants, and one harness property that split this phase's proof across the commit boundary.**
`python/quantrisk/verification/plants.py` gained `formatter-census-sees-a-page-no-commit-declares` (kind
`tree`: writes an untracked, un-ignored `experiments/_mutation_probe/page.md`, requires the census guard to
reject its existence, deletes it, requires green again) and `ci-lane-drops-a-declared-type-checked-directory`
(prose: `uv run mypy python/quantrisk tools` -> `uv run mypy python/quantrisk`, guarding the CI-lane test).
Inventory **172 -> 174**. The first was proven standalone on the working tree:
`1/1 planted defects were rejected by their guard.` The second could not be, because the harness refuses to
plant on a target that differs from HEAD -- `target-already-modified: these mutation targets differ from HEAD
-> .github/workflows/ci.yml`, exit 2. That refusal is correct and load-bearing: a plant restores its target
from HEAD bytes, so firing it here would have destroyed the very lane edit being falsified. The consequence
is a rule worth having written down: **a plant whose target file this phase edits cannot be falsified before
that file is committed**, so the phase's own falsification proof is necessarily post-commit and is recorded
below rather than claimed here.

**The counting pair, and the leg the guard found that I did not.** One new pytest case moves the pair
**554/485 -> 555/486**, and the cascade is 23 lines across six files: `paper/technical_report.tex`,
`docs/reproducibility.md`, `docs/interview_defense.md`, `docs/limitations.md` (item 63), four plant anchors in
`python/quantrisk/verification/plants.py`, and six census-gold entries in `tests/python/test_artifact_metadata.py`.
Each replacement asserted its anchor's occurrence count before writing, which is what caught the two
`"485 tests",` and three `"554 pytest tests",` entries as one list per document rather than six separate
finds. What my pass did **not** find: adding two plants also moves the *sweep* count, and
`docs/interview_defense.md:1037` annotated the runner's verdict as `# 172/172 planted defects rejected` -- a
number no grep of mine was looking for, since every pattern I ran was keyed to 554 and 485. The guard found
it in the lane: `test_a_command_line_that_counts_plants_counts_the_declared_ones` reddened with
`docs/interview_defense.md annotates the sweep as 172/172 while the harness declares 174`, inside a run of
`1 failed, 554 passed`. Re-keying the document and its plant
(`docs-command-comment-counts-superseded-plants`, anchor on that very comment) in the same pass is 62(c)'s
one-pass enumeration working as designed -- and the honest reading of this entry is that the instrument, not
the author, is what kept the phase from shipping a disarmed plant.

**Three documents corrected rather than annotated.** `REFACTOR_PROMPT.md` §7 step 4's lane list now carries
the extended `mypy` command (the prompt is the resume-where-I-left-off artifact, and a step 4 that runs the
narrower scope measures a tree the phase no longer has). `CONTRIBUTING.md` §2's gate block, whose comment
literally says "the scope CI enforces", likewise. `docs/limitations.md` item 7 was stale twice over: it
still calls `mypy` *advisory*, which stopped being true when finding 12 was surfaced by running it, and its
scope claim died with this commit; it keeps its Phase 1 sentence as history and carries a dated amendment
naming the current target list and the declared `tests` bucket.

**The report follows its tex.** `uv run python -m tools.build_report` re-rendered after the pair moved:
bundle `5d43a049202a`, PDF `7649a2c60cd5`, 1,005,924 bytes -- same byte length as the render it replaced,
because `555` is as wide as `554`. The evidence manifest is untouched and verifies (`95 OK`,
`0 on disk but not in the manifest`, "Evidence is intact"), which is the expected shape: the manifest hashes
artifacts, not the paper.

**One edit the new CI step forced.** The collector resolved its tools as `REPO_ROOT / ".venv" / "bin" /
"ruff"`, which had never mattered while only a laptop ran it, and matters the moment a runner does: an
absolute path into a checkout is a fact about the machine, not the lane. `project_binary()` now takes the
project's own venv first -- deliberately, because the census is a reading of *this* Ruff's walk and a PATH
lookup could answer the question about another tool -- falls back to `shutil.which`, refuses by name if
neither exists, and the resolved path is printed inside both readings (`instruments` in the static-check
corpus, `binary` in the formatter census). The new formatter test resolves the same way. The absolute path
still appears -- in the printed reading, where it is a *reported* fact about the run that measured it,
which is exactly what lets a runner's reading be told apart from a laptop's.

**Gate lane on this tree, after every edit above.** Eleven commands, each exit code taken from the command
and never from a pipeline stage: `ruff check .`, `ruff format --check .` (226 files), `mypy python/quantrisk
tools` (73 source files), clang-format over the C++ corpus, `ctest` 204/204, `quantrisk validate` 7/7,
`pytest -q` **555 passed in 206.82 s**, the manifest verifier ("Evidence is intact", `0 on disk but not in
the manifest`), the offline probe (**486 tests collected**), `-m quantrisk.verification.runner --list` (174
plants), and `--check-ceilings` with all ten keys at or under their ceiling. **All eleven rc=0.**

**Same-day amendment: the second plant, fired where it can be fired.** With `3f5245b` committed,
`--only ci-lane-drops-a-declared-type-checked-directory` returns `1/1 planted defects were rejected by
their guard.` with exit code 0 and `git status --porcelain` empty afterwards -- the workflow restored
byte-identically, so the lane edit survives its own falsification. Both of P3.7's plants are therefore
proven, one on the working tree (`formatter-census-sees-a-page-no-commit-declares`, before the commit
because its target is a file the sweep creates rather than edits) and one after it. The five plant anchors
the counting cascade re-keyed -- `# 486 tests collected offline`, `and 555 pytest tests with the
validation`, `# 174/174 planted defects rejected`, `oracles installed, 486 collected without them`, and
`# 555 pytest tests with the `oracles` extra here` -- are covered by the harness's own one-pass
enumeration rather than by firing each one: `tests/python/test_mutation_suite.py` is 23 green, and the
staleness that enumeration is designed to catch is exactly what fired once in the lane (the 172/172
annotation). The full 174-plant sweep stays scheduled for the end-of-phase falsification run, with the
`plants_not_rejected_by_their_guard` ceiling reading the declaration on the runner and the verdict from
this file, which is the split P3.2 recorded and this phase did not change.

**CI on the P3.7 head.** Run 40161363131 on `dbf0176`: **all four jobs success** -- `Format and static
checks`, `Configure, build, C++ tests, Python tests`, `macOS native C++ and Python parity`,
`Benchmark suite against live oracles`. Read from the job's own step list, not from its colour: step 9 of
the lint job is `refactor ceilings` and its conclusion is `success`, so the ceilings file was evaluated
on the runner, for the first time, and it ran rather than skipped.

**What the runner measured, and why that is the phase's best evidence.** The step's own log carries the
two P3.7 readings, and they agree with the laptop on every number while naming a different tool:

- `static_check_coverage`: `mypy_command` `uv run mypy python/quantrisk tools`, `mypy_targets`
  `["python/quantrisk", "tools"]`, `mypy_enumerated_per_target` `{"python/quantrisk": 62, "tools": 11}`,
  `mypy_reported_source_files` 73, `mypy_two_sided_agreement` true, `ruff_admitted_python` 107,
  `ruff_admitted_non_python` 112, `tracked_python_files` 107, `undeclared_directories` `[]`,
  `uncovered_paths` `[]`, `files_outside_their_declaration` 0, buckets `mypy and ruff` 73 and
  `ruff only` 34.
- `formatter_census`: `reported_already_formatted` 226, `reported_total` 226, `tracked_formattable` 226,
  `walked_formattable` 226, `walked_other_kinds` 112, exit 0.
- `instruments` / `binary` resolve to `/home/runner/work/quantrisk-plus-plus/quantrisk-plus-plus/.venv/bin/
  {mypy,ruff}` -- the absolute path the laptop cannot share, now printed instead of assumed, which is what
  makes the two readings comparable rather than merely equal.

The 107 / 73 / 34 / 226 / 112 quintet on a Linux runner is the shape `docs/integrity_audit.md` 62(d) could
only assert from one side: two environments, one named corpus, no spread. P3.7's census is what turns that
from a hope into a reading.

**Amendment, same day: one stale sentence P3.6 left behind.** `pyproject.toml`'s `[project.scripts]`
comment still said the CLI "is three commands", which P3.6 made four and no guard sees, because the
comment is prose inside a build file and the contract guard reads the parser, not the packaging. Corrected
in place, and it now names the second half of D6 as well: `run` reaches a registered study through the
registry rather than a path the packaging had to learn about. `docs/portfolio_audit.md` keeps its "Three
commands" line: the document declares itself a record "against the repository as of `v1.0.0`", so that
sentence was true when written and stays.

### 2026-10-25, P4.1 — the wheel is installed outside the checkout, and the surface says what it can do

§11 item 1, and the two register rows that made it a lie if skipped: V2-11 (the fixture corpus is not
packaged and `available()` answered as if it were simply empty) and V2-14 (a shipped module shells out
to git and reports nothing when git cannot answer). The proof is instrumented rather than narrated:
`tools/verify_installed_surface.py` takes a venv interpreter and a working directory, and answers the
four questions §11 asks. It is a tool, not a pytest case, because building a wheel and creating an
environment costs minutes per commit, and a suite that spends them teaches people to skip the suite --
the same reasoning §9 records for the mutation sweep.

**What was built and where it resolved.** `uv build` produced a 2,803,517-byte
`quantrisk-1.9.0-cp312-cp312-macosx_27_0_arm64.whl` and a 4,844,061-byte sdist. The environment was
created *outside* the checkout at `/Users/jackson/quantrisk-p41-env`, so the venv's own path can never
be the string the identity assertion is looking for; installing the wheel alone pulled a fresh
dependency set -- `numpy 2.5.4`, `pandas 3.1.0` -- which is not the lock's pinned pair of 2.5.3 and
3.0.6, and that is the point: an installed user resolves against the ranges in
`[project.dependencies]`, not against `uv.lock`. The probe then read
`module = /Users/jackson/quantrisk-p41-env/lib/python3.12/site-packages/quantrisk/__init__.py`,
`prefix = /Users/jackson/quantrisk-p41-env`, `version = 1.9.0` matching `pyproject.toml`, and
`in-checkout: False`. `quantrisk validate` passed 7/7 *there*, printing `commit unknown` for the
configure-time stamp -- an installed build has no configure-time git, and says so.

**The registry promise, checked from outside.** `quantrisk run --list` in the installed environment
enumerated 19 ids, set-equal to `TASKS` and agreeing with its own tally line, from a working directory
that is not inside the repository. One offline study executed end to end through the CLI with an
explicit `--out`: `linearisation_error_bound` returned rc 0 and wrote
`linearisation_error_bound.json` under the root it was pointed at, not beside the package.

**V2-11, and the number that was measured after the fix rather than before it.** The census that ran
first -- `build/p41-surface.sh`, 19 tasks through the installed CLI, each exit code taken from the
command -- found `real_data_risk_study` refusing on `No module named 'scipy'`: the oracles blocked the
fixture question entirely. So a second environment was built with `[oracles,plot]` installed, and there
the refusal is the one §11 asks for:
`FixturesNotShipped: no fixture corpus at .../quantrisk-p41-env-full/lib/python3.12/data/fixtures: that
is where the repository-relative rule points from this install, and no install carries the corpus there
-- the committed snapshots live in `data/fixtures/` of a QuantRisk++ checkout, which the wheel does not
package.` Previously that path produced `[]`, which is indistinguishable from a checkout that has no
snapshots. `available()` now refuses when the *default* root is absent and keeps returning `[]` for a
root the caller names, because those are different questions; `load()` refuses the same way before it
can be read as "this project has no data". Nothing in the refusal generates a series: V1 §4 forbids
synthesised market data, and §11 names a convenient fallback as the same defect.

**V2-14, answered in the artifact rather than in a comment.** `working_tree_state()` used to return
`{"working_tree_dirty": None, "uncommitted_paths": []}` wherever git could not answer. The `None` is
right for the field and wrong for the reader -- it is the same bytes an unreadable tree and an
uninitialised repository produce -- so the absence now carries `git_unavailable_because`, filled by
`git_availability()` with one of three named conditions: no `git` on PATH, git refusing to run, or the
resolved root not being a work tree (with git's own exit code and first stderr line quoted). The test
pins both directions, including the assertion that *here* the field is absent and `git answers`.

**One study is not runnable from an install at all, for an honest reason.**
`sixth_book_crossing_map` validates the sixth book against the committed fifth-order artifact, so it
reads a repository file regardless of `--out`, and its failure said only `... is not inside a
QuantRisk++ checkout: no ancestor holds pyproject.toml and .git; refusing to guess at a root`. It now
says that it validates against `CONTROL_TASK.artifact`, which only exists in a checkout, and keeps the
root walk's words as the clause behind it. A refusal is only useful if it names the thing that is
missing; `checkout_root()` was right and merely uninformative about *why* the caller cared.

**The census result is registered, not quietly absorbed.** Of the 19 tasks, **4 run from a bare wheel**
(`fifth_order_crossing_map`, `linearisation_error_bound`, `mc_speed`, `second_book_crossing_map`); 8 fail
on `matplotlib`, 2 on `scipy`, 1 on `cvxpy`, 3 exit 2 inside the QuantLib validators, and
`sixth_book_crossing_map` is the checkout-only study above. That is **V2-24**, registered with the
population, the command that measured it, and the reason it is not fixed in this commit: making the
requirement per task means widening the surface `run --list` publishes, and P3.6 froze that shape on
purpose, so it is a deliberate contract change with its own guard rather than a side effect of a
documentation phase. The residue the refusal leaves -- an empty four-directory tree with no files, which
the probe now counts separately as `empty_directories_left` -- is the same shape
`docs/integrity_audit.md` 62(e) recorded for the sweep's probe directories: recorded, not cleaned, and
no published artifact depends on it.

**The instrument `62(d)` needed caught this phase's own file.** The first P4.1 suite run reddened
`test_the_formatter_walks_exactly_the_tracked_files_of_the_kinds_it_accepts` with
`the formatter walks ['tools/verify_installed_surface.py'], which nothing tracks` -- the new tool existed
on disk, was neither tracked nor ignored, and had moved every published formatting count by one before
any commit did. The guard written yesterday for a *historical* mis-attribution fired on the phase that
followed it, which is the only test of such a guard that matters. Staging the file cleared it; the count
is 227 now, and the census still reads 0 in both directions.

**Two guards, two plants, and the pair.** V2-11 and V2-14 each carry one case
(`test_an_install_without_the_corpus_refuses_instead_of_listing_nothing`,
`test_an_absent_git_reports_which_kind_of_absence_it_is`), moving the counting pair **555/486 →
557/488** across 22 replacements in the same six files, plus the sweep annotation
`# 174/174 planted defects rejected` → `176/176` and its own plant anchor. Two plants were added --
`installed-corpus-refusal-falls-back-to-silence` (anchors on the `if root is None:` branch) and
`git-absence-reports-a-blank-instead-of-a-cause` (anchors on the `git_unavailable_because` field) -- so
the inventory is **176**. Both of their targets hold this commit's edits, which is the rule P3.7 wrote
down: a plant cannot be fired against a dirty target because a restore would take the fix with it, so
both proofs are scheduled on the committed head and recorded here after the fact.

**The report follows its tex.** Re-rendered after the pair moved: bundle `bfcc63e33c6b`, PDF
`d0035e180c36`, 1,005,924 bytes; the evidence manifest is untouched and verifies, because the paper is
not among the 95 artifacts it hashes.

**Gate lane on this tree.** Eleven commands, each exit code taken from the command itself: ruff, ruff
format (227 files), `mypy python/quantrisk tools` (74 source files), clang-format, ctest 204/204,
`quantrisk validate` 7/7, `pytest -q` **557 passed in 96.71 s**, the manifest verifier ("Evidence is
intact"), the offline probe (**488 tests collected**), the plant inventory (176 lines) and
`--check-ceilings`. All eleven rc=0.

**Amendment, same day: both plants fired on the committed head.** `c1eb53a` holds the two files these
plants mutate, so the sweep could run against them:
`--only installed-corpus-refusal-falls-back-to-silence` and
`--only git-absence-reports-a-blank-instead-of-a-cause` each print
`1/1 planted defects were rejected by their guard.` with exit 0, and `git status --porcelain` is empty
after each pair -- the fixtures branch and the `git_unavailable_because` field both restored
byte-identically. This is the P3.7 rule applied a second time, in the phase right after the one that
wrote it down: neither of these could have been proven before the commit, and claiming them before the
commit would have been exactly the leak §16 forbids.

### 2026-10-25, P4.2 + P4.4 — the documents are re-derived from the tree, and one of them is now executed verbatim

§11 item 2 and item 4 together, because item 4's proof is the thing item 2's re-derivation had to
produce: a documented command that a runner executes as written, rather than a paraphrase of a lane.

**The layout block was understating the package it documents.** `docs/architecture.md` §5 is headed
"as it actually is" and is policed by `test_every_path_the_architecture_document_declares_exists`,
which checks one direction: every path the block prints has to exist. That direction cannot see an
omission, and six shipped paths had gone undeclared -- the `benchmarks/` and `verification/`
subpackages and the `api`, `checkout`, `cli`, `_reexport` modules. The block now names them, and the
guard reads the other way too: it enumerates the tracked contents of `python/quantrisk/` (the
extension-stripped spellings normalised, `__init__.py` and `__pycache__` exempted by name) and refuses
anything the block does not claim. It was forged before it was believed: deleting `verification` from
the block returns `the tree holds ['python/quantrisk/verification'], which §5 presents as the layout
without naming it`, and the file restored byte-identically. The plant
`architecture-layout-omits-a-shipped-subpackage` keeps that direction permanently falsifiable.

**§7's lane list named three retired paths.** `REFACTOR_PROMPT.md` step 4 still told a resuming session
to run `scripts/verify_evidence_manifest.py`, step 5 `scripts/run_benchmark_suite.py --no-run`, step 6
`scripts/run_mutation_suite.py --list` -- all three retired by P3.4 and P3.2b, so the resume-the-lane
artifact was prescribing commands that exit 2. They now name `tools.verify_evidence_manifest`,
`tools.run_benchmark_suite` and `quantrisk.verification.runner`, and step 4 gained the ceilings lane
P3.7 added to CI, which the list had never been told about. `docs/ecosystem_research.md` carried the
same stale harness path in a present-tense sentence about this repository and was corrected in place;
`PROJECT_SPEC.md` §6 keeps its target diagram as written and gains a Chinese pointer at the real
structure, listing the three declared departures and the fact that creating `scripts/` today would
breach `tracked_python_files_in_no_static_check_bucket` rather than merely age.

**What item 4 shipped.** `CONTRIBUTING.md` §2 documents `uv run quantrisk run --list`, and CI now
executes that exact string as a step of its own (`study-catalogue`) in the job that has already run
`uv pip install -e .`, so the console script exists there for the same reason it exists on a reader's
machine. The guard `test_a_documented_invocation_is_executed_verbatim_by_the_lane` folds both texts and
intersects them: measured, the lane executes **five** documented commands verbatim -- ruff check, ruff
format --check, `mypy python/quantrisk tools`, `python -m tools.run_benchmark_suite --require-all` and
the catalogue line -- and the guard requires the intersection to be non-empty *and* the catalogue
command to be inside it. The plant
`ci-lane-stops-executing-the-documented-invocation` rewrites the step's `run:` to `quantrisk --help`,
which keeps the step, keeps the job green, and is exactly the drift the assertion exists for.

**Two things the sweep claimed were not true, measured and dropped.** The `.pyi` faces beside the eight
domain modules are not hand-maintained residue: `tools/generate_shim_stubs.py` writes them from the
imported module's `__all__` and `tests/python/test_shim_stubs.py` regenerates and compares, so CI
already refuses a stale stub; and `_reexport.py` is live machinery -- all eight façades import
`copy_core_names` from it, which is what makes `from quantrisk.risk import RiskEngine` work at all
because pybind11 binds those submodules as attributes rather than entries of `sys.modules`. A first
flag-by-flag probe of the documented commands also reported four stale flags (`--require-all`,
`--no-run`, `--paths`, `--list`); all four were the probe attributing a subcommand's flags to its
parent invocation -- running each tool's own `--help` shows every one of them offered -- so the
correction went into the probe, not into eleven correct documents.

**The counts.** One case added, pair **557/488 → 558/489** across 22 replacements in the same six
files; two plants added, inventory **176 → 178**, and the rehearsal sheet's sweep annotation and its
plant anchor re-keyed to `# 178/178 planted defects rejected` in the same pass. Report re-rendered:
bundle `3a96b9297e39`, PDF `10324876020c`, 1,005,924 bytes.

**P4.3 is still open, with its scope now measured rather than recalled.** The two real pieces of glue
are `python/quantrisk/experiments/fifth_order_crossing_map/__init__.py:57-59`, which imports
`second_book_crossing_map` as `P18` and then binds `quantrisk = P18.quantrisk` -- a shipped study module
that shadows the package's own name inside itself -- and `tools/run_benchmark_suite.py`'s `MEMBERS`
tuple, which is hand-written and only *cross-checked* against the registry (line 638 refuses an
unregistered key) rather than derived from it. Both are §11 item 3's subject; neither is the
bootstrap-or-by-path residue the ceilings keys measure, because those read 0 sites and have stayed 0.

### 2026-10-25, P4.3 — the glue that was left is a name, and the checker only saw it once the name was gone

§11 item 3 says delete what the registry has made redundant, completely rather than commented out. The
inherited read of this item was wrong in its specifics, and the first act was therefore to measure the
three named targets instead of acting on the description: `bootstrap_sites_outside_package` and
`by_path_load_sites` read **0 sites** and have since P3.4, so there were no bootstrap hacks or by-path
loaders left; `tools/run_benchmark_suite.py`'s `MEMBERS` tuple carries no paths at all (its own
docstring hands the source path, the artifact path and the category to the registry, and line 639
raises `SuiteError` for a member key the registry does not hold), so it is not a second copy of
anything; and the `.pyi` faces beside the eight domain modules are generated by
`tools/generate_shim_stubs.py` and compared by `tests/python/test_shim_stubs.py`, which is the opposite
of hand-maintained. Nothing in that list was dead. The description I had been handed also counted 16
facade stub files; the tree has 8 `.pyi`, and `find` for facade `__init__.py` returns the 19 real
subpackage inits -- the figure was a reconstruction, and it is recorded here rather than repeated.

**What was actually left was one name and four indirections.** Three shipped study modules reached
their siblings through `importlib.import_module` -- `second_book_crossing_map` for `P15`/`P16`,
`fifth_order_crossing_map` for `P18`, `sixth_book_crossing_map` for `P20` -- and the fifth-order
module then wrote `quantrisk = P18.quantrisk`, binding the *package's own name* to another module's
global. `fourth_order_crossing_map` had meanwhile been doing the same job with a plain
`import quantrisk.experiments.restrike_gamma_map as P15`, which is the form the package uses
everywhere else; there is no import cycle among these modules, so the dynamic lookup was residual
shape from P3.3's move, not a constraint. The alias chain went one hop deeper still in the sixth book,
which reached Phase 18's module as `P20.P18` rather than by name.

**The shadow was load-bearing, and removing it found a real defect.** With the line gone, ruff
reported `F821 Undefined name 'quantrisk'` at two uses, which is the shadow doing actual work -- the
module never imported the package it was calling `quantrisk.pricing...` on. Adding the import then
changed what the type checker knew: through `import_module` the sibling is `Any`, so
`distances[order] <= TOLERANCE` type-checked; imported properly, `TOLERANCE` is the `float` it is and
mypy reported `Unsupported operand types for >= ("float" and "None")`, because the guard
`distances[order] is not None` does not narrow a subscript read twice. The fix is the narrowing the
checker wanted -- `within_tolerance` computed from the same iteration, `distance` bound once -- and it
is exactly the class of finding this phase exists to expose: not a bug that fired, a *blindness* that
ended.

**Proof that no published number moved.** The three affected studies were re-run through the installed
CLI into `build/p43-all` and their artifacts compared with the committed ones on the evidence chain's
own digest: `second_book_crossing_map` `c5cdaa4e639a38c1`, `fifth_order_crossing_map`
`66aa1dfaa43884d8`, `sixth_book_crossing_map` `1b034e5c7aee1294` -- **identical on all three**, with
nothing written under a committed path. That is the L1 test, and it is the only reason a name change
inside a published study is safe to make at this point in the project rather than at Phase 6.

**The guard, and the 13 files that are not dead.**
`test_shipped_modules_reach_each_other_by_import_name_not_by_lookup` parses every `.py` under
`python/quantrisk` from disk -- walked, not read from the index, because the plant writes a file
nothing tracks -- and refuses two shapes: a call to `import_module`, and a module-level assignment
binding the name `quantrisk`. `shipped-module-loads-a-sibling-by-name` plants the first shape inside
the package and was rejected by the guard (`1/1 planted defects were rejected by their guard.`), fired
on the working tree because its target is a file the sweep creates rather than edits. Separately, the
collector's orphan census classifies 13 tracked files outside the package as unreachable by import.
Running the collector with `--json` names each one, and they are listed here rather than argued about
because why they are all in that bucket is the same as why this commit exists. Seven are in
`tests/python/` -- `conftest.py`, `test_mutation_suite`, `test_real_data_findings_prose`,
`test_rewrap_docstrings`, `test_second_book_crossing_map`, `test_shim_stubs`,
`test_sixth_book_crossing_map` -- and pytest collects those by path convention, which no import
statement anywhere is. Six are in `tools/`, and each is reached by a command rather than an import:
`inventory_orphan_code` runs as `python -m tools.inventory_orphan_code` from the CI lane and from §7 of
the prompt; `build_report` from CONTRIBUTING.md and from two documents under `docs/`;
`measure_offline_collection` and `rewrap_docstrings` from `docs/project_scope.md`; `generate_shim_stubs`
from no document at all, since only its own docstring and the refusal message a test prints name that
command; and `__init__.py` is the package marker every one of those runs executes on its way to its
module. Nine of the 13 are touched by the blindness this commit removed, seen from the other side: five
of the seven test modules load what they test through `importlib.import_module`, and four of the six
tools modules are loaded by a test the same way. The census parses `ast`, so a dynamic load reads as an
absent import in both directions -- a live module looks dead, and a file that imports nothing looks
unreachable. All 13 stay where they are; what changes is the record. The metric measures *static*
reachability, and these are the files it decided that about.

**The counts.** One case, pair **558/489 → 559/490** across the same 22 replacements in six files; one
plant, inventory **178 → 179**, with the rehearsal sheet's sweep annotation and its anchor re-keyed in
the same pass. Report re-rendered: bundle `a43593112ab9`, PDF `06fb3fc88981`, 1,005,924 bytes.

**The lane, run before the commit.** All 11 lanes of §7 returned rc=0 on the tree this entry ships: ruff,
the 227-file formatter census, mypy over 74 files, clang-format, ctest 204/204, `validate` 7/7, pytest
**559 passed** in 415 s, the manifest verifier ("Evidence is intact.", nothing on disk outside it), the
offline probe at **490 collected**, the plant inventory at 179, and the ceilings gate with each row at its
own ceiling. No published number moved and nothing needed re-running: the three studies this commit
touches were re-run into a scratch root and their digests matched the committed artifacts, which is the
L1 reading D5 asks for.

*CI, read on 2026-10-26.* `949fbef` was pushed and its own run `40269823339` came back **cancelled** -- the
lane is `cancel-in-progress`, and `934651e` landed on the same branch while it was still queued. So the
revision P4.3 shipped on has never executed by itself, and this row says so rather than calling it green:
the four jobs that went green on `934651e` (`40270133682`: format and static checks, build and C++ tests,
oracles, macOS parity) ran the same tree with one test file and this ledger added to it, and the local
lane above ran the whole suite on `949fbef` itself before the commit. Under L13 the honest entry is
"verified on its successor's run and on its own tree locally", not "CI green on 949fbef".

### 2026-10-26, V2-25 — the L3 sweep over the whole range, and the one skip it found

§13's L3 check is `git diff` of the range for skip/xfail markers and tolerance literals, and it was run
over `7d4f656..949fbef` -- 55 commits, 54 of them carrying a V2 subject and one (`941f041`, a CI lane
this series did not write) swallowed by the range because it was pushed between two of them -- rather
than against the phase that happened to be open. Two readings came out of it, and only one is a defect.

**Tolerance literals: none.** The diff's removed lines hold no comparison whose bound moved. What the
lane did instead was narrow one bound that the type checker had started to see (`within_tolerance` at
P4.3) and add bounds where a guard had none, so no gate got looser by editing a number.

**One added skip marker**, at `211bc3f` (absorption 13): `registry = pytest.importorskip(...)` in
`tests/python/test_linearisation_bound.py`. It was registered as **V2-25** and closed in this commit by
moving the binding inside the test that uses it. The reason that is a defect and not a style choice is
what that test asserts: line 346 compares a published artifact's recorded `command` against the
registry's live `invocation`, so the state in which the registry is gone is the state the assertion is
for -- and under `importorskip` that state skips. Blocking the module in `sys.modules` was tried before
and after the change: before, `SKIPPED`; after, `FAILED ... ModuleNotFoundError: import of
quantrisk.experiments.registry halted`. The module's real skip is the one above it, on `quantrisk`
itself, and it is unchanged -- 13 cases pass with the oracles in, and the offline probe still collects
**490** with the same 4 module skips and 0 collection errors.

**The finding this audit found in the audit itself.** L3's predicate asks for "a declared intent and
maintainer approval" per marker; there is no place in this ledger where either was written for this one,
because no phase ever looked for it. Phase 1 registered 23 findings by reading the *architecture*, and
nothing until now read the *range* -- which is the other half of what the laws are about: a law with a
`git diff` predicate needs a commit at which the diff gets run, and §13 does not name one. Carried to V3
as that wording, not as an apology here.

### 2026-10-26, V2-16 — the commit the Phase 3 queue lost, and what its two halves turned out to be

Phase 2's sequence table row 20 is `P3.4b | V2-16 -> xargs -r, the reference-tool skip's declared
sentence, ceilings corpus prints | full suite`. It never ran. The queue went P3.4a (17d14b1) to P3.5
(17df062) and nothing between them carried the row, so V2-16 sat in the register for the 20 commits since
17d14b1 while every phase after it reported a green suite. Nothing detected the omission because nothing was looking
for *queue rows that did not happen*: the guards police the tree, and the tree was exactly as
unscheduled as it had been. That is a finding about the process, recorded once here rather than
repaired into a rule -- the Phase 5 report carries it as the reason the liveness table needs a commit
at which each `git diff`-shaped predicate gets run.

**Half one got a stronger fix than the register asked for.** The remedy said `add -r`, and `-r` alone
leaves the defect in place: with an empty list, `xargs -r` runs nothing and the step exits 0, which is
the green job that formatted nothing -- the register's own defect, unchanged, just quieter. So the CI
step now enumerates the corpus into a variable, refuses when that variable is empty, and only then
pipes it through `xargs -r`. Both branches were run by hand: with the repository's three C++ roots the
enumeration holds **77 files** and the step proceeds; with an enumeration made empty the refusal exits
1 rather than falling through. `ci-lane-formats-without-refusing-an-empty-corpus` plants the `-r` back
out of the step and is proven after this commit lands, because its target is ci.yml and a plant cannot
fire on a file that carries uncommitted edits.

**Half two needed re-measuring before it could be written down.** The register says the reference tool
resolves through a `pytest.skip` fallback so "a missing binary silently removes a whole comparison". It
does, and that skip is the *designed* one: `tests/python/conftest.py:83-92` names the remedy in its own
message, and the C++/Python comparison is one module. What the register did not say is that the lane
already counts skips and reports only their number: `tools/measure_offline_collection.py` printed
`module_skips: 4` and nothing else, so four skips of a *different* four modules read identically to the
four the design intends. The producer now emits `skipped_modules`, the four names it saw, and the guard
compares the set against a declared list before it compares the count -- a fifth name is named in the
failure, and so is a substitution. The oracle-free reading is unchanged at **490 collected, 4 module
skips**, and the new assertion was falsified by adding a module that gates on a blocked distribution:
`absent from the run [], new to it ['tests/python/test_mutation_probe_offline.py']`. `offline-probe-counts-skips-without-naming-them`
plants that file and was rejected by the guard (`1/1 planted defects were rejected by their guard.`).

**Two plants, no new cases.** The inventory moves **179 -> 181**; the pytest pair stays at **559/490**
because both halves were written as clauses inside existing guards rather than as new test functions --
which is also why only one document re-key was needed (`docs/interview_defense.md`'s sweep annotation),
and why the plant-anchor census reddened on its own: `docs-command-comment-counts-superseded-plants`
was anchored on `# 179/179 planted defects rejected`, the superseded number, and re-aimed at the new
one in the same pass. The register row and the `done-when` it carries are left as written: the row is a
dated record of what Phase 1 measured, and this entry is where the adjudication lives.

**The lane, run on this tree.** All 11 lanes returned rc=0: ruff, the 227-file formatter census, mypy over
74 files, the clang-format step in its new shape, ctest 204/204, `validate` 7/7, pytest **559 passed** in
149 s, the manifest verifier intact, the offline probe at **490 collected with the four named skips**, the
plant inventory at **181**, and the ceilings gate with each row at its own ceiling. The runner has printed
179 for this range and cannot have printed 181 before this commit exists, so `plant_liveness` on this
revision is verified here rather than claimed there; `40270133682`'s `Format and static checks` log is
quoted in the P4.3 entry for exactly that distinction.

*Plants read after the commit (2026-10-26, on `504a3b8`).* `ci-lane-formats-without-refusing-an-empty-corpus`
was held back because its target is `.github/workflows/ci.yml` and the harness restores plant targets
from HEAD bytes, so it cannot fire while the file carries the edits it is testing; on the committed head
it fired and the guard objected (`1/1 planted defects were rejected by their guard.`), with the worktree
left clean. `offline-probe-counts-skips-without-naming-them` had already fired on the working tree for
the same reason it does not need this wait: it writes a file the sweep creates rather than edits.

*Runner reading (2026-10-26, `504a3b8`, run `40287506433`).* All four jobs green, and the collector the
`Format and static checks` job runs prints `plant_liveness: {"declared_plants": 181}` -- the first time
the lane itself has read this number rather than this laptop, and the reason the entry above insisted on
the distinction. The same job's log carries the new clang-format step verbatim and exits 0 over the 77
files it enumerated, so the refusal branch was exercised on the runner only in the sense that it did not
fire; the branch that fails is the one proven by hand. `plants_not_rejected_by_their_guard` reports
`SKIP ... precondition absent` there, which is its declared shape: the rejection verdict is the sweep's
own summary line, and the sweep writes gitignored scratch that a runner never has.

### 2026-10-26, V2-26 and the 181-plant sweep — the lane's own sweep, and the document V2-16 left behind

**The sweep, read whole.** `-m quantrisk.verification.runner --all` on `6374357` with a clean tree:
**181/181 planted defects were rejected by their guard**, exit 0, 181 `ok caught` lines and no
`sweep-stopped-early`. That is L7's `check:` executed against every declared plant rather than against
a sample, and it is the reading the `plants_not_rejected_by_their_guard` ceiling declares it cannot
produce on the runner. The worktree was clean again afterwards, so every plant's restore landed.

**V2-16 made a sentence in the prompt false, and that is its own finding.** §7 step 4 introduces its
command block with "These are the CI lanes, runnable offline on a development machine"; after V2-16 the
clang-format line in that block was the pre-fix form, so a reader following §7 got a weaker guarantee
than the lane. §4.4's precedence rule says the fresh reading wins and the sentence is a defect of the
document, and the register's `lane: facts-protocol` class is what V2-01 and V2-18 were -- this is the
same defect from the other direction: not a prescription that cannot be followed, but a description that
stopped describing. Registered **V2-26**, and fixed in the same commit under the maintainer's standing
authorisation for prompt edits (§4.4 requires it for any edit of this document).

**The ratchet was measured before the line was added, not after.** §0 ratchets the prose sections
(§1-§3, §6-§15) against V1's total; a heading-span count reads those sections at **431 lines** against
`PROJECT_SPEC.md`'s **1,732**, so the block's net growth of one line is immaterial to the ceiling -- and
worth stating because Phase 0's own note records the ratio as "a subtraction away from any reader" and a
reader cannot check a claim about growth without the two numbers.

**The leak test, re-run as §4.4 requires.** Five hits for version strings, SHAs, counts and the words
"currently / no longer / still at", and every one is the document stating a rule: §0's "a premise that no
longer holds voids the law", §13's "a law whose precondition no longer holds is VOID", §5's "a by-path
loader that no longer has a caller", §4.4's own quotation of the three words, and §0's scope warning. §4.4
says every hit is deleted, not caveated; deleting these five would delete the rules that ask for them, so
the test as written cannot tell a state claim from a sentence *about* state claims. Recorded as the L11
reading rather than repaired: the instrument needs a "unless it is the rule itself" exemption, and that
is a V3 decision about §4.4, not an edit to make while citing §4.4.

### 2026-10-26, V2-27 — the declaration V2-08 asked for, the two unrelated 18s, and what a count cannot tell

Phase 5's own reading of the ceilings file turned up a gap with no gate around it. V2-08 was ranked first
in Phase 2 because it was blocking: 18 of the 95 frozen entries carry `content_sha256: null`, so the only
comparison available for them is a byte hash, and the mandated single re-run had to move `suite_summary.md`.
Its remedy column says *declare the byte-only set in `tools/refactor_ceilings.json` as measurement-of-machine
with the reason*, and its `done-when` says the digest report "names the 18 byte-only paths as declared
movers". Neither half happened, and nothing could see that it hadn't.

**What actually retired the risk.** P3.5 ran the suite once and re-froze the manifest, so the bytes and their
hashes moved together and the verifier had nothing to complain about. `evidence/manifest.json` today holds
**95 entries, 18 with a null content digest -- `Counter({'.png': 17, '.md': 1})`** -- re-measured at
`e696472`, and `tools/refactor_ceilings.json` had no byte-only key, note or movement at all. The exit code
was read as the declaration.

**Why the done-when looked met.** The P3.5 digest line reads "**95 entries, 59 unchanged, 18 with content
movement, 0 undeclared**", and that 18 is a different population entirely: the artifact self-reference, the
three V2-20 citation shapes, the `--out`-dependent landing strings and the four V2-23 version fields. Two
unrelated 18s sat next to each other in one sentence, and a number that agrees with a number is the weakest
form of evidence this repository has ever mistaken for reading. That is why the new declaration is a census
*by extension* rather than a total, and why the guard compares two dictionaries instead of one integer.

**The instrument.** `byte_only_evidence` in the ceilings file names the criterion (`canonical_text` returns
None for anything that is neither JSON nor CSV), the census, and the reason.
`test_manifest_records_both_a_byte_hash_and_a_content_hash` -- which already asserted per-entry that JSON/CSV
carries a content digest and nothing else does -- now enumerates the null-digest entries, refuses to certify
an empty set, and diffs the census against the declaration in both directions with each side printed.
Deflecting `.png` from 17 to 18 reddened it with the two dictionaries in the message, and the file came back
byte-identically (`327e06eee698` before and after). `byte-only-evidence-declaration-drifts-from-the-manifest`
plants exactly that deflection; it fires after this commit because its target is a file carrying uncommitted
edits while they are being tested. Inventory **181 -> 182**, with `docs/interview_defense.md`'s sweep
annotation and `docs-command-comment-counts-superseded-plants`' anchor re-keyed in the same pass; the plant
census guard reddened first on the superseded anchor, which is the mechanism working rather than a mistake.

**What this changes about the report.** The ceilings file is §4.3's "policy asset the maintainer reviews",
and the review now has a row that can disagree with the evidence. V2-08's verdict in the Phase 5 ledger is
therefore *fixed at Phase 5*, not fixed at P3.5 -- the honest column is the one that says the risk was
retired early and the control landed late.

**The lane, run on this tree.** 11 of 11 rc=0: ruff, the 227-file formatter census, mypy over 74 files,
clang-format over the 77 enumerated sources, ctest 204/204, `validate` 7/7, pytest **559 passed** in 196 s,
the manifest verifier intact, the offline probe at **490 collected with the four named skips**, the plant
inventory at **182**, and every ceilings row at its own ceiling. No published number moved, so the report
was not re-rendered: the pair stayed at 559/490 because the guard was extended rather than added, and the
only document the new plant count touches is the rehearsal sheet's own annotation.

### 2026-10-26, V2-28 — a command the prompt called a CI lane, and no lane ever ran it

Phase 5's reading of the §7 block found the thing V2-26 was about in its strongest form. Step 4 says
"These are the CI lanes, runnable offline on a development machine" and lists
`uv run --frozen python -m tools.verify_evidence_manifest` among them. The workflow has never contained
that invocation: the two jobs that run the repo's own tools execute `tools.inventory_orphan_code
--check-ceilings` and `tools.run_benchmark_suite --require-all`, and the evidence verifier -- the gate over
all 95 committed artifacts, which is what L1, D5 and K4 are *about* -- ran only where a person typed it.
The set difference is one command wide and was computed from the two files in one script; V2-26 had
already established that no guard reads the prompt, so nothing could have noticed.

**Fix, both sides.** A step named `evidence manifest` runs the module path from the lint job, next to the
ceilings step it belongs with -- both read a policy asset and say what it disagreed with.
`test_the_ci_lane_that_runs_the_guards_fetches_what_they_read`, which already compares the workflow against
the ceilings file and against the repository's own paths, gains the third pair: the `-m tools.*`
invocations the step-4 block documents against the ones any step executes, with the documented set refused
when empty and both enumerations printed on failure. It is a clause inside an existing guard, so the pytest
pair stays at **559/490**; the plant `ci-lane-stops-running-a-command-the-prompt-calls-a-lane` moves the
inventory **182 -> 183**, with `docs/interview_defense.md`'s sweep annotation and that plant's own anchor
re-keyed in the same pass -- and the anchor census reddening first is again the mechanism, not a mistake.

**Proven before it was claimed.** The step could not be the first run that fails, so the verifier was
executed the way the runner will: on a `git archive HEAD` export with the repository's own interpreter,
printing `0 on disk but not in the manifest` and `Evidence is intact.` at exit 0. The guard was then shown
able to fail by deflecting the module name in ci.yml -- `documented and never executed:
['tools.verify_evidence_manifest']`, with both sets in the message -- and the file restored byte-identically
(`f5b467a2e492`).

**Where this leaves L13.** The law says a lane verified on no runner is "unverified, not green". V2-28 was
worse than unverified: a *documented* lane that no runner defines. The Phase 5 table below therefore names
the environment for every lane rather than assuming the workflow covers §7, and the new clause is what
keeps the two corpora from drifting apart again -- a documented gate now has to be an executed one.

**The lane, run on this tree.** 11 of 11 rc=0: ruff, the 227-file formatter census, mypy over 74 files,
clang-format over the 77 enumerated sources, ctest 204/204, `validate` 7/7, pytest **559 passed** in 179 s,
the manifest verifier intact, the offline probe at **490 collected with the same four skips named**, the
plant inventory at **183**, and every ceilings row at its ceiling.

### 2026-10-26, V2 Phase 5 — the report, the liveness table, and what V3 inherits

Assembled from this ledger and a fresh reading at `035e797`. Cost of the whole series: **0 $** (L12's diff
of `pyproject.toml` over `7d4f656..HEAD` moves no dependency line). Sixty-three commits in the range to
this report's own revision `3ebbd2c` -- 62 carrying a V2 subject and one (`941f041`) a CI lane this series
did not write; sixty-six by the close of the release record, where the second non-V2 subject is the release
commit itself. Twenty-eight findings in the register, V2-19 deliberately absent, two of the twenty-eight
still open at the end.

#### 1. Evidence Ledger

| ID | verdict | the probe that decides it | closed at |
|---|---|---|---|
| V2-01 | fixed, by procedure | §7 steps 3 and 8 both executed, in the adjudicated order, at every one of the 62 commits | `2094b21`, readings at `13e3814` |
| V2-02 | fixed | collector `bootstrap_sites_outside_package: 0`, `by_path_load_sites: 0` over a corpus of 108 tracked files outside the package | `17d14b1` (tools), the 19 absorptions, `949fbef` (the last sibling loads) |
| V2-03 | fixed | collector `command_executability: {module-path-resolves: 95}`; both command ceilings at 0 | `cc8430e` and `5be00b3` |
| V2-04 | fixed, by declaration | ceilings note `no-run-trap`, naming the three paths the suite command rewrites | `13e3814` |
| V2-05 | fixed | collector `formatter_census`: walked 227 == tracked 227, 112 other kinds, exit 0 | `3f5245b`, corpus printed at `a0021e5` |
| V2-06 | fixed | `static_check_coverage`: `uncovered_paths: []`, declared dirs `[python, tests, tools]`, mypy 74 agreeing two-sided with its per-target enumeration | `3f5245b` |
| V2-07 | fixed | `commands_not_module_path: 0`, and the classifier's dead branch found and killed in the same phase | `26aef06` |
| V2-08 | fixed at Phase 5, late | `byte_only_evidence` in the ceilings file, diffed against the manifest census both ways by a guard | declaration `05c128d`; the risk itself retired at `cc8430e` |
| V2-09 | fixed | `registry_parity: {filesystem_units: 19, registry_sources: 19}`, each side printed, neither reading the other | `4f123f6` |
| V2-10 | fixed | the sweep: 183 plants, 23 harness self-anchors re-keyed and firing | `214ad87`, `21f27be`, `3f78b2e` |
| V2-11 | fixed | a wheel in a venv outside the checkout refuses the missing corpus by naming it | `c1eb53a` |
| V2-12 | fixed | every task writes to the registry-owned artifact path; the manifest verifies 95 of 95 | the 19 absorptions, closed `af75957` |
| V2-13 | fixed | `quantrisk run --list` is a CI step (`study-catalogue`), not a laptop habit | `1313c51` |
| V2-14 | fixed | `git_availability()` reports which kind of absence it found | `c1eb53a` |
| V2-15 | fixed | two-sided layout guard over `docs/architecture.md` plus the verbatim-invocation guard over CI | `24fea01` |
| V2-16 | fixed | both branches of the new CI refusal run by hand; the probe names its four skips | `504a3b8` |
| V2-17 | fixed | the five benchmark producers are registry tasks; `filesystem_units: 19` counts them | `af75957` |
| V2-18 | fixed | every §7 command runs as a module path from the root | `24fea01` |
| V2-20 | fixed, by declaration | three provenance-citation movements declared; the `<path>:<symbol>` strings became `<task>:<symbol>` | adjudicated `75d6e81`, declared in the ceilings file |
| V2-21 | fixed | `test_every_repository_path_the_report_cites_resolves` green | `bde0563` |
| V2-22 | fixed | the guard's denominator built from `Task.artifact`, not from a path prefix | `bde0563` |
| V2-23 | fixed, by declaration | `release-metadata-version-fields` movement, and the replay guard using the shared `VOLATILE_KEYS` | `ce9566b` |
| V2-24 | **deferred** | re-measured at Phase 5 on a HEAD-export wheel: **4 of 19 tasks run**, 15 fail, and `sixth_book_crossing_map` refuses by naming the checkout requirement | open; the remedy is a deliberate contract change, handed to V3 |
| V2-25 | fixed | the L3 filter over the whole range returns no added skip marker | `934651e` |
| V2-26 | fixed | the step-4 block and the clang-format step now differ only in how the refusal is spelled | `e696472` |
| V2-27 | fixed | drift falsified, restore proven (`327e06eee698`) | `05c128d` |
| V2-28 | fixed | documented `-m tools.*` set is a subset of the executed set, both printed | `035e797` |
| V2-29 | **deferred** | `quantrisk validate` appears in no CI job; the ceiling note declares the instrument that does check it dev-only | open, named in the not-done list below |

#### 2. The liveness table

Every row below was executed, not reasoned about; the reading is the figure the instrument printed.

| Law | status | the reading that decided it |
|---|---|---|
| L1 | ACTIVE, satisfied | D5 ran once (`5be00b3`): the digest report reads 95 entries, 59 unchanged, 18 with content movement, 0 undeclared, rc=0; the eight declared movements in the ceilings file are what the 18 are made of |
| L2 | ACTIVE, satisfied only in its weaker half | 61 of 62 subjects name a V2 step; the register id appears in the subject for 8 commits and in the body or the dated entry for the rest. A finding named only by its phase step is traceable through this ledger, not through `git log --grep` |
| L3 | ACTIVE, satisfied | the diff over `7d4f656..HEAD` returns no tolerance literal loosened and, after V2-25, no added skip-family marker |
| L4 | ACTIVE, satisfied | 95 of 95 commands resolve as module paths; the plant that corrupts one is rejected |
| L5 | ACTIVE, satisfied | 19 registry entries against 19 filesystem units, computed from sources that never call each other |
| L6 | ACTIVE, satisfied | bootstrap sites 0, by-path loads 0, corpus of 108 files printed by the census |
| L7 | ACTIVE, satisfied | the sweep's own line: `183/183 planted defects were rejected by their guard.` |
| L8 | ACTIVE, satisfied | the installed probe asserts `module.__file__` under the venv and `sys.prefix` equal to it; its ceiling is a declared SKIP on the runner |
| L9 | ACTIVE, satisfied | uncovered bucket `[]`, buckets read from their own declaration, `mypy_two_sided_agreement: true` |
| L10 | ACTIVE, satisfied | the claim guards green in the suite at 559/490; every count the documents quote has a producer named in the same commit |
| L11 | ACTIVE, satisfied, with a defect found in the instrument | the three premises re-derived each phase; two document-vs-tree divergences (V2-18, V2-26) and one gate-vs-document divergence (V2-28) closed. §4.4's leak test cannot tell a rule from a leak: all five of its hits are the rules stating themselves |
| L12 | ACTIVE, satisfied | `external_spend_usd: 0` against a ceiling of 0; the dependency diff is empty |
| L13 | ACTIVE, satisfied | the per-lane table immediately below, with the environment named for each reading |


#### 2b. Per-lane verification reading (L13)

Named per lane, with the revision and the environment. "runner" is the GitHub Actions job on `035e797`;
"dev" is this macOS/AppleClang checkout with the oracles installed.

| lane | revision | environment | the reading |
|---|---|---|---|
| `ruff check .` | `035e797` | dev and runner | exit 0 in both |
| `ruff format --check .` | `035e797` | dev and runner | 227 files already formatted |
| `mypy python/quantrisk tools` | `035e797` | dev and runner | 74 source files, exit 0; the runner's own `/home/runner/.../.venv/bin/mypy` |
| clang-format | `035e797` | dev and runner | 77 files enumerated, exit 0. The **refusal branch is verified on dev only** -- it was run by hand against an empty enumeration (exit 1) and cannot be exercised on a runner that holds the corpus |
| `ctest --preset ci` | `035e797` | dev (`build/dev`) and runner (`build/ci`) | 100% tests passed out of 204 in both |
| `pytest -q` | `035e797` | dev with oracles; runner without | **559 passed** in 179 s on dev; **489 passed, 5 skipped** in 180 s on the runner. The arithmetic agrees: the probe's 490 collected plus 4 module-level skips is the runner's 494 nodes, and the fifth skip is the latexmk guard the runner cannot satisfy |
| `quantrisk validate` | `035e797` | **dev only** | 7/7 checks passed. It runs on no CI job -- V2-29, named in the not-done list rather than smoothed over |
| `tools.verify_evidence_manifest` | `035e797` | dev, HEAD export, and runner | `Evidence is intact.` in all three; the runner step is new at this commit (V2-28) |
| `tools.measure_offline_collection` | `035e797` | dev only, by declaration | 490 collected, 4 skips named |
| plant inventory | `035e797` | dev and runner | 183 both; the runner prints `plant_liveness` itself |
| `--check-ceilings` | `035e797` | dev and runner | 8 keys at their ceiling, 2 declared SKIP, identical figures in both environments |
| mutation sweep | `035e797` | dev, clean tree | the sweep's own summary line, read below |
| installed-surface proof | `035e797` | dev, second venv, HEAD-export wheel, neutral cwd | identity asserted under the venv; **4 of 19** tasks run -- V2-24 |
| `run_benchmark_suite --require-all` | `035e797` | runner (benchmark job) and dev | 19/19 executed, 0 failed, 0 skipped (the 19/19 line first read at `17d14b1`) |
| D5, the one re-run | `5be00b3`/`cc8430e` | dev, oracles installed | run once for the series: 95 entries, 59 unchanged, 18 moved, 0 undeclared |

#### 3. The ceilings file as the maintainer receives it

`tools/refactor_ceilings.json` at `035e797` carries ten ceiling keys, three notes, eight declared
movements and one exemption census (`byte_only_evidence`, added at V2-27).

- Eight keys read **0 against a ceiling of 0** and are evaluated on the runner:
  `bootstrap_sites_outside_package`, `by_path_load_sites`, `commands_not_module_path`,
  `commands_unrunnable_from_the_root`, `tracked_python_files_in_no_static_check_bucket`,
  `tracked_files_outside_the_formatter_corpus`, `registry_parity_mismatch`, `external_spend_usd`.
- Two keys **SKIP on the runner by declaration**, each with its reason in the file:
  `installed_user_identity_mismatch` needs a second environment, `plants_not_rejected_by_their_guard` needs
  gitignored scratch. Both verdicts live in this ledger and both were read this session; §4.3's rule that a
  key must be able to fail where it runs is satisfied precisely because the file says where it cannot.
- The eight declared movements are the categories L1 permits to change: artifact self-reference, the three
  V2-20 provenance shapes, `figure_status`, the `csv` landing path, the V2-23 release-metadata version
  fields, and the suite aggregate as a record of its own run.
- **Three review notes for the maintainer**, in the order I would contest them. First, `csv` and
  `figure_status` are waived because they echo the `--out` root; an in-place re-run leaves them identical, so
  the waiver is only ever exercised under `--out`, and a reader may prefer the producer to omit them when no
  root was given. Second, `collector-is-dev-only` keeps `tools/` out of the wheel; that is what makes the
  two SKIP keys unrunnable on the runner, so the declaration and its consequence are one decision. Third,
  `formatter-corpus-includes-prose` means a documentation edit moves a verification number; it is why every
  phase in this series paid a census, and it will keep doing so.

#### 4. Deliberately not done

An empty list would be the suspicious one.

- **V2-24, the installed user.** 15 of 19 registered tasks still cannot run from a wheel -- 8 for
  `matplotlib`, 2 for `scipy`, 1 for `cvxpy`, 3 inside the QuantLib validators, and `sixth_book_crossing_map`
  refusing because it validates against a committed sibling artifact. The remedy is not a code fix: the
  registry has to declare each task's requirements and `run --list` has to widen its contract to say which
  extras a task needs. P3.6 froze that output byte-for-byte, so widening it is a deliberate change to a
  surface the prompt told me not to touch on the way. It is handed to V3 with the census attached, not
  attempted in the last hour of V2.
- **V2-29, `quantrisk validate` runs on no CI job.** The seven-check smoke surface the wheel ships is
  exercised by `tools.verify_installed_surface.py`, which the ceilings file declares dev-only, and on a
  laptop. A step would cost one line and a clause to police it; it was found after the Phase 3 queue had
  closed, and V2-16's lesson is that an unexecuted queue row is invisible unless somebody names it. It is
  named here and carried open.
- **§4.4's leak test.** Five hits, all of them the document stating its own rules. The test needs an
  exemption for the sentence that defines it, and editing §4.4 to add one while citing §4.4 is the wrong way
  to get there. V3 decides.
- **L2's stronger half.** Eight of 62 commit subjects carry a finding id. Rewriting 54 subjects to satisfy a
  predicate the prompt means literally would be history rewriting, which §14 forbids; the honest reading is
  that the traceable chain is commit → dated entry → register row, and that is what the table above shows.
- **The 13 files the orphan census calls unreachable.** Left in place at P4.3 with the reason recorded: the
  metric measures static reachability, and seven are collected by pytest's path convention while six are run
  as `python -m tools.*`. Deleting them would have been the metric misleading me.
- **§6's target diagram in `PROJECT_SPEC.md`.** K3 says divergences get recorded, not painted over; V2
  recorded the three departures in a dated note rather than redrawing V1's picture.
- **The §7 block's `--frozen` flags and the refusal's spelling.** Left different on purpose: `uv sync` in CI
  and `uv sync --frozen` on a laptop are the documented distinction in §7 step 2, and the guard compares
  module identities for exactly that reason.

#### 5. The three premises, re-stated with their final readings

§0 justifies V2 by three measured premises and says a premise that no longer holds voids the law built on
it. All three are now false, and false because the series made them so:

1. *Executable Python lives outside the package and reaches it through bootstrap hacks and by-path loads.*
   At the baseline the ceilings file records 10 bootstrap sites and 19 by-path loads; the tests-only
   hygiene note counted 24 `spec_from_file_location` sites inside `tests/python/`, a different corpus. Now:
   **0 and 0**, printed by a census whose
   corpus is the 46 tracked Python files outside `python/quantrisk` -- 63 at the baseline, and the difference is the
   move this premise was about. The law built on it (L6, and D1's move) is
   satisfied; what V3 must not do is cite the premise as a reason to plan another absorption.
2. *The manifest's recorded commands are not uniformly executable, and nothing polices their form.* At the
   baseline: 43 of 95 unfusable, 27 naming no file. Now: **95 of 95 resolve as module paths**, with the
   classifier that missed them fixed at P3.5 and a plant holding the line. L4 and D4 are satisfied.
3. *Static type checking covers the package but not the code outside it.* At the baseline: mypy over 23 of
   86. Now: **74 files, two-sided agreement between the reported count and the per-target enumeration**, and
   the uncovered bucket structurally able to be non-empty. L9 and D7 are satisfied.

The termination condition is therefore met: there is no premise left for V2 to run against. §0's sentence
"*stop, write the contradiction into the Phase 5 report, and re-scope with the maintainer*" is what this
entry is, and the re-scope is the handoff below rather than a Phase 6.

#### 6. What V3 has to contain, derived from this run

Not from §5's target list -- from what actually went wrong here.

1. **A process lane, not only an architecture lane.** Three of this series' five Phase-5 findings are about
   the process: a queue row that never ran (V2-16), a `git diff`-shaped law with no commit at which to run it
   (V2-25), and a documented gate that no gate executes (V2-28). V3 should state, for every law, the commit
   at which its predicate gets run, and should diff its own plan table against its own `git log`.
2. **The installed user, as the first finding.** V2-24 is the only case where the project's public promise --
   `quantrisk run <study>` -- is false for 15 of 19 tasks. Registry-declared requirements, a widened
   `run --list`, and the census re-run as the acceptance test.
3. **Reachability from the runtime, not from `ast`.** P4.3 removed three dynamic loads and found a real
   typing defect behind one of them; V2-27 found that a census reading `ast` calls nine live files dead
   because their loaders are `importlib`. V3's instrument should walk what Python can actually reach.
4. **Compare declarations with measurements.** Both V2-27 and V2-28 were the same shape: a policy file
   asserting something no run checked against the thing it asserts about. Each got a clause that prints both
   sides and refuses an empty corpus. That is the rule V3 should apply on its own initiative.
5. **Numbers are not agreements.** The register's 18 null-digest entries and the digest report's 18 moved
   artifacts are unrelated populations that shared a count, and the shared count is why a missing
   declaration looked satisfied for the 57 commits between `b8daf28` and `05c128d`. V3's digit guards should compare *structures* -- the census
   by extension, the skip set by name, the invocation sets by content.
6. **The priced locks still work.** K1 kept C++ out of 62 commits (`git diff --name-only` over the range for
   `cpp/`, `bindings/`, both CMake files is empty); K3 kept V1's spec honest by recording rather than
   redrawing it. Nothing in V2 needs either bypassed, and V3 should inherit both unchanged.

**L7's line, read whole on the report's own head.** `-m quantrisk.verification.runner --all` at `035e797`
with a clean tree: **`183/183 planted defects were rejected by their guard.`** -- 183 `ok caught` verdicts,
no `no-guard-objected`, no `sweep-stopped-early`, exit 0, and the worktree clean again afterwards. That is
the reading the lane table promised and the only form in which `plants_not_rejected_by_their_guard` can be
stated, because the sweep's scratch is gitignored and the runner declares the SKIP.

**The CI rows this phase read.** `e696472` and `035e797` each green on all four jobs; `05c128d` green;
`949fbef` **cancelled by `cancel-in-progress`**, which is why the P4.3 entry records its verification as
coming from its successor's run and its own local lane rather than from a run of its own. The runner's
`Format and static checks` log at `035e797` carries both new readings: `plant_liveness: 183` and, from the
step V2-28 added, `Evidence is intact.`

**Series close.** Twenty-eight findings registered, twenty-six closed, two handed open (V2-24, V2-29).
Three premises measured false and false because they were fixed. Ten ceilings, eight at zero on both
environments, two declaring where they cannot run. Sixty-six commits, 0 $, no gate weakened, no test
deleted, no `skip` added to reach green, no tag moved -- each of those clauses read from the diff of
`7d4f656..HEAD` in this session rather than asserted here.

### 2026-10-26, release v1.9.0 published — the tag's own bytes, six days after the tag

Phase 59 cut `v1.9.0` and left the release page as debt item 1; it is now published, and this is the
post-publication half the note could not contain at the time. Release id `424060629`,
`https://github.com/Jackxiaozhiren/quantrisk-plus-plus/releases/tag/v1.9.0`, published `2026-10-26T09:35:44Z`,
not draft, not prerelease, annotated tag `d9deb7f76` peeling to `b2dda33f6` -- the commit CI run
`39410055875` verified `success`, while the release commit `2441c5c` has no run of its own, which is named
rather than glossed.

The four assets were exported with `git archive v1.9.0` and each extracted file's `git hash-object` compared
with `git rev-parse v1.9.0:<path>` -- seven comparisons, all equal -- so what went up is the tag's tree and
not this laptop's. Sizes and digests are in the release note; GitHub's own recorded `sha256:` digest for
each asset matches the on-the-way-up hash, and all four were downloaded back and re-hashed equal. The body
is the tag's note, 12,473 bytes, stored with the one trailing newline GitHub adds, saved as
`docs/release_bodies/v1.9.0-body-2026-10-26.md` and cited with its own digest by the guard that polices such
citations. Nothing about the tag moved: no re-tagging, no force-push, no asset replacement.

Two things this publication deliberately does *not* claim. The PDF in the release is the one `v1.9.0`
carries, not the head-of-tree report -- the lane re-rendered it seven times after the tag, and the note says
so in its own words. And the release does not close V2-24: an installed user who downloads these assets and
runs `quantrisk run --list` still finds 4 of 19 studies executable, which is the finding handed to V3 and is
now a fact about a *published* artifact rather than about a checkout.

**The lane on this commit.** 11 of 11 rc=0 on the tree that adds the snapshot and the record -- ruff, the
formatter census (now 228 tracked formattable files, the new snapshot among them), mypy over 74 files,
clang-format, ctest 204/204, `validate` 7/7, the full pytest lane, the manifest verifier intact, the offline
probe, the plant inventory at 183, and every ceiling at its value.

*CI, read after both records landed.* `3ebbd2c` (the Phase 5 report) and `70f6782` (this release record)
each completed `success` on their own runs -- `40300731357` and `40302001706`. The release page's CI claim
above is about `b2dda33`, the commit the tag names; these two rows are about the post-tag bookkeeping, which
no law asks to be inside the release.

### 2026-10-26, V2 close-out — the records re-read before anything else starts

Confirmation requested and performed: every artifact this series produced was re-read against the
repository and the platform, not recalled from the session.

- **Push parity.** `git status --porcelain` empty; `HEAD` and `origin/main` both `32c6355`; all twelve
  commits this session created (`949fbef`, `934651e`, `504a3b8`, `1ce41ce`, `6374357`, `e696472`, `05c128d`,
  `035e797`, `3ebbd2c`, `70f6782`, `812caa0`, `32c6355`) are ancestors of `origin/main`.
- **CI read for the two record commits.** `32c6355` completed `success` on its own run (`40439597254`).
  `812caa0` completed **`cancelled`** (`40439494321`) -- the lane is `cancel-in-progress` and the register-row
  commit landed on the same branch while it queued, which is the same shape as `949fbef` above and is
  recorded the same way: its content was verified by the successor's run and by the local lanes, not by a
  run of its own.
- **Register integrity.** §6 carries 28 rows -- V2-01 through V2-29 with V2-19 declared absent in the table's
  own note -- and the Phase 5 report's Evidence Ledger has a row for each of the 28. The report's
  self-counts were stale by one because V2-29 was registered after the report was written: they now read
  twenty-eight registered, twenty-six closed, two open, and the commit-range figures are pinned to the
  revision each was measured at (`3ebbd2c`: 63 commits, 62 V2-subject; `32c6355`: 66 commits, the second
  non-V2 subject being the release commit itself) instead of pointing at a moving `HEAD`.
- **Nothing cited a superseded count.** The only living document quoting the plant total is
  `docs/interview_defense.md`, and it reads 183; no living document quotes 181, 182, or a formatter count,
  and V2-05's finding is why that is expected rather than surprising.
- **Lanes re-run on the corrected tree.** ruff, the 228-file formatter census, mypy over 74 files,
  `tools.verify_evidence_manifest` (`Evidence is intact.`) and `--check-ceilings` (every key at its value) all
  rc=0. No guard reads this ledger, which is why the count correction above had to be found by reading the
  table against the text rather than by running something.
- **Release and tag.** `v1.9.0` is still the annotated object `d9deb7f76` peeling to `b2dda33f6`, identical
  locally and on the remote -- no re-tagging, no movement. Release `424060629` carries four assets, and each
  row of the note's asset table matches the platform's own recorded `name / size / sha256` exactly,
  re-compared from the API rather than from the upload transcript.
- **No stray instruments.** No `mutation_probe` file is tracked or present, and the sweeps' logs live under
  the gitignored `build/` tree; the verdicts that matter are the summary lines quoted in this file.

**Parity after the close-out, read rather than assumed.** Two more commits followed this file's own
close-out: `ae94a16` (the confirmation above) completed `success` on its own run `40440780829`, and `79caa34`
opened V3 (`V3_PROMPT.md`, `V3_LEDGER.md`). On `79caa34`'s tree the local lanes are green -- 11 of 11 rc=0,
pytest **559 passed** in 100 s, the formatter census at **230** tracked formattable files with nothing outside
the corpus, ceilings 8 at value and 2 declared SKIP, ruff and mypy clean -- and its runner verdict was read
part-way: `Format and static checks` and `macOS native C++ and Python parity` both `success`, the benchmark
and build jobs still running when this line was written. The close-out commit is therefore held locally rather
than pushed, because pushing would cancel the in-flight run through `cancel-in-progress` and V3's opening
document is the first artifact worth having its own runner reading for.


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
