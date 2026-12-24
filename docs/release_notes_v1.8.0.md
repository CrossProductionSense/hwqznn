# v1.8.0 — seven phases, one of them a measurement

Cut on the revision whose CI this note reports below. A release note cannot describe its own
publication: the tag, the run identifiers and the asset hashes are read from the API afterwards, and
`docs/phase_reports/phase-30-v1.8.0.md` records them once the tools have said them. Seven phases sit
between `v1.7.0` and this tag. Exactly one of them adds a measurement; the other six add *producers*,
and the reason they were worth seven phases is finding 55 of `docs/integrity_audit.md`: a sentence can
restate a figure the repository already refuted, ship in six releases, and keep every guard green while
it does — because the guards compared a number with a number, and nothing made the sentence read the
artifact. The headline of this release is therefore not a new result but a new invariant: a countable
claim in this project's prose is either derived from something that can disagree with it, or it says
why it is not.

## What this release adds

- **A sixth crossing-radius book, selected by a rule written before it was measured.**
  `experiments/sixth_book_crossing_map/` (19th suite member) ranks 23 candidate books by the
  order-five-to-four ratio at Phase 20's own measure column, takes the first with a defined radius, and
  gets `candidate T=3y sig=0.45 q=0.05` at `0.002449039099104238` — `0.043` of the published five-book
  minimum, i.e. the rule reaches outside the span the five prior books define. Its radii are
  `0.2 → 0.3 → 0.3`, a quintic factor of exactly `1.000`, and that `unchanged` is *bounded by the grid
  rather than earned*: its quartic radius already sits at `0.3`, the widest move swept, so the quintic
  could not have risen on this ladder whatever the truncation does. Over six books the quintic widens
  2, leaves 4 unchanged, thins none, with 3 of the 6 at the grid edge, on 60 columns carrying a priced
  crossing. All 23 ratios are published in the artifact and a guard re-derives the ranking from the
  ratio function rather than trusting the row the scan accepted. `docs/limitations.md` #88 records what
  this buys: a rule that selects on the ratio alone cannot tell in advance that the book it reaches will
  be a grid-edge case.
- **An inventory that refuses an unowned count.** `test_every_countable_claim_in_the_report_is_owned_or_declared`
  reads every `<number> <countable noun>` statement in `paper/technical_report.tex` and requires it to be
  owned (the pattern occurs verbatim in the named guard's source), inside the span a guard compares as a
  block, cited to an artifact the freeze hashes, or declared with a reason — with every declared anchor
  re-run with itself withheld, so an exemption that exempts nothing is a failure. Phase 29 moved the same
  rule onto `README.md` and `docs/reproducibility.md`
  (`test_every_countable_claim_in_the_readme_and_reproducibility_is_owned_or_declared`), where citations
  resolve through the suite registry — a findings row is cited by the member its key names, and a key the
  registry dropped cites nothing.
- **Producers for three counts no runner could see.** The C++ assertion total is now read from the
  compiled binary's own summary line and the case total from `TEST_CASE(` blocks, with the two required
  to agree and five quotations across four documents compared with both. The oracle-free test count is
  measured locally by `scripts/measure_offline_collection.py`, which blocks the `oracles`-only packages in
  a child interpreter and collects there; the guard refuses the probe unless the gated modules *skip*
  rather than error, so `429 against 498` is knowable before a runner says it. The identity-check count
  is produced by running the installed CLI and parsing `checks`.
- **The derivation is a gate item, not an offer.** `sympy` moved into the `dev` dependency group that
  `uv sync` installs, so `scripts/derive_fifth_order_partials.py` — the 60-digit identity behind the
  published `8.7e-58` worst residual — now runs in every lane that sets up the development environment
  instead of only when a human types `uv run --with sympy`. The test also requires
  `docs/validation_matrix.md` and the technical report to quote that same figure.
- **The report's prose reads its facts out of the tree.** Its description of the frozen evidence was the
  freeze as it stood at `v1.1.0` (69 artifacts, 6,208,835 bytes, 40 statistical experiment files) while
  its own §1 printed 94; the sentence is now compared as a block against `evidence/manifest.json`, and
  the freeze this release carries holds 95 artifacts, 7,211,281 bytes and 66 statistical experiment
  files. Its claim that the
  order-five experiment "was specified and then deliberately not run" is gone, because Phase 21 ran it
  and Phase 28 extended it.

## What this release corrects in itself

Three shipped sentences in the report attached to `v1.7.0` contradicted the repository, and the
correction is recorded as a dated erratum on that release rather than by moving its tag: the stale freeze
triple, the not-run claim, and a third the inventory found on its first pass — the abstract's
`55 recorded limitations` beside the same document's own `83`. The count guard had been reading
`carries/contains/holds N numbered entries` while the abstract used a fourth phrasing, which is finding
55's mechanism recurring one paragraph away. Two further defects of the same family were found and fixed
by the phases in this release: a digit guard that had been silently comparing a *market count* with a
*working precision* because both read 60, and a stale twin in `docs/reproducibility.md` —
`# 481 tests here` three lines under a correct 498 — which survived three phases because every existing
count guard checks the *presence* of the right spelling and none checked the *absence* of a wrong one.

The point figures below are the run behind this tag; the range is the living claim. This release's core
did not move: 204 CTest entries, `548,368` assertions in 203 Catch2 cases — identical to `v1.7.0`, which
is what seven phases of prose and one new experiment should look like on the C++ side. Python moved from
477 to 498 tests with the oracles, 429 without. `10.31×` versus a pure Python loop and `0.495×` versus
vectorised NumPy, `39,040,079` paths/s for the core against `3,787,943` for the interpreted loop,
generated `2026-10-09T04:54:37+00:00`. They are not constants: over the twenty-two committed measurements
of this artifact the history spans `7.77×–10.31×` / `0.42×–0.51×` (32.6% and 20.8%), and three clean idle
runs of the same script on the same machine wrote `8.378×`, `8.877×` and `10.306×`. A fourth run,
contending with a second copy of the suite on 2026-10-08, read `4.01×` and `0.36×` — below every edge this
repository has ever printed — and was restored rather than committed.

## Verification at this release

```text
uv run python scripts/run_benchmark_suite.py --require-all   19/19 members passed, 0 failed, 0 skipped, 238.4 s wall (suite_run.json totals)
uv run pytest tests/python -q                                498 passed
scripts/measure_offline_collection.py                        429 collected with the oracles-only packages blocked
uv run ctest --test-dir build/dev                            100% tests passed out of 204
./build/dev/quantrisk_tests                                  All tests passed (548368 assertions in 203 test cases)
uv run quantrisk validate                                    7/7 checks passed
uv run ruff check . / ruff format --check .                  All checks passed! / 164 files already formatted
uv run mypy python/quantrisk                                 Success: no issues found in 23 source files
find cpp -name '*.cpp' -o -name '*.h' | xargs uv run clang-format --dry-run --Werror   exit 0
uv run latexmk -pdf paper/technical_report.tex               45 pages, 1,005,768 bytes
uv run python scripts/run_mutation_suite.py --list           53 plants declared
uv run python scripts/build_evidence_manifest.py             95 artifacts, 7,211,281 bytes
```

Two of the release's guards are red *before* the tag and silent *on* the runner, and that is a property of
releasing, not a defect — see the last section.

## What is still not here

- No bound. A radius is still a grid label. On the published ladder the widened region contains a
  *looser* worst column than the narrower radius, and the amount of the map's error at published scale is
  untouched — still 16.2% off on `risk_off` after the quartic, with order five not evaluated against that
  figure.
- No oracle for the higher orders. Nothing in this dependency set publishes a third, fourth or fifth
  spot/vol partial, so five of the six fifth-order fields remain anchored by stencils of this project's own
  fourth-order family.
- Six books, not a family. No distribution is estimated from them, and 3 of the 6 sit where the swept grid
  cannot resolve.
- The inventory covers three documents. `docs/interview_defense.md` and `docs/validation_matrix.md` are
  still policed figure by figure rather than by owned-or-declared accounting, which `docs/limitations.md`
  #89 registers instead of leaving implicit.
- No version owner for the citation file. `CITATION.cff` states this release's version, its date and the
  URL of its release-notes page; only the version string is now tied to the package and the build (see the
  last section), and `date-released` remains a claim that cannot be checked before the day it names.
- The rules that were enforced: no PyPI publication, no real market data inside the engine, no
  production-readiness claim, no cost above zero, and no failed or contended measurement deleted to make a
  band look narrow.

## The two sentences this release cannot verify until it exists

`paper/technical_report.tex` enumerates its own releases — `Nine release tags exist, \code{v1.0.0} …
\code{v1.8.0}` — and `test_the_report_lists_the_release_tags_the_repository_carries` compares that
enumeration, and its spelled count, with `git tag --list "v*"`. Until the tag exists the enumeration names
a tag the object store does not carry, so the guard is red in the working tree *by construction* at the
moment the report is updated, and it returns rather than fails on CI, which checks the repository out at
depth 1 with no tags at all. That is the same window `docs/limitations.md` documents for the band-history
guard: a statement about a release cannot be verified by the commit that makes the release. It is
recorded here rather than smoothed, because the alternative — writing the sentence after the tag — would
put the report's prose outside the tagged bytes it describes.

The second is `date-released: 2026-10-09` in `CITATION.cff`. `test_the_version_string_the_project_declares_is_one_number_not_four`
now requires the version to agree across `pyproject.toml`, `CMakeLists.txt`, `CITATION.cff`, `uv.lock` and
the compiled extension's own `version()`, and requires the citation's release-notes URL to name that same
`v1.8.0`; the *date* has no producer, because the only producer of a release date is the release.
## Correction added 2026-10-09 — one line of the verification block was measured in the wrong environment

The "Verification at this release" block above quotes `ruff format --check .` as "164 files already
formatted". That is what the command printed on the development laptop at gate time. It is not what this
commit's own CI says: the `Format and static checks` job on `f181427` printed `165 files already formatted`
at `2026-10-09T05:44:43Z`, and the same command on a `git archive v1.8.0` export prints 165. The working
tree printed 166 an hour later with the tracked file set unchanged at 82 `.py` files, so the figure is
neither a file census nor a stable property of the code -- it is one Ruff version's walk of one environment
at one moment. Every other line in that block is a tool's output for the commit that carries this release;
this line is a tool's output for a different machine, and a reader reproducing the gate on the runner
should expect the runner's number.

Nothing in the release's substance moves. The tests, the C++ totals, the frozen artifact counts, the
falsification sweep (`53/53` on the tagged tree) and the asset digests are unchanged; the tag was not moved
and no asset was replaced, which is the rule for a correction to bytes that have already been published.
Recorded as `docs/integrity_audit.md` finding 62(d), with the phase record at
`docs/phase_reports/phase-30-v1.8.0.md` §4(e).

## Publication record — written 2026-10-09, after the tag

Nothing in this section or the one above it is part of the bytes `v1.8.0` tags; both were added after the
release, per the rule that dated records are appended to rather than rewritten, and per this note's own
first paragraph. The tag is annotated and points at `f1814275453c2cb0bc69d1c86938ded6b5b5b9a5`, which is the
commit CI run `37889960064` verified: `Format and static checks`, `Configure, build, C++ tests, Python
tests` and `Benchmark suite against live oracles` all `success`, workflow conclusion `success`. A fourth
check on that commit, `SonarCloud Code Analysis`, reports `neutral` -- a third-party application that did
not analyse the repository, which is "did not report", not "passed". The release is
`https://github.com/Jackxiaozhiren/quantrisk-plus-plus/releases/tag/v1.8.0`, id `407572247`, published
`2026-10-09T06:00:29Z`, not draft, not prerelease.

- **Assets, and how they were proved.** Each was built from `git archive v1.8.0` into a scratch directory,
  after the archived file's `git hash-object` was compared with `git rev-parse v1.8.0:<path>` so the bytes
  uploaded are the tag's own, and hashed on the way up and again after downloading back:
  `technical_report.pdf` `1005768` / `9ec5189ee02942f9409c5a5ca9a711aabee840425ba5c4585ec5742547287882`,
  `manifest.json` `55766` / `05b4d75b3da94a60f2070300766cd4a940da2023c26b597aae62fe1a8a84b96c`,
  `CITATION.cff` `2493` / `061f61aa7958798f6e80a804d1b026f253c1dd57523743bedc026d5c91229eee`,
  `quantrisk-suite-results.zip` `145448` / `701f243467583e3dad6569a61b543ff9ff2f16f897b4dbef9afe44e09d4c2965`.
  All four were downloaded a second time after the correction above was appended to the release page and
  re-hashed to the same values; the tag and the assets did not move.
- **Body before the correction.** The published text was `git show v1.8.0:docs/release_notes_v1.8.0.md`
  (11,163 bytes, sha256 `9407c4e3102ebb2cbdd752d9f2794f21120e17cec7c24fbfb38237f2e0120737`) plus the single
  trailing newline GitHub stores, and it is committed as
  `docs/release_bodies/v1.8.0-body-2026-10-09.md`
  (11,164 bytes, sha256 `64021e2199254e6fca1df974e4027de855476d6b2ced4f6d35c56ff0e577e531`).
- **The correction block, and the identity that makes it non-destructive.** The section above is saved
  verbatim as `docs/release_bodies/v1.8.0-correction-block-2026-10-09.md`
  (1,423 bytes, sha256 `6bae5e3839db615a727a063ff722ae7834c8db7e59984e8d15a75eabddca0b57`), and the published
  body afterwards is that saved file set reassembled: saved-before + one newline + saved block + one newline
  == 12,589 bytes, sha256 `ee5bf1940d01bafe094b76f21d454c3412996ecf5f622eb8074ab1ad4377f26b` which the
  phase verified by constructing the text from the two files and comparing it with the API read-back rather
  than by trusting the PATCH it had just sent. GitHub's newline normalisation is the reason the identity is
  written with both separators named: the same behaviour Phase 27 recorded for `v1.7.0`'s body.
- **What the record still cannot contain.** The sweep of 53 plants ran on the tagged tree, because one plant
  (`report-counts-release-tags-the-object-store-does-not-carry`) is keyed to a guard that cannot be green
  before its tag exists; CI does not run the sweep at all, and its depth-1 checkout turns both the tag guard
  and the band-history guard into skips. So `53/53` is a laptop verdict with a verified-empty `git status`,
  and the runner's green is the three jobs above -- neither claim covers the other, which is the same
  environment split `docs/limitations.md` #63 and #77 document.


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
