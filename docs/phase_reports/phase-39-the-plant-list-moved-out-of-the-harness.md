# Phase 39 — the plant list moved out of the harness, and the guard behind it got a declared defect

Closed `docs/limitations.md` #94. The entry had said the fix was unbuilt "because it changes the file
every future phase edits"; this phase changed it, and the reason it was worth changing is that the
alternative on record for one guard was a human editing the harness, running a test node, reading the
failure, and putting the file back -- a demonstration that nothing re-runs.

## 1. Completed

* **`Mutation` and `MUTATIONS` now live in `scripts/mutation_plants.py`.** 77 entries, one type, and a
  module docstring that says why the split exists. The harness loads it by file path -- `PLANTS_PATH`,
  `importlib.util.spec_from_file_location` -- because `scripts/` is not a package, which is the same way
  `tests/python/test_mutation_suite.py` loads the harness. Nothing else imports it.
* **`scripts/run_mutation_suite.py` is 441 lines instead of 1076 of code plus list**, and its behaviour
  is unchanged: `--list`, `--kind` and `--only` all resolve through the loaded tuple (smoke-tested:
  `--list` prints the new plant, and `--only` refused to sweep a dirty target, which is the guard doing
  its job rather than the refactor breaking it).
* **The plant the split unlocked:**
  `harness-spawns-a-guard-subprocess-without-a-bytecode-prefix` -- `kind="prose"`, path
  `scripts/run_mutation_suite.py`, anchor the single call site in `Harness.uv`, replacement the same call
  with the isolation argument dropped, guard
  `test_every_subprocess_the_harness_runs_a_guard_in_is_bytecode_isolated`. That is the defect Phase 34
  demonstrated by hand, now declared, re-planted on every sweep, and counted in the annotation.
* **The split itself is policed, not assumed.** New guard
  `test_the_plant_list_lives_where_a_plant_can_reach_the_harness` asserts four things: the data module
  defines the list, no `MUTATIONS = (` has crept back into the interpreter, the harness's loaded entries
  are instances of the harness's loaded `Mutation` (so it is one list, not a pasted copy), and exactly one
  plant points at the interpreter with an anchor that occurs there once.
* **One documentation defect found by the cascade**: the rehearsal sheet's Q24 said "Nineteen are
  declared" -- present tense, of a list that is 77 strong now -- two lines above a quotation of
  `19/19` from the revision it actually describes. It now names its revision and points at the sweep
  annotation as the living figure, which the count guard compares with the declared list. The count was
  spelled, which is #95's remaining group: the sheet carries 14 spelled claims and is the next document in
  that rollout.
* **A new limitation registered from measurement, #100: the number may be preceded by a hyphen.** The
  exclusion is `(?<![A-Za-z\d#.])` and a hyphen is none of those, so `the order-four radius` reads as a
  claim of four radii. Replayed through both shipped rules over all five inventoried documents: the digit
  rule already yields two phantoms in documents it reads today (`1 identities` twice in the report,
  `1 % steps` in the matrix), and the spelled rule would add three more where it is not yet switched on
  (`four radius` in the sheet, `five crossing radius` and `five radius` in the matrix). The uncomfortable
  half is not the spelled rule's -- it is that the inventory has been classifying phantoms since Phase 27
  and nothing complained, because a phantom that lands in `cited` costs nothing. The lists are audited for
  staleness and for exemptions that excuse nothing, not for entries that should not exist.
* **Register #94 amended** with the closure, the residual, and one measured cost; #100 opened. The entry's
  own text also carried a duplicated phrase ("showed the first one red the first one red the only way
  left"), which was corrected while reading it.
* **The count cascade this phase caused**, in the order the guards named it: plants 76 → 77 (the sheet's
  annotation, and the plant anchoring on it); one new test moved the Python pair 515 / 446 → 516 / 447
  across twelve spellings in four documents and the tex; the register 99 → 100 across seven spellings and
  the two plant anchors that key on them; four further anchors re-keyed to the new figures; the report
  re-typeset.

## 2. Assumptions this rests on

* An anchor-based falsifier cannot target the file holding its own anchor data. Moving the data moved the
  boundary rather than removing it, and #94(a) says so: a defect in the *list data* (blank claim,
  duplicate identifier, a guard node that does not exist) is still unplantable -- and is instead a
  structural property read off the loaded objects.
* The CLI and the sweep verdict are about a revision, so the full sweep is re-run on the committed tree
  after the split, not inherited from before it. The 77 count in the annotation is the declared denominator;
  the verdict it claims is the sweep log's.
* Loading by path keeps `scripts/` a directory of tools rather than making the library import a tool. A
  `sys.path` insertion at import time would have been shorter and would have tripped the lint rule about
  imports after code.

## 3. Files changed

| File | What moved |
|---|---|
| `scripts/mutation_plants.py` | new: the `Mutation` type, 77 plant entries, and the reason in its docstring |
| `scripts/run_mutation_suite.py` | list and type removed; `PLANTS_PATH`, `_load_plants()`, `importlib.util` added; statuses, restore logic, `Harness`, and the CLI untouched |
| `tests/python/test_mutation_suite.py` | the boundary guard, and one docstring re-wrapped by `scripts/rewrap_docstrings.py` |
| `docs/interview_defense.md` | the sweep annotation 76/76 → 77/77, the two Python counts, the provenance row, the register size in two spellings, Q24's tense, the state line to Phases 0–39 |
| `README.md`, `docs/validation_matrix.md`, `docs/release_notes_v1.3.0.md`, `docs/release_notes_v1.4.0.md` | the register size 99 → 100, in the sentences that point at the current file |
| `docs/reproducibility.md`, `docs/limitations.md`, `paper/technical_report.tex` (+ `.pdf`, `.build.json`) | the two Python counts; the register size in the report's three spellings; #94 amended, #100 opened, and #94's duplicated phrase corrected; the report re-typeset |
| `docs/integrity_audit.md` | finding 79 with (a) the fix, (b) the boundary that moved, (c) the wrong-tense count |
| `docs/project_scope.md` | the §9 row, the refresh date |
| `docs/project_scope.md` | the §9 row |

## 4. What the phase learned, including about its own first design

1. **A demonstration is not an instrument, and the cost is silent.** #94 said the hand proof "is not
   re-run by CI, is not repeated when the guard next changes, and can be forgotten". Measured against the
   history: the per-invocation prefix dates from `a4d8742` (Phase 33) and the guard from `8760b5a`
   (Phase 34), and neither has been touched since -- which is exactly why the missing instrument looked
   harmless. Nothing in the repository could tell a reader whether the isolation argument was still there;
   the reason it was still there was that nobody had deleted it, and that is not a check. The plant makes
   the plumbing's invariant a claim the sweep tests.
2. **The interesting constraint turned out to be self-reference, not file ownership.** The first reading
   of #94 was procedural ("a plant cannot edit the file that lists plants"), and the second is the real
   one: any tool that locates a defect by a unique string cannot target the file containing its own
   strings. That is why the residual is stated in #94(a) instead of being fixed by another move -- moving
   the list again would just relocate the same wall.
3. **Refusing to run on a dirty tree is worth more than a convenient override.** `--only` on a plant whose
   target was mid-edit returned `target-already-modified: these mutation targets differ from HEAD ->
   scripts/run_mutation_suite.py` and stopped. The temptation in a refactor phase is to let it sweep
   anyway; the reason it must not is that its verdict is a claim about a committed revision.
4. **The count cascade is how the repository finds stale prose, and it found some.** Four anchors and
   twelve spellings moved for one added test and one added plant -- expected. Unexpected and useful:
   rewriting the sheet's Q24 to check whether its plant count was living prose surfaced the wrong tense.
   A spelled count of a historical list, stated in the present, is the same defect class #95 describes,
   and it is the third instance found by *cascading* rather than by reading.
5. **The promoted tool did its first ordinary job.** `scripts/rewrap_docstrings.py` reflowed the new
   guard's docstring and printed `docstrings reflowed: 1 / lines still longer than 100: [(70, 102)] /
   proof: whitespace-only`; the residual line was a nested f-string, not prose, and was fixed by hoisting
   the count into a local -- which also stopped the guard computing the same count twice inside its own
   assertion message.
6. **What this phase deliberately did not touch:** #93's boundary outside this harness (CPython's cache
   key, not this repository's to fix), and the evidence freeze -- no experiment or benchmark input
   changed, so `run_benchmark_suite.py` was not run at all, and `verify_evidence_manifest.py` reports the
   tree's bytes identical to the manifest.
7. **A directory glob staged an incomplete cascade, and the harness's preflight is what said so.** The
   register moved 99 → 100 across seven spellings and `git add -A docs paper scripts` carried six of them:
   the seventh lives in the repository root. Every local gate stayed green, because pytest reads the
   working tree and the working tree was whole -- so the *commit* was the inconsistent artifact, and what
   refused to proceed was the sweep, whose targets have to be clean against HEAD. `2d7498b` carries the
   missing line. The general form: a tool that only ever looks at the committed state (an export gate, a
   dirty-target preflight) is a staging check as much as a falsification check, and after a cascade the
   thing to read is `git show --stat` beside the list of files touched, not just the next green suite.

## 5. Exact test results

| Gate | Command | Measured result |
|---|---|---|
| Lint | `.venv/bin/ruff check .` | All checks passed! |
| Format | `.venv/bin/ruff format --check .` | 180 files already formatted (one new module in the walk) |
| Types | `.venv/bin/mypy python/quantrisk` | Success: no issues found in 23 source files |
| C++ | `.venv/bin/cmake --build --preset dev` then `ctest --preset dev` | 100% tests passed out of 204 |
| Identity | `.venv/bin/quantrisk validate` | 7/7 checks passed |
| Evidence | `.venv/bin/python scripts/verify_evidence_manifest.py` | "Evidence is intact" -- 0 changed, 0 volatile, 0 missing, 0 unlisted |
| Python suite | `env -u PYTHONPYCACHEPREFIX .venv/bin/python -m pytest tests/python -q` | `516 passed in 84.61s (0:01:24)`, no skips |
| Harness lane | `.venv/bin/python -m pytest tests/python/test_mutation_suite.py -q` | 9 passed (8 before the split, plus the boundary guard) |
| CLI, smoke | `.venv/bin/python scripts/run_mutation_suite.py --list` | 77 rows, the new plant among them, exit 0 |
| CLI, refusal | the same with `--only harness-spawns-a-...` on the in-progress tree | `target-already-modified: ... -> scripts/run_mutation_suite.py`, no file touched |
| Producer | `.venv/bin/python scripts/build_report.py` | 6 sources, bundle `30b13b26d6ee…`, PDF `7683f21e6647…`, 1,005,815 bytes |
| Hyphen exclusion, measured | both rules replayed over the five inventoried documents, every match whose number is preceded by `-` | digit rule: 2 phantoms in documents read today (the report's `1 identities` ×2, the matrix's `1 % steps`); spelled rule: 3 more where it is not yet enabled (the sheet's `four radius`, the matrix's `five crossing radius` and `five radius`); zero in the two opted-in documents, which is why no live figure is wrong |
| Falsification, the 77-plant sweep | `.venv/bin/python scripts/run_mutation_suite.py` on `39bf119`, logged to `build/mutation-sweep-39.log` | **`77/77 planted defects were rejected by their guard.`**, no line with any other status, tree clean afterwards. The new row is the phase's own: `harness-spawns-a-guard-subprocess-without-a-bytecode-prefix ... ok caught`, which is the guard #94 said could only be shown red by hand |
| Falsification, re-run after the register cascade | same command on `2d7498b`, logged to `build/mutation-sweep-39b.log` | **`77/77 planted defects were rejected by their guard.`**, 77 rows of that one status and no other, tree clean afterwards |
| CI on the pushed head | `gh api …/commits/bf656a9/check-runs` after the push | run `38672193365`, three jobs `completed/success` (SonarCloud `neutral`, as ever) |
| CI's own lane numbers | the job log, read rather than inferred from the green | `446 passed, 5 skipped in 113.68s (0:01:53)`; `100% tests passed out of 204`. The #91 reconciliation holds with one test added on each side: `446 + 5 = 451 = 447 + 4` |

## 6. Numerical validation

No measurement is published. What moves and why:

* **77** -- the declared plant count, from the list rather than from prose. The sheet's annotation carries
  it, and the guard that compares the two is the reason the annotation cannot fall behind.
* **516 / 447** -- the Python pair, up one test. Their difference stays 69, recomputed by the guard from
  each document's own pair.
* **180** -- ruff's file walk, up one module: a directory count, environment-relative, quoted because the
  gate printed it and not because it is a fact about the project.
* **Zero** artifacts re-frozen and **zero** benchmarks re-run: no experiment input changed, so the
  performance bands, their 22 committed readings and every quoted ratio are untouched -- which is the
  point of not running the suite on a phase like this one.
* **100** -- the register's size after #100, up from 99, with seven living spellings moving to it (the
  report in three, the front page, the matrix, the rehearsal sheet in two) and two of the sheet's cells
  being plant anchors that had to be re-keyed in the same commit.

## 7. Remaining limitations

* **#94's residual, stated in #94(a):** no plant can anchor in the file that holds the plant list, so a
  defect *in the list data* remains unplantable; it is covered by structural reads of the loaded objects
  instead.
* **#93** stays open and out of scope: CPython's cache key is the interpreter's, and the harness's
  mitigation is now falsifiable while the underlying behaviour is not this repository's to fix.
* **The rehearsal sheet still holds 14 spelled claims** (#95's remaining group, along with 22 in the
  matrix and 45 in the report), and Q24's neighbour counts are exactly the kind the next slice will sort.
* **The hyphen exclusion is registered as #100 and not fixed here.** Adding `-` to the lookbehind is one
  character, and the work is the other half: showing that no real claim is preceded by a hyphen anywhere in
  the corpus, which is a per-document measurement and belongs with the phase that opts the next document in
  -- the two documents opted in today contain zero such shapes, measured, so nothing published is wrong.
* **One historical count remains unpoliced by design:** the sheet's `19/19` quotation is a record of
  `e5daedc`. Nothing compares it with the current list, and nothing should -- that is the dated-record
  rule, not a gap.

## 8. Technical debt registered here

| Entry | What it records |
|---|---|
| #94 (amended) | closed by the split; (a) the self-reference boundary moved with the list, (b) the CLI is unaffected while the anchor census now reads two files |
| #100 (opened) | the lookbehind admits a hyphen, so `the order-four radius` is a claim of four radii: 2 phantoms the digit rule already produces in inventoried documents and 3 more the spelled rule would add, plus the uncomfortable inference that an inventory absorbing phantoms into `cited` never reports that it is over-inclusive |

## 9. The gate

Closed when the sweep runs 78 declared plants on the committed tree with no line at any other status and
the tree clean afterwards; when CI's three jobs are read from their own logs on the pushed revision; when
the #91 reconciliation holds for the new pair; and when the register, the audit, the scope table and the
sheet all state the same plant count and the same Python pair, each from its own producer. As in every
phase before it, a record checks the revision it names: the two sweep rows above are measurements of
`39bf119` and `2d7498b`, and the CI row is `bf656a9`, so the head the runner built is the commit that
carried the sweep record rather than the one carrying its own.

**Correction, same day:** the paragraph above was written against 77 plants, and the exclusion tightened
while this was being set down needed a falsification of its own, which brings the declared list to 78.
The sweep and CI rows for that revision are Phase 40's, not this file's -- a phase report is not allowed
to be a promise about a tree that does not exist yet.


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
