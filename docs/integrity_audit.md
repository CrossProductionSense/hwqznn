# Final Integrity Audit

PROJECT_SPEC.md §Phase 10 requires a last pass over five dimensions — Code, Math, Statistics,
Finance, Reproducibility — before the release is called done. This is the record of what was
actually run, what it found, and what is still open. Every "clean" below names the command
that produced it; nothing here is a judgement dressed as a result.

Revision audited: `v1.0.0` → `9aef2d2`. Date: 2026-09-27.

---

## 1. Code

| Check | How it was tested | Result |
|---|---|---|
| No fake implementation | Scan `*.py`, `*.cpp`, `*.hpp` for `TODO`, `FIXME`, `NotImplementedError`, `placeholder` outside tests | 3 hits, all prose in comments explaining a deliberate design choice; no stubbed routine |
| No dead feature | Enumerate the public Python symbols and `git grep` each for a use outside the binding that declares it | 4 unmatched enum members, all produced by `linear_program.cpp` and asserted in C++ — part of a complete enum, legitimately. **But this row originally read "clean" and was wrong.** The check asked only whether anything calls a symbol; `PortfolioOptimizer.sample_covariance` has no callers *and* raises on every documented input, so it satisfied a check designed to catch the first half only. See finding 12. |
| No secret | Scan every tracked file for key-shaped literals, `password=`, `AKIA…`, PEM headers | 8 files match on the word `api_key`; all are `FRED_API_KEY` **documentation or an `os.environ` read**. `fred.py:87` is the only accessor. No value is committed, cached or logged — enforced by the planted-key test in `test_data_layer_offline.py`. |
| No hardcoded benchmark | Search tests for a comparison against a long float literal | Zero matches. Oracle tests call the oracle at run time; `test_pricing_vs_quantlib.py` additionally runs the published benchmark script so the artifact cannot rot out of coverage. |
| No machine path in evidence | `test_no_committed_artifact_leaks_a_machine_specific_path` | **Failed initially.** The suite runner passed absolute script paths, so `sys.argv[0]` — recorded by `pricing_validation.py` as its own generating command — wrote a username into a frozen artifact and the manifest hashed it. Fixed in the runner; guard now green. |
| Gates | `ruff check .`, `ruff format --check .`, `clang-format --dry-run --Werror`, build with `-Wall -Wextra -Wpedantic` | All clean; 92 files formatted; zero compiler warnings |

## 2. Math

| Check | How it was tested | Result |
|---|---|---|
| Formulas consistent | Identities asserted independently of any oracle: put-call parity (worst residual 7.99e-15), `d₁ = d₂ + σ√T`, `u·d = 1`, forward-ATM call ≡ put, Euler attribution summing to the total (residual exactly 0.0 over 28 scenario-book pairs), level/dispersion VaR telescoping (residual 0.0) | Clean |
| Assumptions explicit | Every component has a model card in `docs/model_cards/` (8 of them) stating its assumptions as claims that can fail | Clean |
| Units correct | The benchmark records the conventions it **measured** rather than assumed: `theta` per calendar year in both engines; `vega`/`rho` per unit, not per percentage point, agreeing to ~1e-15 once measured; the `O(1/N)` CRR convention difference from QuantLib's lattice | Clean, and recorded in the artifact rather than in prose |
| Risk-neutral vs physical separated | `terminal_prices_physical` exists as a distinct entry point in `cpp/src/stochastic/gbm.cpp`, is bound separately, and `tests/cpp/test_gbm.cpp` asserts both that its mean follows `(mu − q)` and that `mu = r` with the same seed reproduces the risk-neutral stream exactly | Clean — enforced by code and test, not by convention |
| Sign conventions | Loss is `L = −R` throughout §6 of the mathematical specification; violation flagging tested against that convention | Clean |

## 3. Statistics

| Check | How it was tested | Result |
|---|---|---|
| Uncertainty reported | Convergence slopes carry standard errors (−0.99405 ± 0.00313; −0.614 ± 0.089); coverage and reject rates carry exact binomial intervals; Monte Carlo agreement is judged at 4× the combined standard error rather than against a tuned epsilon | Clean in the matrix and artifacts. **One gap found and fixed:** `docs/findings.md` quoted ratios with no uncertainty marker; it now states which numbers are deterministic functions of a seeded DGP and which are sampled, and why the ranges quoted are the substantive spread rather than noise. |
| No unjustified causal claims | Read every `findings` block in the six experiment artifacts | Clean. The only causal-shaped claim available (estimation cost) is on a DGP whose truth is analytic, and the caveats say the design is what licenses it. |
| No cherry-picking | Compare each headline against the artifact's own worst case, not its mean; check that failed arms are published | Clean and, in two cases, deliberately unflattering: bootstrap coverage 0.693 against 0.900 nominal is published as the finding, and the C++ engine's 0.42×–0.51× loss to NumPy is in the README. |
| Multiple comparisons | Look for a correction across the many nominal levels and arms | **Not present, and defensible** — these are confirmatory checks of pre-specified properties, not a search for significance. Recorded here because a Statistics committee will ask, and the answer was not written down anywhere before this document. |
| Determinism | Diff every numeric leaf of a full suite re-run against the committed artifacts | Zero result differences; 12 artifacts VOLATILE (timestamp, commit, environment, wall-clock columns), 46 OK |

## 4. Finance

| Check | How it was tested | Result |
|---|---|---|
| No claim of guaranteed return | Grep all `*.md` and `*.tex` for `guaranteed return`, `production ready`, `institutional grade`, `will outperform`, `best-in-class`, `state of the art` | Zero matches outside `PROJECT_SPEC.md`, which is the instruction file listing them as forbidden |
| No trading recommendation | Same scan for `we recommend`, `should buy`, plus check that no expected-return model ships | Clean. `expected_returns` is an input; limitation #37 states that any use treating a sample mean as skill inherits the consequence. |
| No misleading backtest | Check every VaR backtest for a stated data-generating process and a disclosure that it is synthetic | Clean. Limitation #28 is explicit: no real return series is used, so nothing licenses a claim about realised markets. Look-ahead is refused rather than degraded — `fred.fetch_vintage` raises when `FRED_API_KEY` is absent instead of substituting a current-revision series, "because the result still looks like a backtest" (`python/quantrisk/data/fred.py:149-151`), pinned by `test_vintage_needs_a_key_and_says_so_without_touching_the_network` |
| Measure used for risk | Confirm VaR/ES run on the physical measure | Clean, per §2 above |
| Model limitations disclosed | 60 numbered entries in `docs/limitations.md`, grouped by phase | Clean; the two `partially validated` matrix rows point into it |

## 5. Reproducibility

The strongest pass, because it was executed rather than inspected.

```
fresh clone at v1.0.0 (git clone --shared, checkout tag)
  uv sync --extra oracles        → ok
  uv pip install -e .            → built, 160 CMake targets, zero warnings
  uv run pytest -q               → 319 passed, exit 0
  uv run ctest --preset dev      → 190/190 passed, exit 0
  run_benchmark_suite --require-all → 11/11 executed, 0 skipped, ~62 s
  verify_evidence_manifest.py    → see below
```

`verify` on the freshly regenerated artifacts initially reported **10 CHANGED**. That was the
audit finding, not a failure of the evidence: byte hashes cannot distinguish tampering from a
legitimate re-run, so a check that cries wolf on every reproduction is a check that gets
ignored. Fixed by adding a content hash over each artifact with run metadata and wall-clock
columns stripped, and a fifth verdict `VOLATILE`. After the fix the same re-run reports
12 VOLATILE / 0 CHANGED, and a direct diff of the canonical forms confirms zero result
differences.

| Check | Result |
|---|---|
| Fresh clone builds and tests clean | Yes — executed above, on macOS/arm64 |
| Fixed experiment commands work | Yes — every command in README, `docs/reproducibility.md` and the matrix was run as written |
| README numbers reproducible | Yes — the suite reads them from artifacts by key path and aborts if a path moves; 319 tests cover the bindings |
| Evidence verifiable by a third party | Yes — `evidence/manifest.json`, 58 artifacts, byte + content digests, built from a clean tree at `146058c` |
| CI lane proven on a runner | **Yes.** `benchmark-suite` passed on `ubuntu-latest` in 4m10s with `--require-all` (11/11 executed, 0 skipped). The `build-and-test` lane failed on its first run — a README assertion that pinned one vendor's libm to the last bit, found and fixed. See finding 11 in §6 of the phase report and limitation #59. |
| Published release | **No.** No remote is configured; the tag is local and `CITATION.cff` has no URL or DOI. Open. |

---

## What the audit changed

Ten defects were found and fixed during this pass. Ordered by how much damage they would have
done if published as-is:

1. `docs/interview_defense.md` called five shipped components "not built" and dated the
   repository to Phase 3 — 14 corrections. A candidate repeating that in an interview would
   undercut the whole project.
2. The technical report's estimation-cost table had three wrong cells, and its performance
   table had drifted out of agreement with the artifact it cited.
3. The suite runner wrote a username into a frozen evidence artifact, and the manifest hashed
   it as if it were proof.
4. `verify_evidence_manifest.py` could not distinguish a re-run from a change, which made the
   reproducibility claim operationally meaningless.
5. `experiments/variance_reduction` published `worst_mse_reduction_vs_plain = 1.0` — true, and
   vacuous, because each plain-MC cell divides by itself.
6. `docs/limitations.md` filed the Phase 5 risk-layer limitations under the Phase 4 header.
7. The README claimed every artifact is byte-identical across runs; three carry wall-clock
   columns.
8. The README quoted a single speedup ratio that four runs had already disagreed about by 5%.
9. `docs/findings.md` made comparative claims with no uncertainty disclosure.
10. The validation matrix's first draft named thirteen API symbols that do not exist.
11. A test asserted the README's Black-Scholes price bit-for-bit and failed on the first Linux runner, 1.7 ULP out — the platform's libm, not our arithmetic.
12. **`PortfolioOptimizer.sample_covariance` raised on both documented input forms** — `TypeError` on nested rows, `ValueError` on flat — and its error message told the caller to pass `assets=`, a parameter the method does not accept. It shipped in v1.0.0. Found only by finally running the `mypy` step that had been advisory since Phase 1, which also invalidated this audit's own row 1.2: the dead-feature check asked "does anything call this?" and never "does this work if something does?". Deleted rather than fixed, since the tested module-level function is its working equivalent and nothing called the wrapper.

**The pattern is worth naming.** None of these were bugs in the numerical core. Ten of the
twelve were documents describing a state of the repository that had already changed, or claims
whose scope was wider than the evidence. The eleventh was a tool that could not tell a re-run
from a change, and the twelfth was a defect that a gate nobody had enabled was the only thing
between the project and a user. The code was in better shape than the prose about it — which is
the opposite of what an integrity audit usually expects to find, and the reason the fixes went
into documents, tests and tooling rather than into `cpp/`.

Finding 12 indicts the audit itself, and is recorded here rather than quietly corrected in
place: a negative check that has never been observed to fail is not evidence, and "no dead
features" was reported on the strength of a query that could only ever answer half the question.

## Still open, stated plainly

- The `benchmark-suite` CI lane is now proven: it passed on `ubuntu-latest` on its first run.
  What that first run instead caught was a cross-platform floating-point assumption in a test,
  which is the outcome the lane exists to produce.
- `mypy` is now a blocking gate, and it is what surfaced finding 12. The generalisable part is
  that a check which cannot fail a build is decoration; it sat configured-and-warning for nine
  phases while holding three real defects.
- The release is published at `github.com/Jackxiaozhiren/quantrisk-plus-plus` with the report,
  manifest and suite results attached. There is still no DOI and no PyPI publication, which is
  a deliberate boundary rather than an omission.
- Test counts and the limitations count are quoted in dated documents; the living documents no
  longer quote a mutable count, and the limitations figure is now guarded by a test.
- ~~The suite's member registry is hand-maintained: a new benchmark that is never registered is
  simply absent, and absence produces no output to check.~~ Closed by
  `test_every_experiment_and_benchmark_script_on_disk_is_a_suite_member`, which compares the set of
  `experiments/*/run.py` and `benchmarks/*/*.py` files against the registry in both directions, and by
  `experiment-added-without-a-registry-entry` in `scripts/run_mutation_suite.py`, which creates an
  unregistered probe experiment and requires that guard to reject it.

---

## Addendum — the phase this audit prompted (2026-09-28)

The audit above found twelve defects and recommended one substantive change: a real-data empirical
study (`docs/portfolio_audit.md` §10, ranked first). Phase 11 built it, and the audit's own
method — run the check the document claims, rather than read the document — kept finding things
after the study itself was finished. Five are worth recording, because three of them were defects
*in this audit's own numbers*.

**13. This document's central measurement was not reproducible from the revision it names.** §4
reports a fresh clone at `v1.0.0` giving "319 passed". Re-measured in a clean worktree at the tag
with the `oracles` extra, `pytest --collect-only -q` collects **330**; at `06836d2` — the commit
this audit's header names, which is five commits *before* the tag — it collects **316**. Neither is
319. The header also calls `06836d2` "`v1.0.0`", which it is not. Nothing about the audit's
conclusions changes, and that is precisely the problem: a reader who tried to reproduce the number
would have concluded the repository was broken rather than that the note was imprecise. Fixed by
naming both measurements and deleting the commit equivalence. The generalisable part: a *passed*
count and a *collected* count are different quantities, and a document that prints one where the
other is meant cannot be checked by a reader who does not know which it is.

**14. `docs/reproducibility.md` said four suite members skip without the `oracles` extra; the
registry had five, and Phase 11 made it six.** Counted from `requires=` clauses rather than
remembered. Guarded now by `test_documents_that_count_the_suite_members_agree_with_the_registry`,
which loads the registry as Python objects and checks the total, the three-way kind breakdown the
README prints, and the skippable count — so this class of drift fails a test instead of shipping a
paragraph.

**15. The evidence chain did not contain the artifact the README's headline count comes from.**
`evidence/manifest.json` hashed 58 files, none of them `benchmarks/suite/results/`, while
"11/11 benchmark-suite members executed" is read out of `suite_run.json`. The aggregate the project
quotes was outside the mechanism that protects quoted numbers. Added as a fifth category, which
then exposed **16**: the roll-up recorded no generating command at all, so it could not be
reproduced from itself. `command_line()` now rebuilds it from the parsed flags — not from `argv`,
which would have written the caller's absolute `--out` path into a committed artifact and had the
manifest hash it as evidence, exactly the Phase 10 `sys.argv[0]` leak in a new place.

**17. A `git checkout` in the middle of this phase destroyed nine uncommitted documentation edits
to `README.md`.** They were recovered from the session transcript, which is not a method. The
command was typed as a convenience undo of one experimental edit made seconds earlier, in a working
tree that had been deliberately left dirty for the whole phase — where `HEAD` is not where the work
is, and "restore the file" silently means "restore the file as it was five commits ago". The
falsification run that needed it should have used the copy it already had in `/tmp`. Recorded
because the audit's subject is the reliability of what this repository asserts, and an agent that
loses a day of documentation and notices only afterwards is part of that subject.

**18. The test suite wrote into the frozen evidence on every run.** The real-data study's offline
tests executed `experiments/real_data_risk_study/run.py` in place, and the script writes beside
itself, so `pytest` regenerated a committed artifact — new timestamp, new provenance block, dirty
tree — and `verify_evidence_manifest.py` then reported it VOLATILE for a change nothing had
deliberately made. A check that cries wolf because the *test runner* moved a file is the same
failure this audit already documented in §4, where byte hashes could not distinguish a re-run from
tampering; this time the re-run was coming from inside the verification suite. Fixed by running a
copy of the script in `tmp_path`, and structurally by a session fixture in
`tests/python/conftest.py` that hashes every file under `benchmarks/`, `experiments/`,
`data/fixtures/` and `evidence/` at session start and fails the session if any of them moved.
Falsified by planting a test that appends a newline to a stress artifact: the session assertion
fires. A full run now leaves `git status` clean, which it did not before.

**19. The runner caught the new phase repeating the defect this audit was written about.** Two
Phase 11 assertions failed on `ubuntu-latest`: one demanded bit-for-bit agreement between a
macOS-frozen artifact and a Linux re-run (glibc moved the last digits by ~1e-14 — precisely
`docs/limitations.md` #59, which the same author had written), and the other asserted a
with-oracles test count inside a CI lane that installs without them. Both were fixed by encoding the
boundary instead of the wish: relative slack of 1e-12 on floats with exact equality on integers,
verdicts and rankings, and a count guard that asks which environment it is running in. Ten
perturbations confirm the comparator rejects a 1e-6 change, a sign flip, a count change and a
verdict flip while tolerating 1e-14. See `docs/limitations.md` #64 and §6 finding 11 of the Phase 11
report. The lesson is the one this audit keeps re-learning: a check written on one machine is a
claim about that machine, and the only way to find out is to run it somewhere else.

**What the new study itself established.** `experiments/real_data_risk_study/` is the twelfth suite
member; its artifact refuses three questions rather than proxying them; and finding 4 in
`docs/findings.md` now carries the project's first empirical result *and* its first result that
contradicts an earlier phase — the covariance ranking whose two ends exchange places between
synthetic and real data. §6 of `docs/phase_reports/phase-11-real-data-risk-study.md` lists seven
defects the phase found on the way, including a hand-rolled exact interval that came out inverted
and a figure panel labelled "as documented" that was not.

**Verified at this addendum, by execution:** 353 pytest with the `oracles` extra (261 passed / 4
skipped in the CI lane without it), 190 CTest unchanged, 12/12 suite members executed with
`--require-all`, `verify_evidence_manifest.py` reporting 72 artifacts with 0 CHANGED, 0 MISSING, 0
unlisted and 0 warnings, `quantrisk validate` 7/7, mypy/ruff/clang-format clean.

## Addendum — Phase 12, the analysis the audit asked for (2026-09-28)

`docs/portfolio_audit.md` §10 ranked three improvements. The first became Phase 11; this phase is
the third, "one worked analysis result", and the audit's own warning about it turned out to be the
interesting part: *"the only one that risks being wrong in a way a specialist notices"*. Four things
were found by trying, all recorded here rather than quietly corrected.

**20. A summary sentence in this repository was false of the data beside it, and nobody had
noticed.** The stress layer's prose said the linearisation error "grows with the shock size" while
its own committed CSV shows 649.5 at a 10 % down move, 528.5 at 20 %, and 12,527 at 30 %. The
Taylor remainder explains the shape -- the book's third spot derivative crosses zero at spot 94.55,
so segments past that cancel internally, and the remainder itself has a zero at a 21.1447 % move,
inside the single sign change the older artifact already contains. That prediction was computed
before the bracket was checked, and the check is in
`tests/python/test_linearisation_bound.py`. An audit that only asks "is the code right" misses this
class entirely; the question that finds it is "does the prose say what the artifact shows".

**21. Two of the new tests passed while measuring the wrong thing.** A pooled log-log fit over up
and down moves returned `3.037 +/- 0.003` and passed a `3 +/- 0.1` band: eleven "standard errors"
from theory, where the sigma were computed from three points and the deviation *was* the
up/down separation. And `fit_slope` indexed errors by `abs(move)` instead of by `move`, which made
the two directions identical to sixteen digits -- a duplicate result is far more convincing than a
wrong one. Both were caught only by printing the per-direction numbers and asking whether they
should differ. The guards are now that the slope must *converge* to 3 as the fit window shrinks,
per direction, over hundreds of points.

**22. A finite-difference tolerance was set by hope.** The stencil checks disagreed by 3.6e-9 at a
step of 1e-5 and agree to 4e-11 at 2e-3; the test asserted 1e-9. The step and the tolerance are now
justified next to each other, and the same lesson is limitation #66. Related, and worse: an earlier
draft of the analysis put the arithmetic floor at a relative move of 1e-3, taken from a
single-option test in *absolute* price increments -- wrong unit, wrong scale, stated with four
significant figures that made it look measured. The floor for that book is near 3e-5 and has to be
re-measured per book.

**23. Interface freeze held, and that was worth testing rather than assuming.** The new
sensitivities arrived as a separate struct and function rather than as fields on `Greeks`, because
`Greeks` is a frozen surface and a released version has shipped with it. The added API is therefore
the only kind of change available here, which is worth knowing before someone tries to extend the
Greeks struct and finds the bindings, the shims, the stubs and three documents in the way.

**28. The runner caught two guards that were only true on one libm.** The convergence guard meant to
prove the error is quadratic asserted, on top of the numerical band, that each narrower fit window
beats the one before it. It passed here and failed on `benchmark-suite` at
`3.000121 -> 2.996952` on the pure-spot ray (run `36413144612`; that job's retained log ends at
`running two_factor_error_bound ...`, so the pair is the session's record rather than a retrievable
artifact). The fix I first wrote — compare only the endpoints —
also passed here and also failed there, at `3.004587 -> 2.991277` (run `36415073007`). Every value in
both series is
within 0.009 of the theory number 3, so no band was ever at issue; what was at issue is that the
pure-spot ray's tightest sample is 1281x the double spacing of the 1.09e5 book value it is
subtracted from, against 1.3e6-1.9e6 for the joint rays, which makes an ordering across its windows
a comparison of noise. The guard now asserts convergence only where conditioning makes it
meaningful, publishes every window, and leaves every numerical band exactly where it was — which
matters, because "relax until green" and "stop asserting what the data cannot support" look identical
from here and are not the same thing (limitation #72).

**Verified at this addendum, by execution.** 366 pytest with the `oracles` extra (297 collected
without it), 194 CTest (547,331 assertions in 193 Catch2 cases), 13/13 suite members with
`--require-all`, `verify_evidence_manifest.py` at 72 artifacts with 0 CHANGED / 0 VOLATILE / 0
MISSING / 0 unlisted / 0 warnings, `quantrisk validate` 7/7, mypy/ruff/clang-format clean, and the
40-page report rebuilt and text-verified.

## Addendum — Phase 13, the refusal converted into a result (2026-09-28)

The paragraph above records Phase 12's state and is left as written: it was true of that revision,
and correcting a historical print to match a moving file is how a release note becomes fiction.

**24. The validation matrix had two rows numbered 13, and the guard designed to catch exactly that
could not see it.** Phase 12 added its row without noticing Phase 11's had already taken the number.
`test_documents_that_count_the_validation_matrix_rows_agree_with_the_table` counts *rows*, and two
rows numbered 13 still make eighteen rows, so the count stayed true while the numbering broke -- and
the numbering is what prose cites, so a reader following "row 14" landed on the wrong entry. Fixed by
renumbering, and the class is closed by a new guard that asserts labels are unique, that the numeric
prefixes are contiguous, and that every in-file `row N` citation resolves to a row that exists.
Adjacent to it, a section heading claimed "Four rows that need the prose to be honest" over three
paragraphs, now derived from the body instead of typed.

**25. Two of my own harnesses reported success while doing nothing.** A mutation sweep intended to
prove the new tests can fail printed `NEEDLE NOT FOUND` for two of nine cases because clang-format
had reflowed the expression between the time I read it and the time I patched it -- a mutation that
never applied is a passing test that proves nothing, and the count in the analysis note now says
seven-then-two rather than a single confident number. Separately, a background sweep died part-way
with a mutated source file left in the tree, because I ran other commands against the same virtualenv
while it was reinstalling the extension. Both are recorded as process facts rather than quietly
redone: verify a control actually fired, and do not touch an environment a harness owns.

**26. A `uv pip install -e .` that succeeds can install a stale build.** An editable reinstall after
editing `bindings/python_bindings.cpp` completed in 13 ms and the new functions were simply absent
from the imported module, because uv had cached the wheel built before the edit. The symptom is a
missing attribute, which reads as "my binding is wrong" rather than "I am importing an older binary".
Documented with its fix (`--no-cache`) in `docs/reproducibility.md`, alongside two neighbouring traps
found the same day: configuring outside the venv builds the extension against a different
interpreter, and raising the library version invalidates committed artifacts because each records
`environment.quantrisk_version`.

**27. A correct asymptotic claim, quoted at the size a report uses, pointed the wrong way.** The
headline of this phase was going to be "the map's joint-shock error is quadratic, and here is the
correction". It is quadratic -- the fitted slope converges to 2.0 on four rays while a pure-spot ray
holds at 3.0. And at the published `risk_off` the closed-form quadratic is +787.96 against an actual
error of −5320.79, because a cubic term `½V_{SSσ}h²k` is 10.7× the net quadratic. Had I published the order claim
without the size decomposition, the repository would have shipped a correction with the wrong sign,
in a document whose entire purpose is saying how large the error is. The order statement survives only
bundled with the sentence that names its limits, and the practical recommendation moved from adding
vanna and volga to re-striking gamma.

**29. My own reproduction test repeated the mistake the phase had just documented twice, and then
repeated the fix's mistake three more times.** By the time the third CI run went red the pattern was
unmistakable: the experiment's guards, then their replacement, then a test whose whole job was
checking reproducibility, each in turn asserted something that only holds on the libm that produced
the committed bytes. The first of the four was an 8e-7 relative difference in a *fitted slope*
compared for bit-equality (run `36416691279`, `1.9998100833` against `1.9998084571`). The first fix
gave floats 1e-5 of slack and went red again on the very next run (`36417662618`), on a 3.2e-3 gap in
the pure-spot slope — which is not the same problem one size bigger but a different one: that quantity
cannot be reproduced to better than its conditioning on any platform. The slack then derived from the
artifact's own `fit_conditioning` (`1/sqrt(r)`, 0.028 for the pure-spot ray) was calibrated in both
directions and still went red twice more: on run `36518357703` at
`.fit_conditioning.pure spot (k=0).error_at_tightest_sample`, 6.6e-3 relative on a field the rule does
not cover because no regression produced it, and on run `36519230799` at
`.slopes.pure spot (k=0)[0].standard_error`, where the committed `0.000605699` and the Linux
`0.000842849` differ by 39% of the committed value. That last one is what proved the class: a standard
error is the residual scatter of an ill-conditioned fit, so it *measures* the looseness instead of
being exempt from it, and its name contains nothing resembling "slope" — no list of field names can be
closed. The comparator now asks
the artifact which families are conditioning-limited (`reproduction_policy.conditioning_limited`,
owned by the experiment) and, inside them, compares **shape rather than value**: key sets, list
lengths, types, with integers, booleans, strings and verdicts still exact even there. Value equality
survives at 1e-5 relative everywhere else. What the numbers say, in order: 8e-7, 3.2e-3, 6.6e-3, 39%.
What changes is not the tolerance but which question is being asked, and the honest version of this
finding is that four successive per-field patches were needed to see that a field-by-field patch was
the wrong shape. Limitation #73 is written in the past tense on purpose, and #75 carries the detail.
The lesson is not that cross-platform floats need slack, which the repository already said in #64,
#71 and #72, but that a new file does not inherit the old file's understanding; the check that catches
it is a green run on the machine that is not this one, which `36521846544` finally supplied.

**30. A figure guard proved the digits were transcribed and was blind to the sentence reading them
wrongly.** The headline of this phase was that the mixed cubic term `½V_{SSσ}h²k` dominates the
quadratic "by 7.4×". The artifact's `headline.largest_cubic_over_quadratic` did say 7.408, the note
did print 7.4, and the guard that ties prose to the artifact was green throughout. Both numbers are
correct and the prose was not: 7.408 is the ratio against the quadratic's two contributions **summed
in absolute value** (|-173.10| + |961.06| = 1134.15), while every sentence quoting it printed the
**net** quadratic, +787.96 -- the quantity a correction would actually subtract -- and called it "the
entire quadratic". Against that net the dominance is **10.66×**, so the sentence understated this
phase's own central engineering claim by a third. It reached eleven surfaces: the README,
`docs/findings.md`, the analysis note, the validation matrix, a model card, the interview notes, this
phase's report and gate, the release notes, the two findings above, the technical report, and the body
of the `v1.3.0` release published before the discrepancy was noticed.

Fixed by taking the ambiguity out of the data rather than out of the prose: the key is gone, and the
artifact now publishes `largest_cubic_over_net_quadratic` (10.663),
`largest_cubic_over_quadratic_magnitudes` (7.408) and both denominators as their own fields, so a
ratio's meaning travels with its name. The test recomputes both from the core, asserts that the net
really is the smaller denominator here -- it is, because the two quadratic contributions cancel -- and
requires every document that carries a figure to name the denominator beside it. Written as a
limitation (#76) because the failure mode is general: a provenance check on digits certifies
transcription, never interpretation, and a ratio field whose name does not state its denominator is a
sentence waiting to be misread by the next author, who will be me.

**31. I published a gate claim I had not re-run, and then mis-described the instrument that caught
it.** Commit `897a127` ends "ruff/format/mypy/clang-format clean". Ruff was not clean at that tree:
`E501 Line too long (102 > 100)` at `tests/python/test_two_factor_bound.py:459`, in a comment added
*after* the last lint sweep. The final pass covered pytest, CTest, validate, mypy and clang-format and
simply did not include ruff, so the sentence described the tree as it had been twenty minutes earlier
rather than as it was. Run `36524443614` reported `Format and static checks: failure` with the other two
jobs green -- this phase's seventh red, and the second one caused by a claim rather than a computation.

The correction to the correction is the part worth keeping. That commit's own message asserted that
"`gh run watch --exit-status` exited 0 on that failed run". It did not: the watcher returned **1**, and
the zero belonged to my background-task *wrapper*, whose status comes from the last command in a chain I
had written as `watch; echo exit=$?; gh run view`. Reading the watcher's captured output showed both
facts -- `exit=1` for the failed run, and why an earlier watch had ended while its run was still
`in_progress`: `failed to get run: ... EOF`, the poller losing the API on a run that went on to pass. So
the instrument was unreliable in the *opposite* direction from the one I reported, and I found that only
by going back to the primary output instead of trusting my summary of it. Every CI statement in this
addendum is now quoted from `gh run view --json conclusion,jobs` or from the runner's own log lines.
An unqualified "clean" across four tools is the shape that invites the original error too: the gate rows
in the phase report and the release notes now name the tool that produced each verdict.

**32. The Phase 12 analysis note had no test reading it, and writing one found three defects in it.**
The guard for the Phase 13 note was built in-phase; the Phase 12 note, a whole phase older and the
project's first worked analysis, was never given the same treatment. Given one now, it failed on
contact. The cubic-crossing spot was quoted as `94.5456` with a `5.4544 %` move where the artifact
publishes `94.5487` and `5.4513 %` -- and the note's own arithmetic (`100 - 5.4544`) was internally
consistent, which is why no reader caught it. The paragraph's headline fitted slope, `2.996188` with
standard error `0.044006`, belonged to a pooled six-point fit **that the experiment does not compute**
and that no longer exists anywhere in the tree: a figure with no owner cannot go stale in a test, only
in prose. Third, and the most interesting, the sentence drawn from it -- a deviation of `-0.087
standard errors` from theory 3, offered as evidence of agreement -- misread the statistic. A
regression's standard error measures the scatter of its residuals, not the accuracy of its estimate;
over a window whose residuals carry the fourth-order mixture at one end and §6's cancellation noise at
the other, the error is systematic, and the artifact's own widest window sits 52 and 59 standard
errors from 3 down and up while converging toward it monotonically. The note now quotes the five
published windows as the sequence the artifact actually claims, and says so out loud. The same sweep
also turned up `21.1446` (a truncation of the predicted zero) in five documents beside `21.1447` (the
rounding) in two; all seven print the rounded value now.

Closed by rule, not by repair: `test_every_figure_the_note_quotes_is_owned_by_the_artifact` re-formats
every figure from the artifact and demands it in the prose -- four perturbations, including re-inserting
the historic `94.5456`, are each caught -- and `test_every_analysis_note_is_guarded_against_the_numbers_it_quotes`
fails the suite if any file in `docs/analysis/` has no test that reads it, so a third note cannot be
born unowned the way the first two were. Limitation #77 carries the general form: a number stated in
prose and absent from any artifact is a number that cannot be checked, only re-read.

**Verified at this addendum, by execution.** 388 pytest with the `oracles` extra and 319 collected
without it, 198 CTest (547,845 assertions in 197 Catch2 cases), 14/14 suite members under
`--require-all`, `verify_evidence_manifest.py` at 76 artifacts with 0 CHANGED / 0 VOLATILE / 0
MISSING / 0 unlisted, `quantrisk validate` 7/7, mypy/ruff/clang-format clean, and the 42-page report
rebuilt and text-verified. Nine deliberate formula mutations were compiled and all nine were caught,
and the reproduction comparator was falsified in both directions by eleven mutations that each gave
the demanded outcome, and both were re-checked against tampered inputs: five mutations of the published
ratios and denominators, five caught; four conflations of the two quadratic denominators in prose, four
caught, one positive control passing, and the document restored byte-for-byte. Twelve CI runs landed on
`main` for this phase -- seven red, four green, one cancelled -- and each red is named by run id above:
PyPI 503 on one lane, the convergence guard twice, the reproduction test four times in the same way
(#29), and a fifth guard failure of mine caused by a lint claim I had not re-run (#31). Runs
`36521846544` (`f4c1e9ef9e23`, the tagged commit), `36523154776` (`270eb23`), `36525353886`
(`3938b83`) and `36526049661` (`b9aaa3a`, the head of `main`) are green on all three jobs, the runner's own lines being
`100% tests passed out of 198`, `319 passed, 4 skipped`, `suite: 14/14 executed and passed`.

## Addendum — Phase 14, the checks the debt list said to write (2026-09-29)

**33. The architecture document described a package that has never existed, and nothing read it.**
`docs/architecture.md` listed `python/quantrisk/analytics/` twice — in the table of layers, as
something the Python tier "owns", and in the layout block — and no such package was ever created: the
facades are one module per domain, because `quantrisk.pricing` had to stay the same path in Python and
in the C++ namespace. The file also stated the technical report had thirteen chapters in two release
notes, where `technical_report.tex` has twelve numbered `\section` commands and one unnumbered artifact
index. Neither claim is about a number an experiment produced, so no artifact-vs-prose guard covered
them, and the phase's own answer was to admit it rather than to fix the two sentences and move on:
`test_every_path_the_architecture_document_declares_exists` parses the layout block, expands and
rejoins brace groups, and fails on any declared path absent from the tree;
`test_documents_that_count_the_paper_chapters_agree_with_the_source` counts `\section` in the source and
checks five documents that restate it. Both were falsified — injecting the phantom path into the block
is caught by the parser probe, and the layout guard fails on a synthetic missing path. The general form
is the same as #76 and #77 one level up: a prose file that describes the repository is making claims,
and a claim nothing reads is a claim that quietly stops being true. The §6 departures that were
*deliberate* (`data/fixtures/` rather than `data/sample/`, flat facade modules rather than
`analytics/`, and the runtime-only `data/cache/`) are now written down beside the block that shows them
instead of living in whoever notices the difference first.

**34. The speed artifact regenerates, and four documents quote it in the present tense.**
`benchmarks/performance/results/monte_carlo_speed.json` is re-frozen by every suite run, and its
headline fields — `speedup_vs_pure_python`, `speedup_vs_numpy`, `results_seconds` — are volatile *by
declaration*, listed in `quantrisk/experiments/evidence.VOLATILE_KEYS` because they measure the
machine rather than the model. The consequence was not thought through: the manifest therefore
certifies *nothing* about those ratios, while `README.md`, `docs/validation_matrix.md`,
`docs/interview_defense.md` and §9 of the paper all quote them as the artifact's own current values.
The first re-run of this release caught the drift. The committed artifact behind v1.3.0 measured
`7.909×`, and `docs/validation_matrix.md` described that same file as `8.0–8.4×` — the file it
described was already outside the range printed about it. `README.md` carried "45.5M vs 5.5M paths/s
in the current artifact" for a file reading 45.6M and 5.8M, and `docs/interview_defense.md` quoted
means from a run two freezes gone. Second, the ranges themselves were too narrow because they had
been written from a handful of runs rather than from the artifact's history: the thirteen committed
measurements span `7.77×`–`8.70×` for C++/Python and `0.42×`–`0.51×` for C++/NumPy, against the `5%`
and `14%` spreads the documents claimed — and one re-run taken while another process held a core read
`7.35×`, outside every range this repository has ever printed. That run is deliberately *not* quoted
as a headline anywhere: its artifact was overwritten by the quiet re-run that follows it, and a number
whose artifact no longer exists is exactly the prose-only owner #77 describes. `var_backtesting` took
103.4 s in the same window against 25.2 s in the quiet one, which is how the contention was
identified rather than assumed. Third, `make check`-style gates were green throughout, because no test
read that artifact at all. Closing it: `docs/reproducibility.md` now owns the range and prints the
`git log` command that recomputes it, the other documents point at it or restate it under
`test_the_speedup_ranges_the_documents_quote_are_the_committed_history`, and the point figures in the
README, the interview document and the paper's own table are checked against the file by
`test_documents_quote_the_performance_figures_the_artifact_actually_holds`.
`test_the_performance_guards_are_not_vacuous` shifts the artifact by 1.5× and narrows one band by
hand, and requires both guards to reject the documents they had just accepted. The ordering claim
survives all thirteen measurements — C++ beats an interpreted loop by roughly an order of magnitude
and loses to vectorised NumPy for terminal-only payoffs — so no conclusion moved; what moved was the
honesty of the numbers attached to it.

**35. The guard written to close #34 was verified only in the environment it was written in.**
Its range check derived the documented band from `git log -- benchmarks/performance/results/monte_carlo_speed.json`
and required the documents to state exactly that min/max. Locally that reads thirteen measurements and
passes. The runner does not have thirteen: `.github/workflows/ci.yml` uses `actions/checkout` at its
default depth of 1, so the derivation saw the single revision at the tag and demanded that `README.md`
quote a `0.45–0.45` spread — run `36550420085`, `Configure, build, C++ tests, Python tests` →
`failure`, `1 failed, 334 passed, 4 skipped`. The failure was real and it was mine: a check that reads
history is a check about the *clone*, not about the repository, and I had asserted it was the same
thing. Note also that this file first asserted `gh run watch --exit-status` returned exit code 0 for that
run, and that assertion was **wrong in its own right**: the watcher exits **1** on that run, measured
directly on the completed `36550420085`, and the 0 belonged to the background wrapper whose last command
was an `echo`. The API's `commits/<sha>/check-runs` is what reported the failure, which is why the tag
was not created. See finding 36 for the correction of that sentence.

Two changes make the guard honest about which half is live where.
`test_the_documented_speedup_ranges_contain_the_current_measurement` pins the band and checks two
things that hold in any clone: the current artifact lies inside it, and each document states it.
`test_the_documented_speedup_ranges_match_the_committed_history` keeps the provenance check but
declares its precondition — it skips, naming `actions/checkout` depth 1, when fewer than two revisions
are visible, so a thin clone reports a skip rather than a wrong verdict or a silent pass.
`test_the_performance_guards_are_not_vacuous` gained the case that would have caught this before the
runner did: a band derived from one measurement is zero-width, and the pinned band must never be one.
The rule this leaves behind: any guard that shells out to git has to be run against a depth-1 clone
before it is claimed green, because the clone CI builds is not the clone the guard was written in. The fix was proven where the defect
lived: `36663508268` on `f4e8afc13bd7` is `completed / success` on all three jobs, the offline lane
printing `335 passed, 5 skipped in 50.26s`, and the fifth skip is that guard saying so in its own
words — `this clone carries 1 revision of the artifact (CI uses actions/checkout at depth 1), so no
spread can be derived; see the command in docs/reproducibility.md`. The pinned band is still checked
against the history min/max wherever a clone carries one, so the provenance did not disappear, it
acquired a precondition.

**36. The release notes repeated a claim this same file had already corrected.** Finding 35's first
draft said `gh run watch --exit-status` returned exit code 0 for the failed run. One hundred and
twelve lines earlier in the same document (`docs/integrity_audit.md:389`), the Phase 13 addendum
records that exactly this sentence was already tested and refuted: the watcher returned **1**, and the zero belonged to a background wrapper whose
last command was an `echo`. I wrote the disproved claim again because I reasoned about the tool from
the notification I had seen ("completed (exit code 0)") instead of reading the instrument again — and
nothing in the gate set can catch a sentence about a tool's behavior, since no test executes `gh`.

Measured now, on the completed failed run `36550420085`: `gh run watch … --exit-status` exits **1**.
The finding-35 text is corrected in place, and this entry exists so the correction is attributable
rather than silent. The rule it leaves is narrower than "verify before asserting": when a document in
this repository has already recorded that one of my own claims was wrong, that document is the first
place to read before making a claim of the same kind again.

## Addendum — Phase 15, the recommendation measured and the guards that argued about it (2026-09-30)

**37. A band guard could reject the measurement it was derived from.** `SPEEDUP_BANDS` is pinned in
`tests/python/test_artifact_metadata.py` because CI checks the repository out at depth 1 and a band
recomputed there comes from one revision (finding 35). Its companion guard required the *raw* current
ratio to lie inside the pinned band, while the history guard derives the band from the **rounded** min
and max of the committed ratios. The two conventions met the first time a re-frozen run landed at
`speedup_vs_numpy = 0.5104`: the documents' own upper edge, `0.51`, is what that value rounds to, and
the guard reported a measurement outside the band it was built from. Nothing about the artifact was
wrong; the guard pair disagreed about what a band edge *is*. Fixed by testing containment on the same
rounding the history guard uses, with the reasoning in the test rather than in a comment above it, and
`test_the_performance_guards_are_not_vacuous` still shifts the artifact by 1.5× to prove the band bites.
The general form: two guards that meet at a boundary have to agree about the units of that boundary, not
merely about its value.

**38. A shipped producer's helper ignored its own argument, and nothing could see it.**
`experiments/two_factor_error_bound/run.py:totals(spot, sigma)` scaled its `delta`, `gamma` and `vega`
entries by the module-level `SPOT` instead of the `spot` parameter. It never fired: only `BASE` is read
as an exposure, and the one call site that passes a moved market (`third_directional`) consumes only
the raw-partial entries, which have no spot factor. It was found by accident — the Phase 15 experiment
began as a copy of that helper and had the identical defect, and the first run of the new variant table
produced a gamma re-strike priced at the wrong spot. Both are fixed now, and Phase 13's experiment was
re-run to prove the published numbers are untouched: every field of `two_factor_bound.json` is
byte-identical except `generated_at_utc` and the dirty-tree list its own provenance records, and
`two_factor_bound.csv` is unchanged. A helper whose parameters are decoration is a trap for the next
caller, and the only real defence is that the next caller notices — which here was a copy.

**39. The recommendation this phase existed to test turned out to be half right, and the half that is
wrong is the interesting part.** `v1.3.0` closed with "re-strike gamma, do not add vanna and volga".
Measured on the published `risk_off`, it holds: the error falls to a factor of 0.364. Measured over the
120 swept cells with a volatility move, 45 are no better and 20 at least twice as wrong. The temptation
was to publish the scenario result and file the rest as noise; instead the worsening is characterised
arithmetically — every doubled cell is one whose shipped-map error was smaller than the term the recipe
removes — and then *predicted*: the zeros of a third-order truncation assembled from core closed forms
agree with the zeros of the priced error to 0.0002-0.0024 within `|delta| <= 0.05`, and drift to 0.093
outside it, with one column where the truncation predicts a zero the map does not have. That is a result
about the reach of the analysis rather than about the map, and it is published as such:
`docs/findings.md` §7 leads with the 45 cells, `docs/limitations.md` #78 keeps the scope, and
`stress.run_scenario` ships unchanged.

## Addendum — Phase 16, a closed form that was wrong at the tenor it was tested (2026-10-01)

**40. A published derivation was wrong by a factor that equals one at the point it was checked.**
`docs/phase_reports/phase-15-restrike-gamma.md` §8 recorded the four mixed fourth partials as groundwork
for Phase 16, and three of the five forms carried the wrong power of `T`: `V_SSSsigma` over `S^2 v^2
sigma T` instead of times `sqrt(T) / v^3`, and the same class of error on the two higher ones. The cause
was one operator: `d/dsigma|S` was written dividing by `sqrt(T)` where the chain rule multiplies by it,
because `dv/dsigma = sqrt(T)` with `v = sigma sqrt(T)`. What hid it was the verification, not the
algebra. The probe that should have caught it ran at `T = 1`, the single maturity the re-struck-gamma
experiment uses, and at `T = 1` the missing factor is exactly `1` — the residuals vanished and the check
read as a pass. Re-run across tenors, the residuals were proportional to `(T - 1)` and `(T^2 + 1)`. The
finite-difference form of the probe was then discarded for a second reason: at fourth order the `1/h^4`
amplification of double rounding swamps the signal, worst relative residual 255. What replaced both was
a coefficient *reconstruction*: the exact symbolic fourth derivative of the price, sampled at 80 decimal
digits, solved as a 28-coefficient linear system and re-tested on 200 fresh points per order spanning
`S` 40-160, `sigma` 0.08-0.60, `T` 0.08-3.0 with non-zero `r` and `q`; worst relative error 4.5e-77. Two
rules come out of it. A factor that happens to be 1 at the tenor you test is not a factor you have
verified. And an equality checked at one point is a transcription test, not a reading test.

**41. The same reconstruction found a second, unrelated error in the same block.** `R(0,4)` had been
committed with the opposite sign — no factor-of-one story explains that one, it was simply transcribed
wrong. Because the new method solves for the coefficients rather than copying them from a derivation, the
sign fell out of the linear system with the rest. Both are corrected in §8 of that report, which now
states the uniform shape `V = P S^(1-n_spot) T^(n_sigma/2) R(d1, v) / v^3` — the shared `v^3` denominator
and the fact that neither `r` nor `K` survives outside `d1` are what make the five forms usable in a core
whose model is BSM with a dividend yield rather than the chart's zero-rate case.

**42. A verification test asserted an identity about the wrong order, and only failed because the
arithmetic disagreed.** The core's `MixedFourthDerivatives` is checked, in part, by differentiating the
published homogeneity relations `vanna = V_SSS S^2 sigma T + 2 S sigma T gamma` and
`volga = V_SSsigma S^2 sigma T + gamma S^2 T`. A third relation was written for `V_Ssigmasigmasigma` as
"d(volga)/dS". It is not fourth order: `volga` is `d2V/dsigma2`, so one spot derivative lands on
`V_Ssigmasigma`, the third-order partial the core already publishes. The test failed by a factor of -14
against the number it claimed to check — which is the shape of the mistake rather than a tolerance
problem, and is worth recording because the same slip, had the two orders coincidentally agreed at one
point, would have produced a green test that proved nothing. Two of the four partials have an exact
published partner; the other two have no order-four partner to differentiate into and are held by finite
differences alone (three independent routes for each, worst residual-to-band 1.1e-2).

**43. A struct was bound to Python without its function, and the parity guard could not see it.**
`bindings/python_bindings.cpp` registers a class and a function as two separate statements. Only the
class was added, and `test_extension_surface_parity.py` — which compares the compiled module against
what the bindings file *declares*, in both directions — passed, because the declaration it was missing was
also missing from the source. The detector was not a guard but the new experiment calling the function and
raising `AttributeError`. That is the correct place for it in this case (the API is used by a producer that
would otherwise silently publish a truncation built on nothing), but the gap is real: nothing derives
"every public core entry point is reachable from Python". Recorded here as open rather than fixed, because
the list of what should be reachable is a claim the repository has not made anywhere.

Verification for the phase, in the tools' own words: `100% tests passed out of 201` (548,217 assertions in
200 Catch2 cases), `437 passed` under pytest, `suite: 16/16 executed and passed`, `7/7 checks passed`,
`ruff`/`mypy`/`clang-format` clean, `latexmk` output 42 pages. The fourth-order closed forms were also
re-derived against the shipped price function's exact derivatives before any C++ existed, so §8 of the
Phase 15 report, the core implementation and the three C++ test cases are three independent renderings of
the same five polynomials.

**44. A band sized from one machine rejected a machine that is not wrong — twice.** Phase 16 gates the
fourth-order residual's fall on a log-log slope band of 4.6-5.2, derived from four rays measured here
(4.73-5.01). The CI runner, executing the identical committed artifact, measured 5.223 on the crash ray
and the experiment raised. The band was widened to 4.6-5.6 on the theory that the ceiling was the
problem; the next CI round failed on the *floor* instead, with 4.323 on the shallow ray where this
machine measured 4.729. Nothing had drifted in the mathematics either time: the quantity fitted is the
fifth-order remainder, which is small relative to the noise of subtracting book values near 1.09e5, so
its fitted slope carries platform slack of a few tenths — and the slack is largest exactly on the ray
whose residual is smallest, which is why one edge is not enough to fix.

The shape of the gate changed, not just its numbers. A band whose ceiling is one observation plus a
rounding margin is not a band around the integer; it is a copy of a laptop. The absolute bands are now
gross-error checks (cubic 3.5-4.6, quartic 4.0-5.8), and the load-bearing ordering evidence is
scale-free: the quartic residual smaller in magnitude than the cubic's at every scale in the window, its
ratio falling monotonically over the three largest above-floor scales, and the two slopes compared
*within* a run with the sign gated and no margin.

The third CI round is the one that finishes the lesson. What round two left in place — the ratio's own
log-log slope, gated at `>= 0.5` and measured 0.62-1.04 here — came back at 0.381 on the shallow ray, so
the gate became a monotonicity test over `0.3, 0.1, 0.03`, the three largest above-floor scales, where
the residuals sit far enough from the floor for an ordering to mean the same thing on any machine. The
rule this finding actually leaves behind is therefore narrower and harder than "size the band from every
platform": *a gate on a quotient of two subtraction residuals is a magnitude gate wearing a relative
mask.* Ratio, slope and separation are all such quotients; only their signs and orderings travel between
platforms. The measured slopes and ratios are still published, each attributed to the machine that
produced it (`docs/analysis/fourth_order_crossing_map.md` §2), and it is the artifact's own
`reproduction_policy` that tells a re-run which of them it may compare by value. Third time, third shape
(#37, #44, and the `Assert in the measuring environment` rule): a tolerance derived from one measuring
environment is a claim about that environment.

**45. A reproducibility exemption written as a list of field names is a prediction, and the runner
proved it wrong a fourth time.** The committed `reproduction_policy.conditioning_limited` held six leaf
names (`residual_after_cubic`, `residual_after_quartic`, `residual_ratio_quartic_over_cubic`,
`measured_zeros` and the two nearest-zero distances). The runner re-ran the experiment in a temporary tree
and reported twenty differing leaves, every one of them under `rays.<label>` — three fitted slopes, two
standard errors, the ratio's own span statistics, `ratio_smallest`, `ratio_at_the_fit_floor`, and the
per-scale residuals and ratios beneath them. The message is capped at twenty entries, so the real count is
at least that. None of it is drift: each is a quotient of two residuals that are subtraction residue, or a
root located in one, exactly the kind finding 37 and limitation #75 already describe. What was wrong was
the *shape of the declaration* — a list of names can only ever be as complete as the last platform that
went through it.

Closing it by construction instead. The fitted headline numbers are now built into one nested block,
`headline.fits`, beside the counts and published amounts that stay flat in `headline`, and the policy reads
`["rays", "columns", "headline.fits"]`. A new fit joins the exemption by where it is computed rather than
by someone remembering to write it down. The runner's diff also surfaced a verdict in the same case:
`floor_turnaround` asks whether the smallest-scale ratio exceeds the next one up, and both sides of that
comparison *are* the floor, so the answer belongs to the platform. The producer declares that in
`reproduction_policy.noise_decided_verdicts`; the shared comparator honours the declaration only for an
experiment that makes one, so `two_factor_bound` and `restrike_gamma_map` keep every verdict gated, and the
local assertion in `test_fourth_order_crossing_map.py` still pins all four rays in *this* artifact rather
than relaxing the claim.

The guard test is `test_the_declared_families_cover_the_paths_the_runner_disagreed_on` and
`test_the_exemption_does_not_reach_a_count_a_closed_form_or_a_shape_change`: seven perturbed noise leaves
must be tolerated, and five perturbed real values plus a renamed field and a dropped zero must be caught.
Both directions were then mutated to prove they fire. Narrowing the declared families to `["rays",
"columns"]` turned the tolerance guard red on
`.headline.fits.residual_slope_cubic_span[1]: 4.366457010912464 vs 4.466457010912464 differ by more than
4.4e-05`; widening them to cover the whole payload turned the catching guard red on "a zero count inside
`columns` was replaced and the comparison said nothing". The artifact was restored from a byte copy and
verified with `cmp`. `uv run pytest tests/python/test_fourth_order_crossing_map.py` — 16 passed in 0.49 s.

The rule: *an exemption expressed as names predicts which numbers will move; an exemption expressed as
where a number is built states a property of it.* Four CI rounds is the price of the difference, and the
two-directional plant is what stops a fifth.

## Addendum — Phase 17, the check finding 43 said to write (2026-10-02)

Finding 43 was recorded open with the reason: *"the list of what should be reachable is a claim the
repository has not made anywhere."* Phase 17 makes the claim and enforces it.

The claim is keyed on `[[nodiscard]]`, because that attribute is the core already stating `this result is
the point of calling` — a stronger anchor than a list assembled in a test file. `tests/python/
test_extension_surface_parity.py` now reads every header under `cpp/include/quantrisk/`, takes the
namespace-scope declarations carrying it (85 names over 92 declarations), and requires each to be either
registered in `bindings/python_bindings.cpp` or disclaimed at its declaration by a `// python:` marker.
24 declarations are disclaimed, and a disclaimer is a checked fact rather than a sentence: `via X` has to
name a function the bindings really register, `via Class.member` has to name a field of a bound struct, a
marker sitting on a function that *is* bound is stale, and a marker left above a declaration that no
longer exists is orphaned. All four failure modes are planted in tests, and so is finding 43's own shape —
a new core function reaching neither a binding nor a marker — with the differential stated in the same
test: the two-way parity comparison that shipped in Phase 14 stays silent about it, which is exactly why
this third direction was needed.

Two things this does not claim, both recorded rather than glossed. The attribute is not applied uniformly
in the core, so a namespace-scope function *without* it is outside the claim; those are inventoried by a
separate test and pinned to exactly one name (`stats::quantile_linear`), so the residual is a list someone
must extend deliberately instead of a gap. And the markers' reasons are prose: the guard verifies the
route each one names, not that the reason is still the right one. Limitation #80.

Verification, in the tools' own words: `uv run pytest tests/python -q` — 446 passed; the parity file's own
13 tests in 0.27 s; `uv run ctest --preset dev` — 100 % tests passed out of 201 after the header edits;
`uv run --frozen clang-format --dry-run -Werror` on all 29 headers — exit 0; the falsification sweep on the
committed tree — 22/22 planted defects rejected, the new entry
(`core-declares-a-function-nobody-binds`) caught by the guard it names.
## Addendum — Phase 18, the transferability claim, and a radius that contradicted its own evidence
(2026-10-03)

**46. An artifact published a decision and the values it was decided over, and nothing compared them.**
`experiments/second_book_crossing_map/run.py` measures a crossing radius on five books. Its first version
walked the twelve columns in order of `|delta|` and stopped at the first failure — which is nearly the
right rule, and wrong in one respect: a magnitude carries *two* columns, `-x` and `+x`. On the long-dated
book the `-0.15` column passed at 0.00022, so the walk recorded 0.15 before the `+0.15` partner at 0.02347
stopped it. The artifact then carried `radius_cubic = 0.15` and, four fields away,
`worst_distance_inside_cubic_radius.cubic = 0.0235` — a radius containing a column the same file called a
failure, against a tolerance of 0.005. Both fields were published; both were checkable; no guard read them
together. It surfaced by accident, when a note-figure test asked for a value the artifact no longer
carried and the two disagreed.

The fix is in three places rather than one, because one fix would leave the same shape reachable again. The
rule groups by magnitude and requires every crossing column at that magnitude to pass. `check()` refuses
to publish a radius whose widest in-range distance exceeds the tolerance, so the contradiction is now
unrepresentable rather than merely unfashionable. And `tests/python/test_second_book_crossing_map.py`
re-derives every radius from the artifact's own distances — including re-deriving each stored
`*_within_tolerance` verdict, so the radius is built from numbers rather than from the producer's yes/no —
and plants the asymmetric pair in *both* column orders, because the defective walk agreed with itself
whenever the failing sign happened to come second. The negative control ran on a copy of the tree with
`all` replaced by `any`: the run refused to publish, naming the book, the 0.3 radius and the 2.347e-02
distance.

The rule: *a field that is a decision over values another field carries is a second source of truth, and
publishing both without a comparison between them is how a wrong rule survives its own artifact.* The
phase also corrected what the published claim had been: the direction of the order-four widening transfers
to 5 of 5 books and its magnitude to none — `0.05 -> 0.15` is one ladder's pair, the five factors are 1.3
to 3.0 — and the mechanism v1.6.0's note leaned on, the order-four-to-three ratio, does not order the
widening at all. `docs/limitations.md` #81, validation row 20, and a dated correction in
`docs/release_notes_v1.6.0.md` carry that; `docs/analysis/second_book_crossing_map.md` §3 argues it.

**47. The evidence freeze hashes the directories it names, and its verifier cannot see a directory it
was never told about.** `scripts/build_evidence_manifest.py` walks a hand-kept list of result
directories. Phase 18 added `experiments/second_book_crossing_map/results/` and the freeze stayed at 83
artifacts, while `verify_evidence_manifest.py` reported `0 MISSING` and `0 on disk but not in the
manifest` -- both correct about the list it walks, and silent about the one thing outside it. A new
experiment's evidence is therefore invisible to the mechanism whose job is to notice that evidence
changed, which is finding 25's "absence produces no output" one level further down the stack: the guard
there was checking that a *check* ran, this one is that the *population* was enumerated.

Closed by deriving the population from the tree:
`tests/python/test_artifact_metadata.py::test_the_manifest_hashes_every_experiment_results_directory`
compares the frozen manifest's entries against `experiments/*/results` on disk, and the sweep carries
`experiment-results-the-evidence-freeze-never-saw` -- a probe directory no one declared -- so CI re-runs
the proof that an undeclared directory is caught rather than counted as clean. The directory itself is now
declared and the manifest re-frozen at 85 artifacts.

Verification for the phase, in the tools' own words: `uv run pytest tests/python -q` -- 459 passed;
`uv run ctest --preset dev` -- 100 % tests passed out of 201; `uv run ruff check .` and
`uv run ruff format --check .` -- all checks passed, 138 files already formatted; `uv run mypy
python/quantrisk` -- no issues in 23 source files; `uv run clang-format --dry-run -Werror` on the 29
headers -- exit 0; `uv run python scripts/run_benchmark_suite.py --require-all` -- `17/17 executed and
passed, 0 skipped, 226.4s`; `uv run latexmk -pdf` -- 44 pages, 1001529 bytes; and the falsification
sweep on the committed tree (`2e8142a`) -- `27/27 planted defects were rejected by their guard.`


## Addendum — Phase 19, the debt item Phase 17 published about itself (2026-10-03)

**48. An inventory was right for a reason that had nothing to do with the scanner that produced it.**
Phase 17 closed finding 43 with a claim keyed on `[[nodiscard]]`, and a second test whose whole job was
to list what that key missed. The list came out as exactly one name, `stats::quantile_linear`, and the
test pinned it. The scanner that produced it, though, walked back from a declaration's name to the
previous newline to find the statement's start -- and these headers wrap. `[[nodiscard]]
MixedThirdDerivatives` and the function name on the next line are one declaration, and that walk read
the name's line alone, concluded nothing was marked, and reported it. Calling the function directly on
the tree returned 23 names, not one. What made the test correct was an unrelated filter: the residual
dropped any name the attribute scan had already covered or the bindings already registered, and every
false positive happened to satisfy one of those. So the assertion held, the prose figure was right, and
the instrument underneath was wrong -- which is the shape of finding 25 again, one level down: a check
whose passing does not demonstrate what it claims to demonstrate.

Phase 19 removes the ambiguity rather than documenting it. A declaration's statement now begins at the
previous `;`, `}`, `{` or blank line, so a wrapped attribute is seen by both scanners; the population of
the claim is every namespace-scope declaration, marked or not, and the residual is asserted *empty*
instead of inventoried. The parser's own test pins the shapes that used to fool it -- an attribute on the
name's own line, an attribute a line above the name, a struct member (which must NOT count), and one
genuinely unmarked declaration, the only name that may be reported.

The debt item itself closed the same day. Seventeen functions in four headers carried no attribute:
`sum_compensated`, `mean`, `sample_variance`, `sample_stddev`, `quantile`, `mean_of_largest_sorted`,
`autocorrelation`, `standard_error_of_mean` and `quantile_linear` in `core/statistics.hpp`; `version` and
`build_metadata`; `normal_pdf`, `normal_cdf`, `inverse_normal_cdf`; and the three covariance estimators.
Every one returns a value that is the point of calling it, so every one is marked now, and
`quantile_linear` -- the only one that stays unreachable from Python, because it takes data the caller
already sorted -- carries the disclaimer at its own declaration, where the guard tests the route it names
instead of reading the sentence. The surface is 109 namespace-scope declarations, 101 distinct names, 25
disclaimed, and no guard reaches the three things still outside it: class members, the truth of a
disclaimer's reason, and functions declared only in a `.cpp`. Limitation #80 states those; the counts are
policed by `test_the_documents_that_count_the_core_surface_count_it_correctly`, whose own plant edits one
of them in the register.

Verification, in the tools' own words: `uv run pytest tests/python -q` -- 460 passed; the parity file's
own 14 tests; `uv run ctest --preset dev` -- 100 % tests passed out of 201 after the header edits and a
full rebuild; `uv run ruff check .` and `uv run ruff format --check .` -- all checks passed, 139 files
already formatted; `uv run mypy python/quantrisk` -- no issues in 23 source files; `uv run clang-format
--dry-run -Werror` on the 29 headers -- exit 0; the falsification sweep on the committed tree
(`5bb7e12`) -- `29/29 planted defects were rejected by their guard.` No artifact was regenerated, so the
manifest frozen at `2e8142a` still verifies: `85 OK / 0 CHANGED / 0 MISSING / 0 unlisted`.

---

## Addendum — Phase 20, a count three documents repeated and a check that could not fail (2026-10-04)

**49. A guarded fact is not a guarded document.** `test_documents_that_count_the_cpp_tests_agree_with_the_build`
owns the C++ totals by matching one pattern per document — `# (\d+) C\+\+ tests` in the README and the
reproducibility note, `(\d+) C\+\+ tests under CTest` in the interview file. When this phase's three new
`TEST_CASE`s took CTest from 201 to 204, the guard named the three, went red, and the three were fixed. The
same two documents carried four more restatements of the same fact that no pattern reaches: `Today that is
201 C++ tests (548,217 assertions in 200 cases)`, a command line annotated `# 201 C++ tests`, a citation table
reading `201 / 423 now` against a Python count that had moved twice since, and — in the same table row — `docs/limitations.md`
`(66 entries)` while the register held 81 at the phase's start and 82 at its end. Pattern-keyed coverage counts
phrases, not claims, so a document can be simultaneously guarded and wrong about the number it is guarded on; the
stale `66 entries` had outlived two releases without any gate noticing. All seven spots are synced now and the
plant `readme-overcounts-the-cpp-suite` re-keys to the new figure. What is *not* fixed is the assertion and
Catch2-case totals (`548,368` in `203` cases): CTest lists tests, not assertions, so the only cheap owner is a
count of `TEST_CASE` in `tests/cpp/*.cpp` for the case total, and the assertion total has no derived source at all
and stays prose. Phase 19 debt item 3 lists that residue and this phase did not close it.

**50. An assertion that returns True whatever the expression is.** The derivation script this phase added
(`scripts/derive_fifth_order_partials.py`) gated the parsed source numerator with
`expression.is_polynomial(W, V)`. `sp.symbols("w v", real=True)` and the `Symbol("w")` that `sp.sympify`
produces from a bare name are *different sympy objects*, so every parsed `w` was treated as a coefficient and
the check reported True on any expression, including one carrying a stray `sigma` — the counterexample is in
the phase report. Free-symbol containment (`expression.free_symbols <= {W, V}`) is what gave the assertion a
population, and the degree caps that came with it replaced a cap I had written from reasoning rather than
measurement: `total_degree <= 5` is false on this family, whose pure-volatility numerator contains `d1^8`, and
it fired on `q23` before anything shipped. Same class as finding 48 — a check whose stated population is
smaller than the fact it names — and worth the record precisely because the defective check was written by the
phase whose subject was making derivations verifiable.

Verification, in the tools' own words: `uv run ctest --preset dev` -- 100 % tests passed out of 204, and
`./build/dev/quantrisk_tests --verbosity quiet` -- `All tests passed (548368 assertions in 203 test cases)`;
`uv run pytest tests/python -q` -- 465 passed; `uv run quantrisk validate` -- 7/7; `uv run ruff check .` -- all
checks passed; `uv run ruff format --check .` -- 142 files already formatted; `uv run mypy python/quantrisk` --
no issues in 23 source files; `uv run clang-format --dry-run -Werror` on the eight touched C++ files -- exit 0;
`uv run --with sympy python scripts/derive_fifth_order_partials.py` -- exit 0, part A's six worst relative
disagreements between `4.7e-59` and `8.7e-58` over 60 markets and part B's worst `4.619e-15`, and its own
negative control -- planting a one-unit slip in `q32` produced `q32: worst relative disagreement 300.0` and
`FAILED: ['q32']`, with the file restored byte-identically (sha256
`92e8bb61c2527c99768b9d2eef67a0f02865b0f3bf8d09f074d942e6f4bdaf8e` both sides) and exit 0 again. No artifact was
regenerated, so the manifest frozen at `2e8142a` still verifies: `85 OK / 0 CHANGED / 0 VOLATILE / 0 MISSING /
0 unlisted`.

---

## Addendum — Phase 21, the gate that fired on a correct result, and the plants my own sync disarmed (2026-10-04)

**51. A refusal can only be trusted on a case it is aimed at.** `experiments/fifth_order_crossing_map`
publishes, for each order, the contiguous paired-magnitude radius and the worst nearest-zero distance
inside it, and refuses to write an artifact when a radius contains a column outside the tolerance that
defines it. The first version looked each order's worst distance up in the *quartic's* range -- a dict
that already had all three orders keyed by name, so nothing looked wrong about indexing it by order --
and the run died on its own control book: the published ladder's cubic radius of 0.05 was rejected
because a column at 0.15 sat 1.89e-02 away, a column that radius never claimed to cover. The defect is
invisible in the direction a validator is normally tested: it fires, loudly and with a correct-looking
message, on data that is fine, and it would have *passed* an incoherent radius whose own range happened to
be clean. So the gate was proved by aiming it at both cases -- a loose column outside the cubic radius
must not reject it, and identical numbers with the loose column inside it must -- which is what
`test_a_radius_is_judged_only_by_columns_inside_it` now pins, with `fifth-order-radius-judged-by-another-orders-range`
planting the original conflation back into the producer to show the guard can still fail. The same
conflation is what Phase 18 had to fix twice in the radius *rule*; finding it a third time, in the check
that was written to catch it, says the shape is easy to re-enter and worth a named test each time.

**52. Editing the prose silently disarmed the falsification harness.** Eight of the 30 declared plants key
on figures this phase moved -- the matrix row count, the suite count, the Python test totals, the README's
speedup. Re-keying them produced two entries whose `replacement` was identical to the new `anchor`,
because the documents had caught up with what the plant was trying to assert: the sweep would have
reported `33/33 planted defects rejected` while those two planted nothing at all. A harness that
verifies its targets must also police its own list, and `test_every_declared_mutation_names_one_unique_anchor_and_a_guard_that_exists`
did exactly that job -- it refused the identical pair, and separately refused two anchors that no longer
occurred and one whose edit would have overwritten a tracked file under `kind="tree"`, which in this
harness means "a file that must not exist yet".

**53. The sweep caught a plant that proved nothing.** Its own line: `32/33 planted defects were rejected
by their guard`, and the escape was `fifth-order-sums-drop-the-book-quantity`, which replaces the book
quantity in the experiment's `fifth_order_sums` and named
`test_the_core_sums_behind_the_quintic_term_are_the_shipped_ones` as its guard. That guard is a check of
the *artifact against the bindings*: it recomputes the six sums from `black_scholes_mixed_fifth_derivatives`
without calling the producer's helper, deliberately, because a test that imported the producer's own
function would certify only that the file agrees with itself. The consequence is that no edit to the
producer can turn it red, so the plant was aimed at a wire the mutation never touches -- a link error,
not a weak guard, and invisible to every check except running the sweep and reading the one line that
says `guard-stayed-green`. Fixed by pointing the plant at the reproduction test, which does consume the
helper, and adding the counterpart plant the guard actually needed: `artifact-publishes-a-book-sum-the-core-does-not`
perturbs one published sum in the artifact by a digit, which is the only thing that check can see. The
list is now 34 entries, each with a guard that reacts to the edit its identifier describes.

Verification, in the tools' own words: `uv run python scripts/run_benchmark_suite.py --require-all` --
`18/18 executed and passed, 0 aggregated from disk, 0 failed, 0 skipped, 174.9s total`;
`uv run pytest tests/python -q` -- 477 passed; `uv run ctest --preset dev` -- 100 % tests passed out of
204; `uv run quantrisk validate` -- 7/7; `uv run ruff check .` -- all checks passed;
`uv run ruff format --check .` -- 147 files already formatted; `uv run mypy python/quantrisk` -- no issues
in 23 source files; `uv run latexmk -pdf` -- 44 pages, 1003152 bytes; the manifest rebuilt over the new
results directory and verified at `94 OK / 0 CHANGED / 0 VOLATILE / 0 MISSING / 0 unlisted`, then re-frozen
on the committed tree; `uv run python scripts/run_mutation_suite.py --list` -- 34 plants declared; the sweep on `fb556cd` -- `34/34 planted defects were rejected by their guard` (its first run, on `e5bb43e`, reported 32/33 and named the escape).

---

## Addendum — Phase 22, the runner finding what the laptop could not (2026-10-04)

**54. Two assertions passed on every darwin machine and were wrong, and a third gate described them
badly.** The `v1.7.0` version bump required re-running the whole suite, and the push that carried it also
carried Phase 21's tests to a Linux runner for the first time. It went red twice, for two different
reasons, and green locally each time.

(a) `test_the_core_sums_behind_the_quintic_term_are_the_shipped_ones` compared a published book sum with
one recomputed from the bindings **bit for bit** -- `-78.60804475268505` against
`-78.60804475268517`. The gap is `1.5e-15` of the value: `libm`'s `exp`/`log` differing in the last bits
between the two platforms, which is precisely what `docs/limitations.md` #63 already says the
reproduction comparator handles with `1e-12` relative slack. The assertion was written as the strongest
thing that passed locally, and the strongest thing that passes locally is not the claim the repository
makes. It now asserts the documented slack, and its plant moved with it: a digit flip four places into
the mantissa, which is `1.3e-5` and cannot be confused with a platform difference.

(b) `docs/limitations.md` still said the offline lane collects `396` tests while `README.md`,
`docs/reproducibility.md` and the report had all been moved to `408`. The guard that polices this pair
keys per document, and the sentence in `limitations.md` is phrased a fourth way -- "the same tree
collects 396 tests without it" -- so nothing caught it until CI ran the lane that has no oracles. This
is finding 49's shape again one sentence over: pattern coverage is coverage of phrases, not of claims.

(c) The manifest's own wording overstated. After the bump `verify_evidence_manifest.py` reported `8
CHANGED (result content differs)`, and every one of those eight differed only in a timestamp, the
embedded `quantrisk` version, the `git_commit`/`binary_git_commit` pair, the `uncommitted_paths` list, a
sibling CSV's hash, or a wall-clock column. Checked leaf by leaf: no non-timing leaf moved in any of them,
and the two CSVs were re-parsed with their `runtime_seconds`/`paths_per_second`/`seconds_per_path`
columns dropped -- 24 and 36 rows, identical. The distinction the tool exists to draw (reproduction
versus tampering) is therefore right in its verdict and wrong in its sentence: a freeze that moves for
provenance reasons is described as though a number had moved. Recorded rather than quietly re-labelled,
because the day something real moves, that is the sentence a reader will trust.

Verification, in the tools' own words: `uv run pytest tests/python -q` -- 477 passed; `uv run ctest
--preset dev` -- 100 % out of 204; `uv run quantrisk validate` -- 7/7; `uv run ruff check .` -- all
checks passed; `uv run ruff format --check .` -- 148 files already formatted; `uv run mypy
python/quantrisk` -- no issues in 23 source files; `uv run clang-format --dry-run -Werror` on the four
touched C++ files -- exit 0; `uv run python scripts/run_benchmark_suite.py --require-all` -- 18/18
executed and passed, 158.7 s; `uv run latexmk -pdf` -- 44 pages, 1003118 bytes.

## Addendum — Phase 23, the report that contradicted itself (2026-10-05)

**55. Three present-tense sentences in `paper/technical_report.tex` described a repository that no
longer existed, and the one that mattered shipped in `v1.7.0`.** The completion audit run after the
release read the document rather than the gate output, and found what no guard could: a report whose
guards all compare numbers, in a document whose defects were sentences.

(a) §Limitations opens "The manifest is committed and verified: 69 artifacts, 6,208,835 bytes, of which
8 correctness benchmarks, 1 performance benchmark, 40 statistical experiment files, 4 suite-aggregate
files and 16 offline fixtures". That triple is *exactly* `evidence/manifest.json`'s `totals` at
`v1.1.0` -- 69 / 6208835 / 40, read from the tag -- and the sentence has been shipped in `v1.2.0`,
`v1.3.0`, `v1.4.0`, `v1.5.0`, `v1.6.0` and `v1.7.0`. The same PDF's §1 prints "the frozen manifest hashes
94 artifacts". One document, two statements of one fact, the stale one six releases old, and no reader
between them: `test_the_report_states_the_manifest_the_freeze_produced` now reads all seven numbers out
of the manifest's `totals` block and compares them with the sentence.

(b) §Stress Testing said, in the present tense, that "the experiment that would use these terms was
specified and then deliberately not run" -- written at Phase 20 (`631d7c5`) as a true sentence about
`experiments/fifth_order_crossing_map/`, refuted by Phase 21, which ran it, registered it as member 18
and published `experiments/fifth_order_crossing_map/results/fifth_order_crossing_map.json`. It was still
in the file when `v1.7.0` was tagged, so the released PDF asserts that a delivered experiment was
withheld. Phase 21 synced the documents a guard pushes -- matrix row 22, limitation #83, the suite and
test counts -- and the report's paragraph had no guard, because the claim carried no number. Two guards
close that shape: the report must name the directory of every experiment the suite registers
(`test_every_registered_experiment_is_named_in_the_report`, which would have been red from Phase 21
onward), and the paragraph's five figures are re-derived from the artifact's `headline`, `books` and
`fits` (`test_the_report_states_the_order_five_headline_the_artifact_holds`).

(c) Two smaller restatements of the same kind. §Limitations said the report's own member count was what
`README.md` "quotes for ``twelve members executed''" -- README has not contained that string since the
suite grew past twelve, and the sentence had been rewritten to describe the *kind* of claim rather than
a value it no longer holds. And `docs/interview_defense.md` annotated the sweep's command with
`# 18/18 planted defects rejected`, written at Phase 14 (`74359f9`) when the harness held eighteen
plants, against 38 now: a command comment is an instruction, and an instruction that names a superseded
count teaches the reader that the falsification harness is a third of its size.
`test_a_command_line_that_counts_plants_counts_the_declared_ones` reads the annotation, and the dated
records that quote their own run's verdict stay as they are.

**Falsification, measured rather than asserted.** Each of the three report guards was run against
`paper/technical_report.tex` as committed at `8680d63` -- the document as shipped -- before the fix was
written. (a) reported three violations -- 69 artifacts against the freeze's 94, 6,208,835 bytes against
7,145,018, and 40 statistical experiment files against 65. (b) reported `['experiments/fifth_order_crossing_map/']` as never
named. (c) reported the widening string and the ratio span absent. All four new guards therefore can
fail, and four plants declare the defects they catch:
`report-counts-a-manifest-the-freeze-does-not-have`, `report-drops-an-experiment-from-its-own-account`,
`report-quotes-a-stale-order-five-headline`, `docs-command-comment-counts-superseded-plants`. The
harness grew 34 → 38 declared plants, and two anchors that the count sync disarmed
(`readme-undercounts-the-limitation-register`, `report-counts-stale-python-tests`) were caught by
`test_every_declared_mutation_names_one_unique_anchor_and_a_guard_that_exists` before any of this was
committed -- finding 52's failure mode, firing as designed.

(d) **The same shape repeated inside the phase that fixed it.** Four guards added four tests, the
with-oracles count was synced 477 → 481 on the laptop, and the offline reading in
`docs/limitations.md` #63, `docs/reproducibility.md`, `docs/interview_defense.md` and the report still
said 408 -- the runner, the only environment with no oracles to collapse, collected 412. Finding 54(b)
was this fault at the previous release, so the lesson is not that one document drifted but that the
offline count has no local owner at all; it is registered as Phase 23 §8 item 2 rather than patched in
silence.

**What the released asset cannot be told to do.** `v1.7.0`'s `technical_report.pdf` was built from the
tag, so the sentences above are in it and cannot be removed without moving the tag, which would break
the provenance the release records. `docs/release_notes_v1.7.0.md` carries a dated erratum naming both
sentences instead, and the repository's own `paper/technical_report.pdf` is rebuilt from the corrected
source. `docs/limitations.md` #84 states the residue: the guards own the shapes they name, and a false
sentence with no number and no registered path is still caught only by a reader.

## Addendum — Phase 24, a command nobody ran and a build that lagged its source (2026-10-06)

**56. "Re-runnable" is not "run", and two documents were free to agree on a number nothing produced.**
Phase 20 shipped `scripts/derive_fifth_order_partials.py` as the reason the order-five numerators are
*derived* rather than typed, and the records quoted its output: `docs/validation_matrix.md` row 21 says
"8.7e-58 worst relative over 60 markets, re-runnable", and §Stress Testing of the technical report says
"$8.7 \times 10^{-58}$ relative worst at 60 working digits". Both were true as statements about the file.
Neither was a measurement the repository performed: `sympy` was not a dependency of any group CI installs,
and no test invoked the script, so between Phase 20 and this phase the identity ran only when a human chose
to type `uv run --with sympy ...` -- which after Phase 21 changed the same file's neighbourhood is never.
A committed command with no executor is worse than a sentence, because it reads like an owner.

(a) **The fix has to make the number produced, not available.** `sympy` moved into
`[dependency-groups] dev`, which is the group `uv sync` installs in all three CI jobs (the `oracles` extra
remains opt-in, so the offline lane is still offline), and
`tests/python/test_fifth_order_partials.py::test_the_derivation_command_agrees_at_the_precision_floor`
executes the script in a subprocess and asserts part A's six fields at the script's own `1e-40` floor and
part B's grid summary at the `1e-12` cross-platform slack `docs/limitations.md` #63 documents. Part B is
banded rather than compared digit for digit because finding 54(a) is exactly what happens when a float64
`libm` difference is asserted as equality.

(b) **The two quotations now have to agree with each other and with the run.** The test reads row 21 and the
tex sentence, requires identical `(mantissa, exponent, market count)` triples, and requires the run's worst
residual to sit in the same order of magnitude as the quoted one. The mantissa is deliberately *not*
asserted: the last digits of a 60-digit mpmath residual are not a cross-platform fact, and a guard that
required them would be a false-positive machine. An order of magnitude is portable, and the failure this
catches moves by dozens of orders.

(c) **Falsification, before the commit.** With `v_value**4` changed to `v_value**3` in the derivation's
prefactor quotient -- the shape claim, not a coefficient -- part A reported
`FAILED: ['q50', 'q41', 'q32', 'q23', 'q14', 'q05']`, the script exited 1, and the new test went red on the
first assertion. Restored from a captured copy and hash-verified: `9b2431c47a9a46e067ce1b569e0467b879fea229c734d10e424acea0f3e65375`
before and after. The harness carries it as `derivation-prefactor-exponent-off-by-one` (39 plants declared),
and the routes that check the same numerators by finite difference cannot see it: they are banded at `1e-3`
relative in Python and `1e-8` in C++.

(d) **A second instance of the hole `docs/reproducibility.md` already names.** While writing the release-page
erratum I rebuilt `paper/technical_report.pdf` and found the committed copy had been built *before* the
offline test count moved 408 → 412, so the tree held a PDF quoting a number its own `.tex` no longer
contained. The note says plainly that nothing on the runner verifies PDF-against-tex, and records a Phase 11
instance; this is the second. The PDF is rebuilt here and the rule from now on is that a tex edit rebuilds it
in the same commit, but the *owner* is still missing, because checking it needs a PDF text extractor as a
project dependency, which the repository has declined on purpose.

(e) **The release body and the release note are two documents restating one release.** `gh release view v1.7.0
--json body` returns 92 lines; `docs/release_notes_v1.7.0.md` holds 111 and gains dated corrections the
GitHub page never received. Nothing compares them, and a guard that would have to call the API is a network
test this suite does not run. Registered rather than fixed; the erratum was written into both on 2026-10-06,
and the pre-edit body is committed at `docs/release_bodies/` so the edit is reversible by anyone.

## Addendum — Phase 25, the two numbers CTest cannot see (2026-10-06)

**57. Four documents quoted a C++ total that no C++ check produced, and the phase that fixed it found
its own guard was the fifth such quotation.** `548,368 assertions in 203 test cases` sat in the README,
`docs/reproducibility.md`, `docs/interview_defense.md` twice and `paper/technical_report.tex`. Finding 49
had named this residue three phases ago -- "CTest lists tests, not assertions, so the only cheap owner is
a count of `TEST_CASE` in `tests/cpp/*.cpp` for the case total, and the assertion total has no derived
source at all and stays prose" -- and Phase 25 closed it by taking the second producer seriously as well:

- the assertion total is read from the compiled binary's own summary line
  (`./build/<preset>/quantrisk_tests --verbosity quiet` prints
  `All tests passed (548368 assertions in 203 test cases)`);
- the case total is counted from `tests/cpp/*.cpp` (`203` `TEST_CASE(` blocks) and required to equal the
  binary's, so the documents are quoting a compiled suite that is the source they describe, not one number
  quoted by five files;
- the CTest entry count is left to `test_documents_that_count_the_cpp_tests_agree_with_the_build`, because
  finding 49's other lesson is that a second owner of one number is a second chance to be wrong.

Falsification, both arms. The document arm is declared as `readme-quotes-a-stale-assertion-total`
(39 → 40 plants) and was additionally run live before the commit: `548,368` → `548,000` in the README,
guard red at `tests/python/test_artifact_metadata.py:1037`, README restored to
`f7df438e01206b8a30c515b9efd67ceddc6ac8080cb3e2d5d73a8f26fdecf770`. The source arm cannot be planted
textually without recompiling, so it was exercised in memory: appending one
`TEST_CASE("probe", "[probe]") {}` moved the counter from 203 to 204, which is the difference the guard
compares against the binary.

The residue this leaves is stated in `docs/limitations.md` #85: the guard skips where nothing has been
built, so its coverage is exactly the lanes that compile, and the offline Python test count moved again
with the new test (413 → 414), this time measured by the oracle-free probe rather than waited for --
`docs/reproducibility.md` says which instrument produced which figure.

## Addendum — Phase 26, the number only the runner could see (2026-10-06)

**58. Two findings in a row were caused by a figure that is measurable in exactly one of the two
environments the repository documents.** `docs/limitations.md` #63 states the Python test count as a pair
-- with the `oracles` extra and without it -- and forbids deriving one from the other, because the
oracle-gated modules collapse into module-level skip records whose count is not a constant of the
difference. The consequence nobody faced was that the second half of the pair had one producer: the CI
lane. Phase 23's finding 55(d) and Phase 24's §5 are the same event twice -- a phase adds tests, syncs
the number it can measure, and discovers the other from a red runner one push later.

`scripts/measure_offline_collection.py` is the second producer. It reads the `oracles` extra and the `dev`
group out of `pyproject.toml` and blocks the difference (`QuantLib`, `cvxpy`, `pypfopt`, `sklearn`,
`statsmodels` -- not `scipy`, which the CI lane does install), seeds `sys.modules` so an import fails the
way an absent distribution fails, and collects in a child interpreter. Measured on this tree: 415 items,
four module skips, zero collection errors, against 484 with the oracles installed.

**The guard checks that the probe is the runner's shape, not this machine's.**
`test_the_offline_test_count_is_measurable_before_the_runner` refuses a probe that produced collection
*errors* instead of skips (the first version did, by raising from a finder), requires four skip records,
and requires the blocked set to be non-empty -- a probe blocking nothing would report the online figure
and look correct. It then compares every living quotation of the offline count with the measurement, which
is the assertion the older count guard cannot make in an environment that has the oracles. Falsified before
the commit by the declared plant `report-quotes-a-count-the-offline-probe-refutes` (40 → 41 plants), and
twice incidentally by the phase itself: adding the guard's own test moved the measurement to 415 and the
guard went red against the 414 the documents still said, which is the failure it exists to produce.

**Fidelity, the honest account.** One comparison against the runner exists so far: the probe reported 413
at the revision where the runner's guard message said `pytest collects 413`. A second is in flight (the
Phase 25 head, expected 414) and its reading is recorded in `docs/phase_reports/phase-26-offline-count-owner.md`
§9 when it lands. One agreement does not prove the simulation, so the claim carried here is the
disagreement-detection property -- the probe says a quotation is stale before the runner has to -- and the
runner remains the arbiter of the published pair.

## Addendum — Phase 27, what a document is allowed to say without an owner (2026-10-07)

**59. A guard over a document only reaches the phrasing it was written to match, and the report had
three consequences of that.** The instrument this phase added is
`tests/python/test_artifact_metadata.py::test_every_countable_claim_in_the_report_is_owned_or_declared`:
it inventories every `<number> <countable noun>` claim in `paper/technical_report.tex` and requires each
to be owned by a named guard, inside the span a guard compares as a block, cited to an artifact the
evidence freeze hashes, or declared with a reason. Measured on this tree: 45 claims, 9 owned, 4 inside the
manifest sentence, 19 cited to a frozen artifact, 13 covered by 9 declared exemptions, 0 unowned.

(a) *The abstract and the section stated one fact two ways, and only one was compared.* The abstract
carried `55 recorded limitations` while `docs/limitations.md` had 85 entries at the start of this
phase (86 now) and the report's §Limitations said so in another phrasing that
`test_documents_that_count_the_limitations_agree_with_the_file` did compare. This is finding 55's
mechanism, not finding 55's residue: that finding was closed by comparing the two statements that
existed at the time, and the pattern recurred in a paragraph nobody had keyed. Extending the owner to
both phrasings went red immediately with `paper/technical_report.tex says ['85', '85', '55']` -- the
defect was in the tree, so no synthetic mutant was needed to prove the guard bites.

The released asset was then read rather than inferred, because a claim about what a published PDF
says is not answerable from the repository. `gh release download v1.7.0 -p technical_report.pdf`
(1,003,093 bytes, the digest the release note records) through `pdftotext` puts
`was not established: 55 recorded limitations` on line 27 of the released text, while lines 373 and
2490 of the same file state the register `contains`/`holds` **83** numbered entries -- and
`git show v1.7.0:docs/limitations.md`, counted by the repo's own numbering rule, is 83 contiguous
from 1. So the shipped report carries three statements of one quantity, one of them 28 entries
behind, and the stale one is on the first page. Corrected by dated erratum on the release page and in
`docs/release_notes_v1.7.0.md`; the tag and all four assets are untouched, per the rule the first
correction stated.

(b) *A digit guard can certify the transcription of two different quantities.*
`_quoted_identity_floor` compared `docs/validation_matrix.md` row 21's `(8.7e-58 worst relative over 60
markets)` against the report's `8.7 × 10^{-58} relative worst at 60 working digits` with one `groups() ==
groups()` assertion. Its third group is a *market count* on one side and a *working precision* on the other;
the comparison held because both read 60, and it would have stayed green if the report claimed a grid the
script never evaluated. Meanwhile the report's own market count -- `meets it at 60 markets` -- was read by
nothing at all. The helper now matches each figure to its producer in the run's stdout: markets against
`60 markets, realised d1 from ...`, digits against `part B: 60-digit nested numerical ...`, and the residual
mantissa and exponent across the two documents.

(c) *Two numeric sentences have no producer, and the guard says so.* `200,000 paths over 250 steps` and
`20, 80 and 320 steps` describe Heston probes. No Heston artifact exists under `benchmarks/` or
`experiments/` -- the manifest lists none -- so the only record of those runs is
`docs/model_cards/heston.md`, which is version-controlled but not content-hashed. They are carried as
declared exemptions anchored on the sentences themselves, and the asymmetry is registered as
`docs/limitations.md` #86: a citation makes a number traceable to a producer, a declaration records only
that a human read the sentence.

(d) *A simulation is only faithful in the lever it copies.* Phase 26's probe blocks the
`oracles`-only packages by setting `sys.modules[name] = None` in a child interpreter, and this phase
ran that child as a *test session* instead of a collection to see whether the lane could be predicted
locally. It could not, and the failure was specific:
`test_the_documents_that_count_python_tests_count_the_ones_that_exist` answers "what does this
environment collect" by spawning `pytest --collect-only` in a subprocess of its own -- which does not
inherit the parent's block, because here the distributions are installed and merely unimportable. The
parent therefore read the offline figure, the child collected the online one, and the blocked session
printed `1 failed, 415 passed, 4 skipped` where the CI lane prints no failure. `_collect_in_this_environment`
now hands the same block down, after which the identical session is green: `416 passed, 4 skipped`,
exit code 0, and its collected figure equals the probe's. The residual gap is platform state rather
than instrumentation -- the runner's own tally read `414 passed, 5 skipped` against the 415 items its
probe collected, one item skipping on Linux where it passes here -- and `docs/limitations.md` #63 now
says so instead of leaving the simulation's scope implied.

(e) *Two defects this phase produced itself, recorded because the phase's whole subject is a number
that does not belong to its producer.* First, the dated correction written into
`docs/release_notes_v1.7.0.md` cited sha256 `b0a13681…` for
`docs/release_bodies/v1.7.0-second-correction-block-2026-10-07.md`; the file's own digest is
`229c21a64c6ae190d21665e420e0a449dcfdb62f08eaa8f9bbe023a61ba60c3c`, and the cited value was the hash of
the text before that file was saved with its trailing newline. It was caught only because the file was
hashed a second time on the way to the commit, which is the same position a reader restoring the release
page would be in -- and a snapshot whose digest does not match is a silent failure rather than a loud
one. `test_every_digest_a_release_note_cites_is_its_files_own` now pairs every snapshot under
`docs/release_bodies/` with the digest the note cites for it, and the declared plant
`release-note-cites-a-digest-its-file-does-not-carry` (42 -> 43 plants) is the same edit, run live
first: the guard named both digests side by side, and the file came back to its recorded SHA-256.
Second, that same note's "What is still not here" section says `sympy` "is still not a project
dependency", which Phase 24 made false -- a present-tense bullet in a dated record, decayed in place,
and no guard reads it because dated records are deliberately outside the count guards. Registered as
`docs/limitations.md` #87 with the mitigation actually used (a dated correction line beside the stale
bullet, discoverable but unenforced) rather than resolved.

**Two properties keep the lists from becoming decoration.** An owned pattern must occur verbatim in the
source of the guard named as its owner, so a claim cannot be exempted by a comparison nobody wrote; and
every declared anchor is re-run with itself withheld, and an anchor that exempts nothing the other rules do
not already cover is reported as dead weight. That second check paid for itself during the phase, and
taught the radius lesson with it: three hand-written anchors (`12 of 12 cases`, `492 rows`,
`4 scenarios`) were genuinely redundant once the sentences cited their artifacts and were deleted, while
two incident quotations were flagged redundant *spuriously* -- under a paragraph-wide rule, two anchors
in one paragraph each looked removable because the other still covered the paragraph, and deleting both
broke the guard. Anchoring declarations to 40 characters made each quotation load-bearing again, and the
first version of the exemption rule's paragraph reading -- which had let a claim three sentences away
borrow an exemption -- was replaced by a 40-character radius around the anchor, with the paragraph rule
reserved for artifact citations, because an artifact backs an argument while a declaration is about one
sentence.

**Falsification.** Declared plant `report-adds-an-unowned-numeric-claim` inserts `41 modules` into the
abstract -- a paragraph with no citation and no declaration -- and names the inventory guard as its guard
(41 → 42 plants). The same edit was run live before it was declared: the guard reported
`line 59: '41 modules'`, the file was restored to its recorded SHA-256 (`44c2c1d5…`), and the guard went
green again. Four plant anchors were re-keyed by this phase's own count syncs (85 → 86 limitations, `# 415`
→ `# 416`, `484 pytest tests` → `485`, `# 41/41` → `# 42/42`), and the harness self-test named each one
before it could be counted as coverage.

## Addendum — Phase 28, a producer run that edited five documents, and the figure the ownership sweep had no rule for (2026-10-08)

**60. Re-measuring a volatile artifact is a documentation edit in disguise, and of all the figures that
edit moves, the one no guard owned was the date that names the run.** Phase 28's own work is a radius
experiment (`docs/phase_reports/phase-28-sixth-book.md`), but registering it as the 19th suite member
means the suite now re-writes
`benchmarks/performance/results/monte_carlo_speed.json` on every run, and that single producer pass
made five documents' present-tense sentences false at once: `README.md`, `docs/validation_matrix.md`,
three separate blocks of `docs/interview_defense.md`, `docs/reproducibility.md`, and the report's
timing table plus the sentence under it. Every one was caught, which is the mechanism working; what
the phase is about is the four things the mechanism did *not* cover.

(a) **The caption's run date had no owner.** `paper/technical_report.tex` tabulates the speed run and
its caption says "the run in `\src{...monte_carlo_speed.json}` dated 2026-09-29T08:58:31+00:00". That
timestamp is provenance: it is how a reader tells which of twenty-one measurements the table is. It is
also not a `<number> <noun>` claim, so Phase 27's inventory never looked at it, and
`test_documents_quote_the_performance_figures_the_artifact_actually_holds` compared the ratios and the
means and the z-scores while leaving the date behind — a table that re-freezes silently keeps
asserting it came from a run that is no longer on disk. The guard now carries `generated_at` as a
figure, the caption is required to state the artifact's own timestamp, and
`test_the_performance_guards_are_not_vacuous` plants `2000-01-01T00:00:00+00:00` — a date no run of
this repository has ever produced — and asserts the caption does not contain it. Declared as
`report-cites-a-run-date-the-artifact-does-not-carry` (45 → 46 plants) and run live first: the date in
the committed caption was replaced by the date the *previous* freeze carried, the guard named the
timestamp the artifact actually holds, and the file returned to its recorded SHA-256
(`7bb5733e29094ed6a6a48739b175a053751a1f17f0b55c9d5676acc0c99c9e1c`) before the guard went green
again. The generalised rule: ownership has to cover the fields that *identify* a measurement, not only
the ones it argues from. A second member of the same class turned up in this phase's own new guard:
its scan publishes the candidates the rule priced, and the rule stops at its first acceptance, so the
scan was one row and the "ascending ratio order" assertion had nothing to order. The artifact now also
publishes the 23-row ranking the rule sorted on -- which it always computed, since sorting requires
it -- and the guard re-derives that ranking from the module's own `ratio_of` and refuses a published
order that is not the one the rule produces. Two declared plants:
`report-cites-a-run-date-the-artifact-does-not-carry` and
`sixth-book-ranking-is-not-the-order-the-rule-sorts-in` (45 → 47 plants).

(b) **A band derived from git history cannot be green in the tree that creates its new edge, and two
clean runs of one script can move it twice.**
`test_the_documented_speedup_ranges_match_the_committed_history` requires the pinned `SPEEDUP_BANDS`
to equal the min/max over the artifact's *committed* revisions. A clean re-run measured `0.5656×`,
which made the pinned `0.51` upper edge wrong in both directions at once — too low for the documents,
still right for the history — so the band was widened to `0.57×` and six documents were re-synced to
`8.38×` / `0.566×`. The next clean re-run of the same script, four minutes later and also idle,
measured `8.877×` / `0.4597×`: the `0.57×` edge was wrong again, this time too high, and the
pure-Python edge moved to `8.88×` instead. Both readings are honest and only one of them can be
quoted, because the tree carries a single artifact rather than a sample; the one that is committed is
the one the documents state, and the other is recorded in `docs/reproducibility.md`, in
`docs/limitations.md` #77 and in this note. Two guards were therefore red in the exact tree being
committed — that one, and the manifest guard that refuses to hash a results directory the freeze has
not seen. The temptation was to make the history test also read the working tree. It was not taken,
because the claim being policed is "what this repository has published", and the working tree is not
published. Instead the sequence is recorded as it happened: docs and artifact committed together, band
verified green *on the committed tree*, manifest rebuilt from that commit and verified again. The
guard is unsatisfiable before its own commit by construction, and a phase that does not say so leaves
the next reader to conclude the gate is broken.

(c) **A contended re-run wrote a pair no band can hold, and restoring it was the right call — but the
bands had never said what they mean.** The first suite pass of this phase contended with a second copy
of itself and wrote `speedup_vs_pure_python = 4.007` and `speedup_vs_numpy = 0.3588`, below every edge
this repository has ever printed, and its whole run took 761.5 s against 367.9 s and 288.2 s for the
two clean passes that followed it. That artifact was restored from a pre-run copy rather than
committed, which was right, and left the bands silent about the thing a reader would most want to
know: `7.77×–8.88×` is the range of *committed* measurements from one machine, not a confidence
interval on the engine, and a reading outside it is evidence about the machine. Now stated in
`docs/limitations.md` #77 and `docs/reproducibility.md` with the numbers and the reason the file was
restored. The bands' own edges moved twice inside the phase as well, and the NumPy baseline ranges
from 110M to 46M paths/s across the twenty-one committed readings — the guard doing exactly the job it
was written for: a producer run obliged a documentation edit, twice.

(d) **A derived verdict whose denominator contains the observation it judges can never be wrong.** The
new member's first headline carried `published_ratio_span` over *all six* books and
`sixth_book_is_new_low_of_the_span` alongside it; because the sixth book's ratio was inside the span by
construction, the flag was false whatever the experiment found, and the note under it would have read
"the rule picked a book the published ratio range already covers" for any measurement at all. Split
into `published_ratio_span_of_the_five_prior_books`, `ratio_span_over_six_books`, and
`sixth_book_ratio_over_the_published_minimum` (0.0431, i.e. the new book's ratio is 4.3% of the
previous minimum), the flag now reads `true` and names the rule that decided it. The test is
`test_sixth_book_crossing_map.py::test_the_sixth_book_is_a_new_low_of_the_span_it_was_compared_against`,
and the question that finds this class before the code does is: *what run of this machinery would make
the flag false?* If none, it is decoration. Same discipline caught the note's rounding: the table
prints three decimals, so the guard compares `round(value, 3)`, and a raw-equality version failed on
`1.333` versus `1.3333333333333335` — the document was right and the check was wrong.

(f) **The sweep escaped a plant, and the escape was a sixth member of the same class.**
`readme-quotes-a-stale-speedup` re-keyed to the current point figure should have made
`test_documents_quote_the_performance_figures_the_artifact_actually_holds` red by writing `8.70×` where
the artifact measures `8.88×`. It reported `46/47 planted defects were rejected by their guard`: the
substitution landed, the bytes changed, and the guard stayed green. The reason is that this phase's own
measurement became the widest reading in the file's history, so the README prints `8.88×` twice — once as
the point figure the guard certifies and once as the band's upper edge, which the tamper does not touch.
A substring claim over a document that prints the same digits for two different reasons is satisfied by
the occurrence nobody meant. Fixed by making the claim a phrase rather than a digit
(`` `8.88×` in the artifact now in the tree ``), and the same context was added to the
`interview_defense.md` claim; the guard now fails on the tamper it just survived. This is the
`net`/`network` lesson from finding 59 applied to digits: windowing the cue is only useful if the cue is
the *sentence*, and the discovery mechanism was the sweep, not the reading — a green gate that cannot
fail is invisible from inside it.

(e) **Two dated records had to be corrected rather than edited.** `docs/release_notes_v1.5.0.md` and
`docs/release_notes_v1.7.0.md` are both in `RANGE_DOCUMENTS`, so the band guard reads them, and both
state `0.42×–0.51×` — true on their own dates, false now. Neither paragraph was rewritten; each note
gained a dated correction section (`Correction added 2026-10-08`, and a *third* correction for 1.7.0)
that states the moved band and says plainly why the sentence above it is left alone. This is finding
59's #87 recurring in a new place: the guard's membership list does not distinguish a claim about the
present from a record of the past, so either the dated record carries the current band or the guard
must stop reading it — and dropping it from `RANGE_DOCUMENTS` would hide exactly the class of staleness
the list exists to find.

## Addendum — Phase 29, a number the gate had already checked, in a sentence it never read (2026-10-09)

**61. A presence-only guard cannot see a superseded restatement, and the proof was in the file the
guard was green over.** `docs/reproducibility.md` line 72 annotated the reproduction command with
`# 481 tests here`, while line 110 of the same file said **494 pytest tests with the `oracles`
extra** and line 112 said the offline lane collects 425. Every gate passed. Each count guard compares
a *named spelling* with its producer, `481` matched none of the named spellings, and "the document
contains the right number somewhere" is a claim about presence, not about the absence of a wrong one.
The 481 entered with Phase 23's count sync and survived Phase 26 and Phase 28 -- two phases that
re-synced that very pair -- because the annotation was inside a fenced block no reader looked at. It was
found only by running the report's claim inventory over the two documents it had never read
(`README.md`, `docs/reproducibility.md`), which is Phase 28's §8 item 2 discharged.

Four things the extension settled rather than worked around.

(a) **A markdown citation has to be read through the registry, not through a path.** The findings table
in README keys its rows by member (`fifth_order_crossing_map`) and never prints the artifact path, so
`_cites_frozen_artifact_markdown` resolves the key through `scripts/run_benchmark_suite.py`'s own
members and requires the resolved artifact to be frozen. A pasted path would have made the rule vacuous
in the one place it matters: a row whose key no longer resolves now cites nothing, which is the
declared defect `readme-cites-a-suite-key-the-registry-dropped`. Relatedly, citing
`docs/limitations.md` does *not* excuse a count -- the freeze hashes evidence, not prose -- so the
register's size has to be owned by the guard that counts the file, as it is.

(b) **The extractor needed sentence sense before it needed more nouns.** Applied unchanged to markdown,
the report's rule produced two fake claims per file: `#77. Load moves the timings` (a cross-reference
followed by a sentence beginning with a policed noun) and `on 5 of 5. Two books sit at the grid edge`
(a list/sentence period read as part of the number). Both exclusions were added -- no `#` before the
number, no bare trailing period -- and verified to be inert on the report: 46 claims before, 46 after,
byte-identical classification. The direction matters: an inventory that invents claims trains the reader
to wave it through, and the point of the exercise was that a human had already waved through the real
one in that file.

(c) **One number in those documents had no producer in any environment.** `7 identity checks` appears in
both command annotations and, spelled, in the report; nothing compared any of them with what
`quantrisk validate` runs. The new owner executes the installed entry point in JSON mode -- resolved
beside the running interpreter, so it measures the build under test -- and requires each document to
state that count; a plant (`readme-quotes-an-identity-count-the-cli-does-not-run`) proves it fires. This
is finding 55 and 57's shape a third time, and it reached the two most-read files in the repository.

(d) **The count syncs disarmed four plants, as they now reliably do.** Re-keying `425 → 427`,
`494 → 496` and `88 → 89` broke the anchors of
`interview-doc-overcounts-the-offline-lane`, `report-counts-stale-python-tests`,
`report-quotes-a-count-the-offline-probe-refutes` and
`readme-undercounts-the-limitation-register`; the harness's anchor self-test named each one before it
could be counted as coverage, and each was re-keyed with its replacement still wrong. Finding 49,
fifth occurrence, inside the same phase that extended the mechanism.

(e) **The phase's own tooling damaged the guard file, and the lane is what caught it.** A comment
re-wrapping script applied to `tests/python/test_artifact_metadata.py` dropped a trailing newline and
then split inside words at 18 places (`...against this run's t.` / `otal: each belongs to`), producing
unparseable Python. Nothing was committed with it: the recovery was a snapshot, a restore of that one
file from `HEAD`, and a re-application of the phase's edits against unique anchors -- then a full-lane
run before the commit. The durable rule is the one already written down (a bulk text rewrite must
measure its numeric and structural delta against `HEAD`, and a green lane is not a substitute for
reading the diff), and the reason it held here is that the damaged file never reached a commit.

Register grew to 89 with #89, which records the scope that remains: `docs/interview_defense.md` and
`docs/validation_matrix.md` are still policed per figure rather than inventoried. Four declared plants
(47 → 51), 496 tests passing locally, and the freeze was not rebuilt because no producer re-ran --
`test_the_manifest_hashes_every_experiment_results_directory` and the evidence-integrity guards are
what make that statement checkable rather than optimistic.

## Addendum — Phase 30, the release's own numbers, and the one its note published from the wrong vantage (2026-10-09)

**62. The version string was the last figure in the tree with no producer, and a verification line in
this release's own published note was measured in the wrong environment.**

(a) **`1.8.0` was spelled seven times and compared once.** `pyproject.toml`, `CMakeLists.txt`,
`CITATION.cff` (its `version`, the nested `references[0].version`, and the release-notes URL), `uv.lock`,
`README.md`, `docs/interview_defense.md` and the compiled `quantrisk.version()` all state the version;
`tests/python/test_smoke.py::test_python_package_version_matches_pyproject` paired only the last with the
first. Nothing could have disagreed with a bump that forgot `CITATION.cff` -- and that file is uploaded as
a release asset, so the wrong version would be downloadable and citable while every gate stayed green.
`test_the_version_string_the_project_declares_is_one_number_not_four` reads all seven now, with a pattern
that must match at each site (a renamed field fails rather than vacates), and compares the citation's tag
URL with `v` + the version. It was falsified in the same breath it was written: plant
`\nversion: 1.8.0` → `\nversion: 1.9.9` gives `CITATION.cff states ['1.9.9', '1.8.0'] while the package is
1.8.0`, and restoring the file to sha `061f61aa7958…` returns it to green. The plant
`citation-declares-a-version-the-package-does-not` carries the newline in its anchor because the string
also occurs indented, inside `references`, and a bare anchor would occur twice -- finding 49's shape
anticipated rather than repeated.

(b) **A guard written to protect release snapshots protected one release.** The digest pairing test read
`RELEASE_NOTE = docs/release_notes_v1.7.0.md`, a constant, so the note the repository was writing *now* was
outside its own coverage: `v1.8.0`'s body, and every body after it, would have been uncitable without
consequence. Repointing the constant would have deferred the same defect by one release, so the guard now
iterates `docs/release_notes_v*.md` and keeps both properties it had: a snapshot cited by no note fails,
and a snapshot cited by several must satisfy each citation.

(c) **This phase's count syncs disarmed seven plant anchors -- finding 49's class, sixth occurrence, now
in the phase that has the rule written down most explicitly.** 497 → 498, 428 → 429, 89 → 90, 52 → 53
plants and `7{,}238{,}399` → `7{,}211{,}281` bytes broke
`report-counts-stale-python-tests`, `report-quotes-a-count-the-offline-probe-refutes`,
`report-counts-a-manifest-the-freeze-does-not-have`, `interview-doc-overcounts-the-offline-lane`,
`reproducibility-quotes-a-superseded-pytest-total`,
`docs-command-comment-counts-superseded-plants` and `readme-undercounts-the-limitation-register`. Two of
them (`…stale-python-tests`, `…offline-probe-refutes`) were already disarmed when this segment began -- by
the same phase's earlier regeneration, before any commit: `49dc015` carries `and 496 pytest tests…` and
`oracles installed, 427 collected…` in both the report and the plant list, in agreement, and the counts moved
to 497/428 then 498/429 with the tests this release added. The reason nobody saw it is that
`pytest tests/python/test_mutation_suite.py` reports **one** stale anchor per run, so a phase that fixes the
one it sees and re-runs can still be holding disarmed plants at the end. The durable form of the check is the
one-pass enumeration of every declared anchor against the file it names, recorded in
`docs/phase_reports/phase-30-v1.8.0.md` §4(c) -- including the `sys.modules` registration it needs, without
which loading the harness by path dies inside `dataclasses._is_type` instead of reporting anything useful.

(d) **A verification figure in the published release body was taken from the working tree, and the runner
disagrees with it.** `docs/release_notes_v1.8.0.md` states `ruff format --check .` → "164 files already
formatted". That is what the command printed on this laptop at gate time, and it is not what the same
command prints for the same commit anywhere else: on a `git archive v1.8.0` export it prints **165**, and
CI's `Format and static checks` job on `f181427` printed **165** (`2026-10-09T05:44:43Z`). The tracked tree
holds 82 `.py` files, so neither reading is a file census the reader can reproduce -- the count is this
Ruff version's walk of one environment, and the honest label for the release's own record is the runner's,
not the laptop's. The number is cosmetic; the mechanism is not. Every other line in that block is a tool's
output for the commit that carries it, and this one is a tool's output for a different machine. Corrected
by a dated block appended to the release body, tag and assets untouched, per the rule that an asset
published from a tag is not edited.

    **Amended 2026-10-25 by V2 P3.7: the paragraph above diagnosed the wrong variable, and the phase
    that found it did not re-adjudicate the historical reading.** The 164/165 pair is attributed there to
    "this Ruff version's walk of one environment". A walk of *this* repository's corpus is not
    environment-dependent in that way: `ruff format` takes `*.py`, `*.pyi` **and Markdown**, so the count
    is a census of prose as much as of code, and it also counts any file that is neither tracked nor
    ignored -- which is exactly the mechanism 62(e) describes two paragraphs later, the sweep's own probe
    directories. P3.7 could not reopen the 164/165 comparison: the two trees that produced it are gone,
    and an unreconstructable reading is not a refuted one. What it did was replace the restatement with an
    instrument. The collector's `formatter_census` now differences Ruff's own inclusion log against
    `git ls-files '*.py' '*.pyi' '*.md'` and names both directions -- a file walked that nothing tracks, a
    tracked file the walk stopped seeing -- and the ceiling `tracked_files_outside_the_formatter_corpus`
    carries the reading, so the next time two numbers disagree the corpus is the first thing checked rather
    than the last thing assumed. Measured here: 226 on both sides -- 107 `.py`, 8 `.pyi`, 111 `.md` -- with
    112 further paths in the log that are of none of those kinds. The falsification is
    `formatter-census-sees-a-page-no-commit-declares`, a `tree` plant that writes an untracked, un-ignored
    `experiments/_mutation_probe/page.md`, requires the census guard to reject its existence, then deletes it
    and requires green again: `1/1 planted defects were rejected by their guard.` Related: `REFACTOR_LEDGER.md`
    V2-05 keeps its own 91/62 reading as the record of the revision it was measured at, and
    finding 91's rule -- a transcribed *sentence* needs a producer too, not only a transcribed figure -- is
    what the two docstrings that quoted that reading now obey instead.

(e) **The sweep leaves an empty `experiments/_mutation_probe/` tree behind.** Both `tree`-kind plants
create files that did not exist before and `unlink()` them afterwards, but not the directories, so the
sweep that reported `53/53` with `git status` empty was empty *because git does not track empty
directories*. A later "how many files are in the tree" claim would silently include them. Recorded rather
than fixed here: the cleanup is two `rmdir`s in the harness, and the guard that would catch its absence is
the same file-census guard §8 of the phase report names.

(f) **`date-released` remains unowned by decision.** The guard could have compared it with the tag's commit
date, which exists only after the release -- the same window the report's nine-tag enumeration already
documents, and a second guard with that window would double the pre-tag reds without adding a reader who
could act on them. Registered as debt with the producer named, not quietly proxied.

## Addendum — Phase 31, the render that had no owner, and the guard shape that falsification ruled out (2026-10-09)

**63. A guard's input set has to include the surface the falsification harness can touch, or its red is
unreachable.** #90 was registered with a suggested design -- compare each file's last-touch commit and
require the PDF not to predate the tex. It is not buildable as this repository understands a guard, and the
reason is procedural rather than mathematical: every plant in `scripts/run_mutation_suite.py` edits a
working-tree file and restores it, while a history-keyed assertion reads only commits. Such a guard can be
written green, can be described as covering the defect, and can never be shown to fail by the mechanism
this project uses to show that. The shipped design keys on file digests in the tree, which the harness can
move, and it went red on a real drift within minutes of being written (item (d)).

(a) **The render reads more than its own source.** `paper/technical_report.tex` sets
`\graphicspath{{../}}` and names four `experiments/**/results/*.png` figures, and `references.bib`
contributes the bibliography -- so a suite re-run that redraws one figure makes the committed PDF stale
even when the tex is untouched. The input set is therefore parsed from the document by
`scripts/build_report.py` and re-derived by the guard, and cross-checked against an independent count of
the same `\includegraphics` statements, because a hand-maintained list would rot in exactly the way #90
describes. A bundle that parses down to the tex alone is a failure, not a smaller passing set.

(b) **Bytes were the wrong comparator and the measurement said so before the guard shipped.** Two builds
of one unchanged source produced `e72fcfc5…` then `ac7736aa…` (identical size, `1005768`), because pdfTeX
writes the creation date into the file. A byte-equality gate would reject an honest rebuild, which is the
class of error finding 54(a) records for `libm` last bits -- asserted equality where the environment is
supposed to vary. Extracted text is the stable property (`c5f09b1a…` from both builds), so the record binds
bytes and the re-render guard compares text.

(c) **The record is one author's word, and the control that proves the second guard is not decoration is a
forgery.** Editing the tex reddens both guards. The interesting case is a *self-consistent* tamper: with
the tex edited and the record's per-file digests and aggregate recomputed to match it -- which is what an
author who wanted to keep a stale PDF would do -- the binding guard stays green and
`test_rebuilding_the_report_from_the_committed_source_typesets_the_same_text` is the only thing that
notices. That is finding 55's shape reproduced on demand: a released PDF whose own metadata is
self-consistent and whose content no longer matches its source. Both states were measured, then the two
files were restored and their sha256 compared with the pre-experiment snapshots.

(d) **The guard caught this phase's own drift, which is the best evidence it is not a ceremony.** After it
was written, the phase synced the report's test counts 498 → 500 and 429 → 431 in the tex, and the next
lane failed with `paper/technical_report.tex hashes to 2603c97b0b02 while the record … says 3972934ef89d`.
The fix was the producer, not the assertion. A gate that goes red on its own author within one sitting is a
gate that is wired to the thing it claims to watch.

(e) **Anchors were keyed on stable symbols this time, and four still needed re-keying.** The three new
plants use `\section{Limitations}` and `"pdf_sha256": "` rather than a figure a release moves -- a plant
anchored on the record's current digest would disarm itself the first time anybody re-typesets the report.
The lesson was taken from finding 62(c), where seven anchors were disarmed by a count sync. Four of this
phase's anchors did still key on the pytest pair and were re-synced with it, and the one-pass enumeration
of all 56 declared anchors against their files is what shows the remainder sound.

(f) **Reading the runner's own log turned up a denominator the documents never named.** CI on `cbaeffd`
printed `428 passed, 7 skipped` where every document prints 431 for the oracle-free lane. Both are right
and neither says so: the probe reports what an oracle-free interpreter *collects* (431), pytest on the
runner counts the four oracle-gated modules as skipped *items* that never enter `collected`, so
`428 + 7 = 431 + 4 = 435`, and the three per-test skips are inside the 431. The reconciliation was only
visible from a run, and the same comparison independently proved the new environment-blind guard behaves as
designed -- `SKIPPED [1] tests/python/test_artifact_metadata.py:1821: latexmk is not installed, so the
report cannot be re-typeset here` -- because that line is also the difference between six skips at
`f181427` and seven here. Registered as `docs/limitations.md` #91, and the rehearsal sheet's command
annotation was relabelled from `# 431 Python tests` to `# 431 tests collected offline`, with the guard's
pattern and the plant's anchor moved in the same commit: the number was never wrong, the noun was.

(g) **What the closure does not reach, stated where a reader will meet it.** The runner cannot re-typeset,
so the text-level guard reports a skip on CI and the byte binding is the only freshness property CI checks;
a future phase that wants the stronger claim needs a TeX-bearing lane, and the skip is declared in the test
itself rather than left as silence. `docs/reproducibility.md` now says all of this in the present tense,
including that the earlier sentence "Nothing on the runner verifies that the committed PDF matches the
committed `.tex`" was true until this phase and is not now.

## Addendum — Phase 32, the list that polices a band, and the release date a citation never had (2026-10-11)

**64. A policed set maintained by hand is a claim about the corpus, and nothing was comparing it with
the corpus.** Phase 30 owned the version string in `CITATION.cff` and registered two debts it deliberately
did not take on: `date-released`, whose producer did not exist yet, and the completeness of
`RANGE_DOCUMENTS` -- the literal that names every document required to quote the committed speedup
bands. Both are closed here, and the second is the one that found defects.

(a) **The census, and what it found on its first measurement.** `RANGE_DOCUMENTS` had grown one entry per
release for eight releases, and each addition happened in the same commit as the note it named -- which is
the moment nobody checks the list. The new guard enumerates candidates from the tree (38 documents: the
README, the report, `docs/**.md` less two exempt families) and asks, of each, whether it prints a spread
sharing an edge with a policed band. Sixteen do. Two printed a band that appeared in no list at all
(`docs/project_scope.md`'s `0.42×`–`0.57×` inside the Phase 28 row of §9, and `docs/release_notes_v1.0.0.md`'s
`0.42×`–`0.48×`), and both turned out to be honest dated records rather than defects -- which is a result of
the guard, not an escape from it: they are now declared with the reason each is dated, and the declaration
has to stay load-bearing. Two more were already in the policed set and red on membership, because they speak
in the present tense about a range the history had widened: `paper/technical_report.tex` attributed
`7.77×`–`8.70×` to "thirteen committed re-freezings", and `docs/release_notes_v1.6.0.md` wrote that both
ratios "remain inside the pinned history range". Twenty-two committed readings span `7.77×`–`10.31×`. The
report is living prose and was corrected in place; the release note is a record of its own tag and received
a dated amendment.

(b) **A detector wide enough for a membership test is too wide for a census.** The old `_band_pairs` was
`(\d+\.\d+)[^\d\n]{1,16}?(\d+\.\d+)`: asked "is the pair 7.77-10.31 anywhere in this file?" it is reliable,
because a false neighbour must reproduce both edges. Asked "which files state a band?", the same shape
answers about any two decimals that sit near each other -- and a census that names documents is a claim
about which files state a band. Measured before the shape was fixed, it produced `8.378× / 0.5656×` as a
spread and `10.31× and 0.495×` as another: two readings of one run, and two numbers from one sentence.
The shape now requires a multiplication sign on both edges and a range mark between them, so the three
spellings the corpus really uses (`7.77×`–`10.31×`, `$7.77\times$--$10.31\times$`, "between … and …") all
read, and the neighbour pairs do not. What it still cannot see is stated in `docs/limitations.md` #92: a
band written without its unit -- the report's own "between $0.42$ and $0.51$" -- is invisible, which is why
rewriting that sentence was part of the fix rather than a stylistic choice.

(c) **The exemptions are tested against their own purpose.** A dated record that has been quietly brought
up to date prints only current bands, at which point its exemption covers nothing and the guard fails; a
family exempted wholesale (`docs/phase_reports/`, `docs/release_bodies/`) must still contain at least one
printer or the exemption is deleted. Both halves have a plant: `document-states-an-unowned-speedup-band`
puts a superseded band into a model card no guard has ever read, and
`dated-band-record-brought-up-to-date` rewrites `v1.4.0`'s stale edge to the current one.

(d) **`date-released` now has a producer, and it is not the commit's date.** `CITATION.cff` has shipped nine
times with a release date nothing could disagree with; Phase 30 left it alone because the only event that
produces it is the release, and by Phase 32 that event had happened nine times and every annotated tag
records when. The guard reads `git for-each-ref`'s *tagger* date, not the commit's author date -- the commit
date says when work was written, the tagger date says when it was released, and reading the wrong one would
certify a date the repository never released on. Two skips, both named: a clone with no tags (what CI looks
like at depth 1) has nothing to compare, and the current version's tag may legitimately not exist yet,
because the tag is cut from the commit that carries the guard. `citation-declares-a-release-date-the-tag-does-not-carry` is only decidable where tags exist, so the sweep runs on the full clone and says so in its comment.

(e) **Three plants, two counts, and one cascade that had already been learned.** The pytest pair moved
500 → 502 and 431 → 433 with the two new guards, four documents and five plant anchors moved with it, and
the register gained #92 -- which is also the entry that keeps this addendum honest about the half the phase
did not close: a band's percentage has no owner, because the rounded edges in `SPEEDUP_BANDS` give 32.7 %
and 21.4 % while the committed history gives 32.6 % and 20.8 %, and the arithmetic that is right needs
history a shallow clone does not have. The plant count in the rehearsal sheet's command annotation moved
56 → 59 in the same commit as the list, because `test_a_command_line_that_counts_plants_counts_the_declared_ones`
is exactly the guard that phase 21 wished it had had earlier.

## Addendum — Phase 33, the guard that only failed on one machine, and the percentage that had no denominator (2026-10-12)

**65. A check that cannot run where the release happens is a laptop note, not a gate.** Phase 32 shipped
`test_the_release_date_the_citation_declares_is_the_tag_that_cut_it` knowing it would skip on CI, and the
reason given was the environment: `actions/checkout` at depth 1 carries no tags and no history. That is
true of the *default*, not of the workflow, and nobody had asked whether the lane could afford the
difference. The pytest lane now fetches `fetch-depth: 0` with `fetch-tags: true`, which turns three guards
from always-skipping-on-the-runner into checked-on-the-runner: the report's release-tag enumeration, the
citation's `date-released`, and the speedup bands derived from every committed reading of the artifact.

(a) **Measured before and after, on the runner, from its log.** At `466e564` the lane printed
`429 passed, 8 skipped in 202.38s`, and three of those eight skips named the missing history. The probe
run `38198483490` on branch `ci-prove-full-history` printed `432 passed, 5 skipped in 149.42s` on the same
code: exactly the three guards moved from skip to pass, and the five remaining skips are the four
oracle-import module skips plus `latexmk is not installed`. The cost was the checkout step going from
1.29 s to 2.17 s for a 7.93 MiB pack over 180 commits, and the total job got *shorter* because the lane's
own wall time varies more than the fetch does.

(b) **Proven on a throwaway branch first, which is how the claim got its numbers.** `on: pull_request` and
`workflow_dispatch` are the only ways a non-main ref runs this workflow, so the branch was dispatched
rather than merged; the log was read, not the badge. The branch is kept as the ref that probe run was
dispatched against — deleting a branch is a shared-state action this repository does not take unasked —
and main now carries the same change.

(c) **The percentage needed a denominator chosen, not inherited.** #92's first half was that documents
print "(32.6% spread)" beside a policed band and nothing recomputes it. Recomputing requires picking the
formula, and over the same 22 committed readings `(max-min)/min` gives 32.572 and 20.778 -- which round to
the two printed figures -- while `(max-min)/max` gives 24.569 and 17.203 and `(max-min)/mean` gives 30.327
and 19.374. Two of the three are within a rounding of nothing, so a guard written without naming the
denominator would have policed an arithmetic the documents never chose. `docs/reproducibility.md` now
states the choice next to the figures, which is the same rule finding 22 and 24 recorded for ratios: a
number that can be formed several ways has to say which.

(d) **The living documents that quote it are compared as blocks.** `SPREAD_CLAIMS` pairs each document with
its own wording -- `` `7.77×`–`10.31×` against a pure Python loop (32.6% spread) `` in
`docs/reproducibility.md`, the LaTeX equivalent in the report, the collapsed one in `docs/limitations.md`,
the combined one in the `v1.8.0` note -- and the guard builds the string from the pinned band and the pinned
spread. A bare-number search would have been the weaker check Phase 29 found twice: `docs/limitations.md`
and `docs/reproducibility.md` each carry a living and a superseded figure in the same file, so presence of
the right spelling says nothing about the sentence that is speaking now.

(e) **Two plants, and one of them edits the guard itself.**
`living-document-quotes-a-superseded-spread` puts the old 11.9 % into the living sentence -- a true number
from the wrong revision, which is finding 55's mechanism exactly. The derivation guard's only reachable
defect is its own constant, so `pinned-spread-constant-disagrees-with-the-history` edits
`SPEEDUP_SPREADS` and runs that node; the harness restores by hash and refuses a dirty target, which is why
the drift is planted in the file that holds the pin rather than argued. `test_the_performance_guards_are_not_
vacuous` gained the same two-sided control in-memory, so the guards are shown to move when the sample moves
without needing a plant at all.

(f) **Changing a premise means finding every sentence that states it.** Six living passages in
`tests/python/test_artifact_metadata.py` and two in `docs/limitations.md` said the runner checks out at
depth 1; after the workflow change two of them were false in the present tense. The skip messages now name
the *clone* ("a clone fetched without tags carries none") instead of the machine, because a message that
names a specific CI configuration is a claim about infrastructure that will move again -- and two dated
records (`docs/release_notes_v1.4.0.md`, this file's finding 49 entry) quote the old wording verbatim, which
is left alone as what it was: a record of the revision it names.

(g) **The phase also manufactured a new instance of the gap it did not close.** The sentence added to
`docs/reproducibility.md` to name the denominator introduces 24.6 % and 30.3 %, and the inventory guard's
`<number> <countable noun>` matcher reads neither -- measured as zero claims from that sentence -- because
its noun list has no `%`, `spread`, `reading` or `re-freezing`. #92 was amended rather than deleted: the
arithmetic now has an owner, the vocabulary still does not.

## Addendum — Phase 33, a plant that restored the file but not the verdict (2026-10-12)

**66. A same-length edit and a same-second restore are invisible to CPython's cache key, so a clean tree
can be reported as unrestored.** The first sweep on the phase commit printed
`60/61 planted defects were rejected by their guard.` and named
`pinned-spread-constant-disagrees-with-the-history` with status `tree-did-not-recover`, while
`git status --porcelain` was empty. Both were true: the harness had written the file back correctly, and
the guard re-run afterwards still saw the mutation.

(a) **The mechanism, and why this plant was the one to meet it.** CPython validates a `.pyc` against the
source's *size and its mtime truncated to whole seconds*. The plant changes `32.6` to `99.9` — thirteen
characters either way — and the restore lands in the same second as the mutation, so the cache entry
written while the defect was in place remains "valid" for the restored file, and the re-run imports the
mutated constants out of `tests/python/__pycache__/test_artifact_metadata.cpython-312-pytest-9.1.1.pyc`
rather than the bytes on disk. The evidence is in the timestamps: the file on disk says
`SPEEDUP_SPREADS = {"python": 32.6, …}`, the cache beside it was written at 13:19 during the mutated run,
and deleting `__pycache__` makes the same node pass.

(b) **Why the status is the right one and the verdict was still wrong.** `decide()` reads the guard's exit
code, so a stale cache cannot manufacture `caught` — it manufactured the opposite, a false escape. A
harness that reports a clean tree as broken is a harness whose verdicts stop being usable, and the failure
was only visible because the sweep prints the whole table and the tree was checked afterwards.

(c) **The first fix was wrong, and the second sweep said so.** Redirecting the prefix *once per sweep*
left the verdict unchanged: `60/61` again, same plant, same `tree-did-not-recover`, clean tree — while
the same plant run alone printed `caught`. That difference located the window precisely: a plant's
mutated run and its restored re-run are two invocations of one sweep, so a prefix shared across the
sweep is shared across exactly the pair that must not see each other's bytecode. `next_environment()`
now allocates a fresh prefix per invocation. Removing `__pycache__` between steps would have been a
third wrong answer: it depends on doing it everywhere, and it throws away the caches that make an
ordinary test run fast.

(d) **The new guard carries its own negative control, because a fix that is only asserted is a fix that is
only claimed.** `test_a_restored_plant_cannot_be_read_back_from_a_stale_bytecode_cache` writes a module,
imports it so a cache exists, performs a same-length edit with the mtime pinned back to the recorded
second, and asserts in order that (i) an un-isolated re-run really does print the stale value — if that
fails, the test says so instead of passing vacuously — (ii) the harness's environment prints the fresh
one, and (iii) two *consecutive* environments differ, which is the property the wrong fix lacked. Item
(iii) is what the first sweep's second failure proves is necessary, and it is the assertion the first
version of the test did not have.

(e) **The residual is registered rather than argued away.** The isolation lives inside this harness; the
property belongs to CPython, so any other route that restores a same-length file within one second — a
hand restore from a backup, two processes editing the tree, a different tool's own plant step — can still
read stale bytecode. `docs/limitations.md` #93 records that boundary.

## Addendum — Phase 34, the settings a green job cannot testify about, and the plant that cannot point at its own file (2026-10-12)

**67. Phase 33 made a workflow setting load-bearing and left it unasserted.** Giving the pytest lane
`fetch-depth: 0` and tags turned three skipping guards into three checked ones; the same phase wrote the
limitation that nothing asserts the lane keeps them. That is the weaker position than it looks, because the
failure mode is not a red build: remove the setting and the guards *skip with a named reason*, the job prints
success, and the only witness that anything was checked is a line in a YAML file nobody reads.

(a) **The workflow is now read as structure by a guard.**
`test_the_ci_lane_that_runs_the_guards_fetches_what_they_read` parses `.github/workflows/ci.yml`, takes the
jobs whose steps run `pytest`, and requires the checkout before that step to carry `fetch-depth: 0` and
`fetch-tags: true`. Parsing rather than grepping is the point: the only other comparison against this file
matches one phrase about suite members with a regex, and a step can hide in a block sequence or a folded
scalar without hiding from a human. The guard also requires that *some* job runs pytest, so an empty
selection cannot report success.

(b) **`pyyaml` entered the `dev` group to make that possible**, the way `sympy` did in Phase 24 — a guard
that needs a parser has to have it in the environment every lane installs, not in a `--with` someone types
by hand. The same sentence in `docs/reproducibility.md` now names both, because that is where a reader learns
what `uv sync` provides.

(c) **The harness's own plumbing is policed by intercepting it.**
`test_every_subprocess_the_harness_runs_a_guard_in_is_bytecode_isolated` replaces `subprocess.run` with a
recorder, drives two guard steps through `Harness.pytest`, and asserts every recorded call carries
`PYTHONPYCACHEPREFIX` and that consecutive calls carry different prefixes. Phase 33's test proved the
environment builder works; this proves nothing bypasses it, which is the half a builder test cannot reach —
a later edit passing `None` would leave that one green.

(d) **And one plant turned out to be impossible, for a reason now written down.** The natural plant for (c)
anchors on the line in `Harness.uv` that passes the environment. The harness requires its anchor to occur
exactly once in the target file — that is finding 25's failure mode — and a plant whose anchor lives in the
file holding the plant list always sees two occurrences: the code and the plant's own string. So the case is
refused before it runs. Phase 34 demonstrated the guard red by hand instead (drop the argument, run the
node, read `a guard subprocess was spawned with no environment at all`, restore, pass) and registered
`docs/limitations.md` #94 saying what that leaves weak: a demonstration is not re-run by CI and can be
forgotten, while the structural fix — moving `MUTATIONS` into a data module the harness loads — would change
the file every future phase edits. The CI guard has no such problem and does have a declared plant,
`ci-lane-drops-the-history-its-guards-read`, which is what proves (a) reads the file instead of restating it.

## Addendum — Phase 35, two documents outside the inventory, and an extractor with five judgements in it (2026-10-13)

**68. `docs/limitations.md` #89 predicted the shape of what extending the inventory would find, and all
three cases arrived.** The rule that asks every `<number> <countable noun>` in a document to be owned,
cited or declared read three files. `docs/interview_defense.md` and `docs/validation_matrix.md` -- the
rehearsal sheet and the validation matrix, the two documents that restate the most producers -- were
policed per figure only, so a restatement was caught exactly when it happened to match a spelling a guard
already reads.

(a) **The stale twin was inside one file, six lines apart.** The sheet's prose said
`docs/limitations.md` has all 94 numbered entries while its own claim-provenance table said
`(84 entries)`. Both figures were in the same document, one policed by
`test_documents_that_count_the_limitations_agree_with_the_file` and the other by nothing, and the register
had passed 84 three phases earlier. The parenthetical spelling is now in that guard's per-file list, and a
plant (`sheet-provenance-cell-quotes-a-stale-register-count`) puts the 84 back to prove the comparison runs.

(b) **A quoted rate is owned by its phrase, not by its digits.** The sheet prints three current readings
and one superseded one in the same sentence: `39,040,079 paths/s in the C++ core versus 3,787,943 paths/s
in an equivalent pure-Python loop ... between the 21,130,162 paths/s a loaded desktop has shown`. The
existing owner compared the artifact's formatted values with the document as substrings, which certifies
that the digits appear somewhere, not that each belongs to the implementation named beside it -- and a
number shape like `\d[\d,]{5,} paths/s` would have handed ownership to the stale reading too. The guard now
also reads three `_RATE_PHRASES` (anchor-phrase patterns whose captured number must equal the artifact's
`paths_per_second_mean`), and the superseded rate is declared instead, with the reason naming it as history.

(c) **The sheet's opening sentence was false, and nothing could have noticed.** "22 questions in four
groups, reproduced here one for one and in order. Nothing added, nothing dropped." The brief's section asks
22 questions (25 bullets, three of which give an answer's shape rather than asking anything) and the sheet
carries 28 headings: six questions the project raised itself. So the count gained a producer --
`test_the_rehearsal_sheet_reproduces_the_question_set_it_cites` reads `PROJECT_SPEC.md`, requires the
group names and the first 22 titles to match in order, requires the Q labels to be consecutive, and refuses
an added title that repeats a briefed one -- and the clause was rewritten to say what is true. Measured
before writing: 22 briefed, 28 headings, the first 22 equal title for title.

(d) **And one restatement was the difference of two others.** "four oracle-gated modules collapse into four
skip records instead of the 69 cases they hold" states the collected pair as a subtraction; the guard that
owns that pair now checks the subtraction against the document's own headline figures, in both environments,
because the difference is 69 whether the run has the oracles or not.

**69. The inventory's extractor had five judgements built into it and no reader.** Phase 27 wrote the
`<number> <noun>` rule, Phase 29 added two exclusions and a comment explaining them, and this phase widened
the noun list -- `spread`, `runs`, `reading`, `re-freezing`, `path` -- and allowed a `%` between a number and
its noun, which is the shape #92 recorded as invisible (`32.6% spread`). Widening made the exclusions
load-bearing rather than cosmetic: with `oracles` in the list and `%` allowed, the matrix's `cvxpy 1.9.3 are
oracles` became a claim about 9.3 oracles, and `quintic factor 1.000, quartic radius` a claim about 000
radii.

(a) **Three exclusions, each measured on this repository's own text before it was written.** A number that
begins inside a longer dotted token is a slice of it (measured: the exclusion removes exactly those two
claims across seven documents and no other); a number that closes a namespace name is a label, not a
quantity (measured: `Phase` fires four times, and `Finding`, `Limitation`, `Section`, `Figure`, `Table` and
bare `Q` fire zero times, so only `Phase` is in the list); and `runs` is a countable noun while `run` is a
verb in this repository's command blocks (measured: the singular's only hit in the corpus is
`200000 uv run`).

(b) **The widened rule retired one declaration, and the guard said so.** `pinned in the Phase 2 test
files` had been exempted as "names files by phase rather than counting them"; once the label rule refused
the claim outright, the exemption covered nothing and the report's decorative-anchor assertion reported it.
Deleting it is the proof that the exemption list is coupled to the extractor rather than accreted around it.

(c) **`test_the_claim_extractor_reads_percentages_and_refuses_labels` reads all five judgements**, each
twice: the shipped rule must refuse a claim the looser reconstruction finds, and must keep the claims it is
supposed to see. Two of the three exclusions also carry a declared plant
(`extractor-accepts-a-phase-label-as-a-countable-claim`,
`extractor-slices-a-number-out-of-a-dotted-token`), because a filter that is only tested by re-running the
filter's own logic in the same file would pass on a vacuous loop.

(d) **What the rule still cannot see is registered, not assumed away.** Its pattern is numeric, so a count
written in words is invisible: a probe with the repository's own `SPELLED_NUMBERS` table finds 112 phrases
of the shape across the five inventoried documents -- including `twenty-two committed re-freezings`, the
instance #92 registered and this phase did not close, because the first run of a spelled detector classifies
sentence-openers and idioms as work. `docs/limitations.md` #95 carries that, and the symmetric cost of the
exclusions: a label rule keyed on surrounding text can hide a claim as easily as excuse one.

**70. The sweep's escape was not a bad plant; it was a guard that had stopped reading the sentence it
polices.** `67/68 planted defects were rejected` on the first run of Phase 35's list, and the one that came
back `guard-stayed-green` was `sheet-states-a-case-gap-the-collected-pair-does-not-give`: the plant put a 70
where the sheet says `instead of the 69 cases they hold`, and the guard that compares that figure with the
document's own pair of collected totals passed. Both readings were true. The file wraps the sentence as
`... the 69 cases they` / `hold ...`; the guard's pattern was written with a literal space, so it found only
the *other* occurrence -- two pages later, `rather than the 69 cases they hold` -- compared it with the
headline pair, agreed, and reported green. The claim inventory meanwhile reads a whitespace-folded view of
every document, so it had marked the wrapped span `owned` by a comparison that could not see it.

(a) **The escape generalised into a second, older finding.** Checking every owned pattern for the same blind
spot turned up `(\d+) tests under CTest` in `docs/reproducibility.md`: the file states its C++ total twice,
Phase 27 recorded the second spelling precisely because only the first was compared, and a later edit had
moved a line break inside it -- so the pattern had matched nothing since, while the guard stayed green because
it asserted only that *some* of its patterns matched the file. Measured after the fix: the wrapped spelling
mutated to 199 reddens `test_documents_that_count_the_cpp_tests_agree_with_the_build`, which it did not do
before.

(b) **The fix is a reading convention, not two patches.** `_folded_document()` now gives the four
prose-counting guards -- Python test totals, CTest entries, Catch2 assertions, the limitation register -- the
same folded text the inventory reads, and the CTest guard reports a listed spelling that matches nothing
instead of passing over it. That makes the inventory's `owned` label mean what it says: a span is owned by a
comparison that can reach it.

(c) **And the boundary is registered rather than smeared over.** Other guards still search documents as
written -- `PROSE_FIGURES` by substring, the band census by shape, the analysis-note figure guard by note --
and folding those changes what they can match, so each needs its own before/after measurement.
`docs/limitations.md` #96 carries that, with the two instances this finding turned up as the evidence that
the class is real rather than theoretical.

## Addendum — Phase 36, a band that needed no unit to be a band, and the exemptions that stopped being directories (2026-10-13)

**71. The census's shape was the census's limit, and the corpus had already said so.**
`test_every_document_that_prints_a_speedup_band_is_policed_or_declared_dated` decided which documents
state a speedup spread by asking `_band_pairs`, and `_band_pairs` required a multiplication sign on *both*
edges. The guard's own docstring named the consequence: a document writing `7.77–8.70` is not a printer,
so it is neither policed nor declared nor reported -- it simply is not there. Two things were true at once
about that gap: no living document used the spelling, and the exemption that hid the dated records was a
path prefix, so the two blind spots were the same blind spot seen from different sides.

(a) **The widening was bounded by a counter-example the repository owns.** The first version allowed any
mark between two decimals, and it immediately produced `(10.31, 0.495)` from
`10.31× and 0.495×` -- two readings of one run, not a spread. That is not a new worry: the same pairing is
recorded in this file as what an earlier gap-wide detector got wrong, together with `8.378× / 0.5656×`. So
the two loose shapes require a gap holding nothing but quotation, spacing and one mark (`7.77–10.31`,
`` `0.42`–`0.51` ``) or a lead word (`between 0.42 and 0.51`), and neither admits a unit into the gap.

(b) **Measured before it was written, because a detector's blast radius is the question.** Over the tree's
81 documents the united shape finds 68 decimal pairs and the two loose shapes find 52 more; three of the 52
share an edge with a policed band, and all three are quoted by `docs/phase_reports/phase-36-…md` -- the report
of the phase that wrote the rule, which the census then reported as a document stating a spread nothing owned.
It was declared with a reason rather than reworded. Everything else the widening does is latent, so it ships
with a plant as well as a declaration (`unlisted-document-states-a-band-without-its-unit`: an unlisted
document printing `7.77–8.70`, a defect the old shape could not see at all). The deferred cost is stated in
the same place: `(0.05, 0.15)` and `(1.07, 1.22)` sit unclaimed in dated records today, and would read as band
claims the day a radius edge joins `SPEEDUP_BANDS`.

(c) **The nine exempt files are now nine names.** `docs/phase_reports/` (6 printers of 36) and
`docs/release_bodies/` (3 of 6) stopped being directories and became entries with reasons, each of which the
census holds to a property: a superseded record must still print a pair that is not today's band, or it joins
the policed set. Two of the nine print *only* the current band, because the release they record is the one
that produced it, so they sit in a third list whose exemption is self-terminating: the guard requires them to
keep printing today's band, and the first re-freeze that widens it moves them to the superseded list -- which
is precisely how the two `v1.7.0` body drafts got there. A plant
(`record-of-todays-band-quietly-states-a-superseded-one`) rewrites one of them to a stale spread to show the
status is checked rather than assumed.

## Addendum — Phase 37, a tool that was only real because a conversation remembered it, and the reader that must not be folded (2026-10-13)

**72. `build/rewrap_docstrings.py` had done four phases of work from a directory git does not see.**
The promoted tool is at `scripts/rewrap_docstrings.py` now, and `tests/python/test_rewrap_docstrings.py`
holds the two properties that make it worth running: a rewrite that loses a word is refused and nothing is
written, and the width comes from `pyproject.toml` rather than from a second copy of the number. The reason
to insist on the second is that the first version of the script carried `WIDTH = 100`, which is a fact about
the gate -- and the copy of a fact is what goes stale here, in a repository that has spent thirty-seven
phases on copies of facts going stale.

(a) **A refusal has to be tested by attempting it.** The tests hand the tool a rewrite that deletes three
words from a docstring and require exit 1 with the file untouched, then hand it a real over-long docstring and
require the words, the code literals and the whitespace-folded parse to all survive. A proof that only ever
prints `whitespace-only` has shown nothing; the two cases together are what show it can say either thing.

(b) **Two plants, both on the tool itself.**
`rewrap-tool-accepts-the-rewrite-it-exists-to-refuse` inverts the parse comparison -- which reddens on the
honest rewrite as well as on the lossy one, so a proof that has been turned around cannot pass either
direction -- and `rewrap-tool-hardcodes-a-wider-line` adds 20 to the configured width, the change that keeps
the tool's own report tidy (`lines still longer than 120: []`) while the files it writes break the gate.
Plant count 70 → 72.

**73. #96's folding question was answered per reader, with a measurement each way, and one reader was left
alone on purpose.** Six more prose-counting readers now go through `_folded_document()` -- chapter counts,
the suite-member counts with README's per-kind breakdown and the reproducibility note's skippable count, the
identity-check counts, the report's own performance templates, and the three rate phrases -- and each was
switched only after its raw and folded match counts were compared pattern by pattern and found equal, which is
what #96 asked for instead of a sweep-wide substitution.

(a) **The band census is not folded, and the reason is a number.** Folding all 81 census documents adds the
pair `(10.7, 7.4)` in `paper/technical_report.tex`: two unrelated values at the ends of adjacent lines, made
adjacent by the fold. The united shape forbids a newline inside its gap precisely so that a band must be one
statement, so line structure is load-bearing there and the reader says so in its comment rather than being
made consistent with the others.

(b) **And a guard that reads source files is out of scope for a rule about prose.** The analysis-note ratchet
searches test sources for a note's filename; folding a Python file would neither help nor be harmless. The
per-token figure checks are the same story from the other side: a token contains no space, so a wrap cannot
split it and folding changes nothing -- recorded so the next phase does not re-derive the boundary.

## Addendum — Phase 38, a count written in words, and the three things it was hiding (2026-10-14)

**74. The front page had enumerated four rows under a sentence saying three, for 25 phases.**
`README.md` introduced its weakest-validation discussion with "Three rows in the full matrix are the ones
to interrogate"; the paragraph then named the Heston comparison, the bootstrap interval coverage, row 13
and the stress-map bound. Phase 11 wrote the sentence over three of them and Phase 12 appended the fourth
without touching the count, which `git log -S "the other kind of"` dates exactly. Nothing could see it:
every count guard and the claim inventory match a *numeric* token, and this number is a word -- #95's
first clause, stated as a cost and now demonstrated as a defect.

(a) **What closed it.** The extractor's number group is generated from `SPELLED_NUMBERS`, the table
`_as_int()` has resolved words through since Phase 22, and the widening is switched on per document
(`_SPELLED_DOCUMENTS`) because the register's own measurement said 109 claims across five documents -- a
diff nobody can review at once. The 28 in `README.md` and `docs/reproducibility.md` are classified: 15
owned, 9 cited, 2 declared.

(b) **And the count is now produced, not retyped.** The new guard
`test_documents_that_count_their_own_enumerations_agree_with_their_lists` counts the items under each
enumeration -- the bullets the rows live in, the bullets under "three entries matter more than the rest",
and the artifact paths the timing paragraph names -- and compares them with the spelled number above, with
the two restatements in the front page's evidence section read against the same derivation rather than
against each other.

**75. A citation can name an existing row and still point at the wrong one.** The same paragraph said
"Row 14 is the other kind of weakness: the bound on the stress map's truncation error is
`validated (L1 only)`". Row 14 is the third-and-fourth spot sensitivities and is validated with a caveat;
the bound is row 15, whose status cell does say `validated (L1 only)`. The prose quoted the right status
and the wrong label, so no malformed-citation check would have flagged it -- the matrix's own
`row (\d+)` rule only asks whether a cited number exists. Registered as #99 with the parse that would
close it.

**76. "Quietly skipping four members" was wrong in the commit that first wrote it.** The front page's
argument for `--require-all` named four benchmark members as the population that would skip silently; the
registry in the same revision, `216839c`, declared five with a `requires` clause and today declares six.
The number was spelled, so the inventory never listed it and no owner compared it. It is now compared
with the registry's own `requires` count, in the guard that already resolves `six of the nineteen members`
from the same field.

**77. A comment claimed the rule's alternation order was load-bearing; measuring it showed it was not,
and the plant written from the comment would not have fired.** The spelled alternatives are offered
longest-first, and the comment said this was needed so `twenty-two committed files` is not read as two.
Rebuilding the rule shortest-first still reads `twenty-two`, because the tail requires whitespace after
the numeral, so the short branch cannot complete and backtracking reaches the long one -- which means the
plant designed to prove the ordering would have been recorded as a defect that no guard catches, and the
sweep would have reported it as an escape of a non-defect. The claim was rewritten to what measurement
supports: the generation from the table is what matters, because dropping one key really does turn
`twenty-two committed files` into a claim about two of them. The self-test now asserts exactly that,
comparing the shipped rule with a hand-narrowed one on the corpus's own sentence.

**78. A guard's premise was inherited from the caller's environment rather than forced.**
`test_a_restored_plant_cannot_be_read_back_from_a_stale_bytecode_cache` reproduces CPython's stale-cache
defect by running an import, editing the module to the same length in the same second, and re-running.
The control run strips `PYTHONPYCACHEPREFIX` from its environment; the *first* run did not, so exporting
the variable -- the very one the harness exists to isolate -- put the first bytecode outside the place the
control looked, the control compiled fresh, and the test reddened on a clean tree with a message blaming
the fixture. Both runs now take the same environment, the premise is asserted where it is established,
and the assertion was shown to fire by sending the first run's cache away on purpose.

## Addendum — Phase 39, the wall that moved with the list, and a count that spoke in the wrong tense (2026-10-14)

**79. `MUTATIONS` and its interpreter shared a file, so the one guard whose defect is in the
interpreter could not be planted at all.** The harness requires an anchor to occur exactly once in its
target. A plant naming a line of `scripts/run_mutation_suite.py` therefore put a second copy of that
line in the same file -- the entry's own `anchor=` literal -- so the count was always two, the case was
refused before it ran, and
`test_every_subprocess_the_harness_runs_a_guard_in_is_bytecode_isolated` could only be shown red by
editing the file, running the node by hand, reading the assertion, and restoring it. Phase 34 recorded
that demonstration as #94; a demonstration is not re-run when the plumbing next changes, which is
exactly the failure the harness exists to prevent for everyone else's guards.

(a) **The fix is a file boundary, and the phase asserts the boundary rather than trusting it.** The list
   and the `Mutation` type moved to `scripts/mutation_plants.py`, loaded by path (`scripts/` is not a
   package, so the harness loads it the way the self-test loads the harness). The new guard
   `test_the_plant_list_lives_where_a_plant_can_reach_the_harness` proves the list is defined in the data
   module, proves no part of it crept back into the interpreter, and proves the plant that needed the
   move has exactly one anchor there. `harness-spawns-a-guard-subprocess-without-a-bytecode-prefix` is
   that plant: its anchor is the single call site in `Harness.uv`, its replacement drops the isolation
   argument, and its guard is the check Phase 34 could only demonstrate.

(b) **The wall moved with the list, and that is stated rather than fixed.** A plant still cannot anchor
   on a line of the file holding the plant list -- now `scripts/mutation_plants.py`. What that leaves
   unplantable is a defect *in the list data*: a blank claim, a duplicated identifier, an entry whose
   guard node does not exist. Each of those is a structural property the self-test reads off the loaded
   objects, not an effect a tree edit can produce, so the residual boundary is #94(a) rather than a gap
   in coverage.

(c) **Cascading the plant count surfaced a wrong-tense claim in living prose.** The rehearsal sheet's
   Q24 said "Nineteen are declared", in the present, of a list that has since grown to 77; the sentence
   sits two lines above a quotation of `19/19` from the revision it actually describes. It now names its
   revision, and points at the sweep annotation as the living figure, which a guard compares with the
   declared list. Note the shape: the count was spelled ("Nineteen"), which is #95's remaining group --
   the sheet carries 14 spelled claims and is the next document in that rollout.

## Addendum — Phase 40, two exemptions that were paying for phantoms, and a control that caught its own bug (2026-10-14)

**80. The register's `Level-1 identities` and the matrix's `relative, best of` were declared because the
extractor invented those claims, not because the documents stated them.** #100 recorded that the number's
lookbehind excludes letters, digits, `#` and `.` but not a hyphen, so `Level-1 identities` is read as one
identity and `best of 0.2 %-1 % steps` as one step. Each phantom had been given a permanent exemption -- an
anchor in the declared list with a reason that was true of the *text* and false of the *claim*. Excluding
the hyphen removed the claims, and both exemptions then failed the decorative check that asks whether an
anchor excuses anything: the lists are policed for staleness and for exemptions that stop doing work, which
is the first time that check has caught an entry whose whole purpose was a phantom.

(a) **The fix was measured in both directions before it was made, and the direction that mattered was not
the one expected.** Removing the phantoms was easy to show; the risk is the claim nobody notices being
lost, so the loosened rule was run over all six inventoried texts and every hyphen-preceded match
enumerated: three occurrences of two texts under the digit rule, three more under the spelled rule where
it is not yet enabled, and no real claim after a hyphen anywhere. Property 6 of the extractor self-test now
carries those names, so the exclusion cannot be narrowed back without a red.

(b) **The phase's own control found a bug in the control.** The first implementation loosened the exclusion
by string-replacing `-` inside the assembled character class, which also deleted the dash of the `A-Z`
range and built a rule that matched things no document contains -- six phantoms, including a `2 cases`
that is in no sentence in the corpus. It was the assertion written as a *named set* rather than as a
count that made this visible: `2` is not one of the texts #100 measured, so the reconstruction failed
loudly instead of quietly widening the expectation. Property 3, which had used the same replace-the-literal
trick since Phase 35, was safe only because `.` is not load-bearing inside `A-Z` -- a coincidence about
punctuation, not a property of the method, and the helper now slices the trailing dash instead.

## Addendum — Phase 40 record, the gate table contradicted itself across the two vantages (2026-10-15)

**81. The Phase 40 §5 row for `ruff format --check .` reported `181 files already formatted` on a tree
that formats as 182, and the CI row of the same table reported 182.** The walk is not a Python-only
census: the pinned ruff's own `file_resolver.include` carries `*.md` beside `*.py`/`*.pyi`/`*.ipynb`, and
measured on the `99c69bb` export the included set is 88 markdown documents, 86 `.py` and 8 `.pyi` -- 182
files, where `git ls-files '*.py' '*.pyi'` counts 94. The row had been taken during the gate sequence,
*before* the phase's own report existed, so the file that carries the number is one of the files the
number counts. The two vantages agree on the commit; the disagreement was between the commit and the
working tree at the moment the gate was launched.

(a) **The catch was reading the runner's log instead of quoting the local number.** Had this phase's CI
row been written from the badge, or from the earlier local run, the table would have carried one wrong
figure and no disagreement to notice. The rule this phase re-confirms: a §5 row is a measurement of the
revision the report names, so it is re-run on that revision (here `git archive 99c69bb` into a scratch
directory) rather than inherited from the working tree the phase happened to be sitting in.

(b) **A prose-last release order moves a lint denominator, and nothing said so.** `CONTRIBUTING.md` §4
puts the document sync last among regenerations, which is right for the evidence and wrong for the
format lane: the reports and release bodies that step adds are files the lane counts. Measured across
three revisions -- `d1306a4` 178, `bf656a9` 181, `99c69bb` 182 -- the walk has never been stable for two
phases running, and every earlier report that recorded it is recording the tree at its own launch. The
correction is appended with its date rather than written over, and the row now names both the number and
where it came from.

## Addendum — Phase 41, a producer that counted itself, and the first measured precision of the spelled rule (2026-10-15)

**82. The guard written to own `one test re-executes the published benchmark script` first reported two
such tests, and the second one was the guard.** The producer it needed was a count over
`tests/python/*.py`, and the obvious predicate -- the file's text contains the flag `--quick` -- matched
the searching file's own source, because a guard that names what it looks for writes it down. The sheet's
claim was therefore refuted by a string literal in a comment, in the file that was doing the refuting,
and the failure looked like prose having gone stale.

(a) The predicate is now the *spawn shape*: a line carrying both the interpreter and the flag. That is
also what makes the claim mean something -- the sentence says a test re-executes a script in a
subprocess, and a file that merely mentions the flag does not. Measured on the current tree exactly one
module matches, and the plant `sheet-counts-two-tests-re-executing-the-benchmark-script` rewrites the
sentence to two so the comparison, not the presence check, is what reddens. The same trap is what #94
was about (a plant whose anchor is a line of the harness), reached from the other side: not a mutation
list that reads its own file, but a count that reads the directory it lives in.

(b) **The spelled rule's precision got its first measurement, and it is not one.** Of the rehearsal
sheet's 14 spelled-only claims -- the first prose-heavy document opted into `_SPELLED_DOCUMENTS` -- 9
have a producer in this tree and 5 do not, and the five are not one shape: a count of *families* where
the core declares three functions (`the two tests specified here`), a count of rejected designs
(`Two versions of the radius definition were wrong`), a property of one `ctest -R` run, a sign-symmetric
pair quoted beside a column count that is owned elsewhere, and a matrix row repeating the sheet's own
answer. The digit rule never had this problem at this rate: `2 tests` is always a count. One candidate
fix was measured and rejected -- requiring a determiner before the numeral, since the narrative uses
mostly lack it -- but `The two cases I would be pushed on` and `the two tests specified here` are both
determiner-led and both real claims, so the rule would have excused two of the nine owners. What is
recorded here is the ratio, because the two groups still closed (`docs/validation_matrix.md`'s 21 and
the report's 45) will be judged by the same hand, and a reader is entitled to know that in the one
prose document measured so far, a spelled count is a quantity about two times in three.

## Addendum — Phase 42, the first false spelled claim, and its denominator came from the wrong side (2026-10-15)

**83. `docs/validation_matrix.md` row 21 said "the five fields reached by difference routes" where the
module it cites defines six.** This is the first spelled count the widened inventory found *wrong* rather
than merely unowned: Phase 38 found stale spelled counts in README, Phase 40 found phantoms the rule
itself manufactured, and this is a claim that was simply false and had no reader. Nothing caught it in
five phases because there is no digit twin -- nowhere in the corpus does a `6 fields` sentence exist -- so
the only instrument that could see the number at all was the spelled rule, and the spelled rule was not yet
reading that document.

(a) **The number was not a random error; it was the other quantity in the same relation.** The fifth-order
module enumerates six fields, and its difference routes read five distinct fourth-order partials
(`_spot_fourth` plus four mixed). A writer holding both facts in one sentence attached the smaller to the
noun in front of it. The corrected prose states both, and the guard that owns them counts each from the
structure: `len(FIELDS)` from the derivation script's own literal, and the parents from the route table's
call arguments.

(b) **The producers are read with `ast`, and that was forced by finding 82.** A substring count of
`"--quick"` had already made a guard count its own source one phase earlier; a substring count of a
Python literal would do the same here, and worse quietly, because the pattern's own text contains the
brackets. `_literal_list` and `_part_b_grid` therefore parse the module and ask for an assignment to the
name, which also means an annotated assignment (`PARENTS: tuple[...] = ...`) is found where a text search
would have had to guess the shape. The first version asked for `ast.Assign` only and reported that
`PARENTS` was not a literal at all -- a false statement about a file that had not changed, caught by
running the guard rather than by reading the diff.

## Addendum — Phase 43, three false counts in the last document the rollout reached (2026-10-15)

**84. Widening the spelled reader to `paper/technical_report.tex` found three living claims that were
not merely unsupervised but false, and the report had carried all three through seven phases of green
gates.** The fixture sentence said `Thirteen committed fixtures` where `data/fixtures` holds sixteen
payloads; the artifact index said `ten report files covering phases 1 to 9` where the directory holds
forty-three; and the suite-growth sentence said `grown by six members since` from a quoted twelve, while
the registry carries nineteen. Phase 42 found one false claim in the matrix; the report, being the
oldest and largest prose surface, held three.

(a) **The growth claim is owned as a relation, not a number.** Both spelled counts come out of the same
sentence, and the guard requires the second to equal the registry's size minus the first -- so the
sentence survives every future suite member, and neither the twelve nor the seven is ever retyped. This
is the shape the register has been asking for since #92: a sentence that states a derivation should be
checked as one, not as two constants that happen to agree today.

(b) **One of the three could not be owned spelled.** `forty-three` is past the numeral table's ceiling
(#97), so an owned spelled count would have failed as a `KeyError` rather than a disagreement; the
report-file count is written in digits instead, and its owner reads the directory. The ceiling is now
load-bearing in a place nobody planned: the first prose count above twenty-six forces either a table
extension or a digits fallback, and this phase took the fallback.

(c) **The index's remaining counts are invisible to the rule for a different reason.** `eight cards`
(names a noun the list does not carry) and `55-entry register` (hyphenated, refused by design since
#100) sit in the same artifact index as the fixed count. #102's recall half already records the noun
gap; what is new here is where it matters -- an index is exactly the document whose job is to count
things, so its unlisted nouns are the likeliest place for the next stale number to live.

## Addendum — Phase 45, a credit that policed nothing, and the check that could not see it (2026-10-15)

**85. `_MARKDOWN_OWNED` carried an entry whose pattern no guard searches with, and the verbatim check
that was supposed to prevent exactly that had passed it since the entry was written.** The check was
`pattern in holder_source`: is the pattern's text somewhere in the named holder's file? But the owned
tables live in the holder's file -- every entry's holder is `tests/python/test_artifact_metadata.py` or a
sibling tests file that holds no table -- so for the table's own file the check was satisfied by the
table itself. An invented pattern was indistinguishable from a transcribed one, which is the failure
mode the table's founding comment explicitly claimed could not happen ("an owner invented here fails the
verbatim check above rather than passing quietly").

(a) **Measuring before the change found eight bad credits out of 84, of two kinds.** Four named the wrong
reader: the three committed-reading spellings and the offline-collection pattern were credited to guards
that never search with them (Phase 41 put the real readers in a sibling function and credited the
sibling's name -- the author's own entry, wrong from the commit that wrote it). One --
`(\d+) benchmark-suite members executed` -- was searched by no guard anywhere; it matched prose in the
rehearsal sheet, so even the dead-pattern check stayed green, and nothing in the tree compared its number
with the registry. The syntax check now refuses both kinds: it resolves the named function in the named
holder, walks that function's body plus the same-file helpers it calls plus the module-level structures
the body reads, and demands the pattern be a string constant of one of those.

(b) **The fix made one honest credit honest by construction.** The sheet's `19/19 benchmark-suite members
executed` is now searched by the registry guard itself, both slash halves compared with the registry's
size -- so the claim the invented entry gestured at is a checked claim, and the entry's pattern is the
literal its owner searches with. The derivation entries needed the check to follow calls: their patterns
live in `_quoted_identity_floor`, a helper the named guard calls, and the closure over same-file callees
is what keeps those credits real without inlining the helper's body.

(c) **The plants are two-sided against the old check, not just red.** Pointing an entry at a
non-existent guard name leaves every old check green -- the pattern is still in the file -- and reddens
only the syntax check; moving a search away from its pattern leaves the dead-pattern check green and
reddens only the syntax check. A third plant cuts the helper's literal away in the fifth-order suite's
own file, proving the call closure is what carries that credit. All three would have passed every gate
before this phase; that is the size of the hole.

## Addendum — Phase 45 record, a plant that named a reader which never reads it (2026-10-16)

**86. A falsification plant's `guard` field is a hand-typed string, and the registry has no way to ask
whether the named guard is the one that reads the line the plant mutates.** The helper-closure plant cut
`_quoted_identity_floor`'s literal `\(([0-9.]+)e-(\d+) worst relative over (\d+) markets` out of
`tests/python/test_fifth_order_partials.py`, and its `guard` field named
`test_every_countable_claim_in_the_report_is_owned_or_declared`. That guard does read the pattern --
through `_pattern_is_owned_by` -- but not this pattern: `worst relative over` is a `_MARKDOWN_OWNED` key,
policed by `test_every_countable_claim_in_the_readme_and_reproducibility_is_owned_or_declared`. The
reader was never asked, so the first sweep stopped at `104/105` with the plant at `guard-stayed-green`,
and the mutation's only effect was on the tree the harness restored afterwards.

(a) **The status was honest; the naming was not.** `guard-stayed-green` is the harness reporting that the
guard it was told to run did not object, which is exactly what happened and is not a bug in the harness.
Re-pointing the field at the documents' inventory guard turns the same mutation into a red, and the sweep
then reads `105/105`. Nothing else about the plant changed: the anchor, the replacement, the holder file
and the claim are all as written in Phase 45.

(b) **This is the second occurrence, which is the finding.** Phase 41's record carries the same sentence
about a staged-rollout plant whose `guard` still named the markdown inventory guard after its anchor moved
into the report guard -- the mirror image of the same mistake. A lesson that recurs within four phases was
never in the instrument: no check before the sweep compares a plant's named reader with the guard that
actually loads the line it mutates, so the discovery costs a full sweep and lands at the end of the run
rather than at registration time.

(c) **What is and is not claimed here.** The plant set as shipped is sound -- all 105 are caught on
`caddda9`, and the two plants that only the new syntax check can redden are among them. What the record
declines is the stronger reading of a green sweep: `105/105` proves each named guard objects to its own
mutation, and proves nothing about whether that guard is the *only* or the *intended* reader. A plant
pointed at a reader that objects for a different reason -- a file-level claim it also happens to police --
would report `caught` while testing a different edge than its `claim` text advertises. The next phase turns
(b)'s gap into a pre-sweep check.

## Addendum — Phase 47, the citation that named a real row and described another, and the rule that was measured before it shipped (2026-10-16)

**87. `cited` policed a row pointer's existence for eight phases and never once asked what the sentence
said about it.** #99 recorded the defect the moment it was found (Phase 38: the front page's "Row 14 is the
other kind of weakness", where row 14 is the third-and-fourth spot sensitivities and the bound is row 15),
and the instrument shipped then asserted that each cited label appears in the table's numbering and that
the spelled count above the list equals the list. All three of those stayed green across the mis-citation
because none of them reads the sentence.

(a) **The plausible instrument was built, run, and refused on its own numbers.** The obvious design is
token overlap: take each row's bolded name, keep the tokens that belong to exactly one row, and flag a
citation carrying a token unique to some other row while carrying none unique to its own. Measured over the
inventoried texts it flagged **6 of the 9 citations that carried any unique token**, and every flag was
false. Three causes, all ordinary: the matrix's own prose legitimately names a neighbour ("the same column
truncations as row 19"); the lettered sub-row `9b` has no bolded name at all, so the parser handed it no
tokens and its citation read as unknown; and the *correct* README citation for row 15 came back vacuous,
because `bound` and `truncation` belong to several rows and so are unique to none. A gate that cries wolf
on two thirds of its hits would have been loosened within a phase and then been worth nothing.

(b) **What shipped instead is a registry with both directions checked.** Nine claim-shaped citations --
apposition, predicate, possessive -- each registered as (document, row, the words the sentence claims), with
the phrase required to occur inside its own citation and every content word of it required to occur in the
cited row's cells, plus the reverse: an entry whose phrase no citation carries is stale. That is the #98
doctrine applied one level up: a hand-written pointer is worth nothing until something structural can make
it fail in both directions. The comparison folds `ies`/`es`/`s`/`ed` on both sides, which is what lets
`publishes` agree with a cell that says `published` without pretending to a stemmer.

(c) **The scope boundary is counted, not implied.** Seventeen citations exist in the inventoried texts; nine
are the claiming shape; the other eight are pointers or comparisons, and a wrong number in one of those still
passes, because deciding "the same truncations as row 19" needs the comparing row's cells as well. #99's
amendment states that number rather than closing on the strength of the nine.

## Addendum — Phase 47 record, a commit whose subject described a different commit (2026-10-16)

**88. `ab5ba54` was pushed with the subject "Phase 46 record: 110/110 on dd4bb9d, and run
38885708023 green on that same sha" while its diff touches only
`docs/phase_reports/phase-47-a-row-claim-must-describe-its-row.md` -- and Phase 46's record had already
landed, as `ec47ddc`, eight hours earlier.** The subject is a claim about what the commit carries, so this
is not a cosmetic mislabel: a reader following `git log` for the sha that recorded Phase 46's sweep finds a
second one that says it did that job, and the rows Phase 47 actually recorded are discoverable only by
opening the diff.

(a) **The mechanism was reuse under a template, and the check that caught it was re-reading `git log` to
answer "is everything done".** The previous record's subject was still in the shell's history and in my
own working text; the message was written from that shape rather than from the file list `git add` had
just staged. Nothing in the tree could have failed on it: no gate reads a commit subject, and the diff
was exactly the three rows it claimed in the body -- the body, not the subject, was the true statement.

(b) **The fix is an erratum, not a rewrite.** `ab5ba54` is on `origin/main`, so amending it would move a
pushed commit for everyone else's benefit. The Phase 47 report's §5 now names the sha that carries its
rows and states that its own commit subject is wrong, and this entry records why a dated note is the
right instrument: the doctrine in `CONTRIBUTING.md` §4 is that a record checks the revision it names, so
a record that names the wrong revision is corrected by saying so in the record, not by editing the
history. The generalisation is cheap and worth keeping: the commit message has to be written from the
staged file list, because the file list is the only thing in the transaction that cannot be remembered
wrongly.

**89. A control written for Phase 51 to prove that one regex placement is destructive could not fail: it
compared a tuple against a set of strings.** The assertion read
`assert ("paper/technical_report.tex", "60 markets") not in {text for _, text in hoisted_lost}`, where
`hoisted_lost` is a set of `(document, phrase)` pairs. Projecting it to phrases leaves a set of `str`,
and a two-element tuple is never an element of a set of strings, so the membership test is False for
every input the tree can produce -- and the `not in` turned that into a permanent pass. The companion
assertion two lines above uses the pair set directly and can fail, which is what made the difference
visible on re-reading rather than on running.

(a) **Nothing in the repository could have caught it.** The guard's own pass is not evidence: a vacuous
assertion passes on the tree that contains the defect. What caught it was asking, while writing the
message for #104's amendment, whether the sentence "the hoisted rule deletes the claim the fix protects"
was even the measured fact -- it is not, the hoisted rule deletes it *and* 91 others, so the assertion was
pointing the wrong way as well as unable to fail. Both halves were settled with a five-line probe over the
two candidate sets before the code was touched.

(b) **The shape of the mistake is worth naming, because it is reusable.** A projection inside a membership
test changes the type being compared, and Python reports no error for comparing across types -- it just
answers False forever. So the rule adopted here is: when a set of pairs is the accumulator, assert against
the pair set, and if a projection is wanted, project the *needle* too. The corrected assertion,
`("paper/technical_report.tex", "60 markets") in hoisted_lost`, is both true on the measured data (92
phrases lost, 15 of them in README) and able to fail if the two constructions stop differing. Related:
finding 82 (a substring test over a corpus containing the tester), finding 86 (a plant whose guard names a
reader that never reads it), finding 87 (a check that would have measured text overlap instead of meaning).

**90. A citation and a copy are the same string to a guard that only asks whether the file prints the
number.** Phase 54's ledger gave each of the 46 declared exemptions a verdict, and 18 of them said
`document:` -- a sentence in another committed file that prints the claim's number. Two of those 18 were
wrong in the same way and every check passed them: `0.46 reading` cited
`docs/limitations.md`, whose `~0.46` is a rounding of a corner gap `test_pricing_vs_quantlib.py` computes
and asserts only as a normalised bound, never publishing the value; and `1{,}000 steps` cited
`docs/phase_reports/phase-04-path-dependent-heston.md`, which does the same `200k x 1000 steps ~= 1.6 GB`
arithmetic the report is paraphrasing. Both files exist, both quotes are verbatim, both print the number.
The checks verified *presence and spelling*, which is what a copy satisfies just as well as a producer.

(a) **What caught it was reading the sentence, not running the gate.** The tell was inside the repository's
own text: the anchor `1{,}000 steps is about 1.6 GB` carries the reason "a sizing estimate for a
hypothetical, labelled as one", and a row whose reason says *hypothetical* cannot also have a producer.
The obvious general rule -- refuse a citing verdict when the anchor reason contains a no-producer word --
was measured and rejected here, because the reasons negate their own vocabulary:
`published in the artifact's control block and re-executed by the run rather than *restated* from prose`
is the strongest `artifact:` row in the ledger. A keyword gate would have reddened the true row and passed
nothing.

(b) **The adopted rule is that the tier is a property of the path, not of the sentence.** Phase 55 split
`document:` into `card:` (a prefix in a declared measurement corpus, which can disagree today) and
`record:` (a prefix in a declared narrative corpus, which is the one place a discarded run's reading was
written down), and an uncited path is refused rather than defaulted. The split is honest about its own
weakest edge: it moves the judgement from *is this a producer* to *which tier does this directory belong
to*, one decision per directory with a written reason, instead of one decision per claim with none.

(c) **The sibling search was measured before it was written, and the measurement killed the version #106
proposed.** Restricting the search to the measurement corpus and requiring one clause of adjacency leaves
exactly one of the 26 `none:` rows with a single candidate -- and that candidate is the Heston card's
`200k paths`, while the claim is a memory-sizing hypothetical. A rule that *compelled* the attribution
would have manufactured a false producer at its first firing, which is the same class of defect #104 and
#105 spent three phases refusing; widening the window to the whole file instead returns 21 to 51 matches for
a spelled numeral, so the refusal-to-compel is not caution about a hypothetical. What shipped is the
disclosure: the forced row must name the file and say why it is a different measurement, and the firing set
is pinned so a search that quietly stops matching reddens. Related: finding 86 (a plant whose guard names a
reader that never reads it), finding 89 (a control that could not fail), `docs/limitations.md` #106.

**91. A probe that quotes the message inside a failing test's own traceback section can quote its
neighbour's instead, because pytest pads the section header to the terminal width.** Phase 56's record
committed a branch audit of its four new plants: apply the mutation, run the guard's module, read which
tests failed, and print the assertion that the *named* guard raised. Three of the four quotations were the
named guard's own. The fourth -- `the ledger and the declarations disagree` -- belongs to
`test_every_declared_number_names_a_producer_or_records_that_none_exists`, a neighbour in the same module,
while the plant's named guard actually raised `the declared anchor '...' is not in the report: it is
stale`. The slicer had split on a fixed-width separator (`_____ name _____`), so for the 71-character
neighbour name -- padded by pytest to two underscores on each side -- the boundary never matched and the
capture ran on through it.

(a) **Every number in the published paragraph survived; only the attribution was wrong.** 4 of 4 named
guards reddened, 3 of 4 failing sets were wider than the name, each target restored byte-for-byte. That is
what made the defect invisible for a day: the counts were re-read from the same run and agreed, and the
message is the one part of a branch audit that is not a number. The instrument's whole subject is that a
transcribed figure needs a producer, and here the transcribed *sentence* needed one too -- the section it
came from -- and had none.

(b) **The fix is a boundary matched by pattern, and the pattern is proved offline before any suite time is
spent.** `build/phase56-capture-check.py` feeds the cutter a synthetic two-section transcript in both
paddings -- the wide one and the two-underscore one a long test name produces -- and refuses unless the
captured text contains the first guard's messages and not the second's. That check costs milliseconds and
runs before the four module runs, which is the ordering the defect came from: the first version went
straight to the suite, and the suite's output looked entirely plausible.

(c) **The generalisation is a rule about evidence, not about pytest.** Any instrument that reports *why*
something failed is quoting a region of text, and the region has to be delimited by something that cannot
be shifted by presentation -- a name matched by pattern, an explicit marker, a structured field. A fixed
width, a line count, or "everything after this header" is a claim about how the tool that produced the text
happens to format it today. Related: finding 86 (a plant whose guard names a reader that never reads it --
same family, wrong direction: there the evidence pointed at nothing, here it pointed at something real that
belonged to someone else), finding 89 (a control that could not fail), `docs/limitations.md` #103 and #107,
and the Phase 56 report's dated correction.


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
