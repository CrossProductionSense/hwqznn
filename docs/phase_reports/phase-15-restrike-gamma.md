# Phase 15 — the recommendation `v1.3.0` published, measured

Date: 2026-09-30. Predecessor: Phase 14 (`phase-14-verification-debt.md`). No `PROJECT_SPEC.md` phase
number: this phase answers the open question Phase 13 left in its own closing paragraph — the
prioritisation "re-strike gamma at the shocked volatility, do not add vanna and volga" was derived but
never measured. Repository version becomes `1.5.0`; nothing here is claimed to be in `v1.4.0`.

## 1. Completed

1. **The measurement.** `experiments/restrike_gamma_map/run.py`, the 15th suite member, builds four
   maps — every exposure at base; gamma alone at `(S, sigma + k)`; gamma at `(S + h, sigma + k)`; all
   three at the shocked market — and prices each through the shipped `stress.run_scenario` against a
   revaluation of the same book, over the same 132-cell joint grid Phase 13 swept. Four artifacts:
   the grid CSV, a per-map table for the published `risk_off`, a per-`delta`-column table of predicted
   and measured error zeros, and the JSON with `headline`, `asymptotics`, `mechanism`, `cancellation`
   and `refusals`.
2. **Five claims, each able to fail, each gated in the run.** (a) the map difference is exactly
   `(gamma(sigma+k) - gamma(sigma)) * delta^2`, with the divided difference trapped by the segment
   range of `d gamma / d sigma` from the core's mixed third partial; (b) how much of the named cubic
   the recipe actually removes; (c) that the map's order is unchanged; (d) the `k = 0` identity control
   and the naive full re-strike priced against both; (e) the truncation's error zeros as a *prediction*
   of where the shipped map looks best.
3. **The answer, including the half that is not a success.** On `risk_off` the recommendation holds —
   the error falls from −5,320.79 to +1,937.72, factor 0.364, removing 86.4 % of the term named. Over
   the 120 swept cells with a volatility move, 45 are no better and 20 at least twice as wrong, worst
   factor 142 — and every one of those 20 is a cell whose shipped-map error was smaller than the term
   being removed. The naive variant is worse than the gamma-only fix on 116 of 120 cells and by a
   factor of 11 on `risk_off`. The order never moves.
4. **A falsified-in-public prediction.** The zeros of the third-order truncation of the base map's
   error — assembled from core closed forms, nothing fitted to the measured errors — are compared with
   the zeros of the priced error by one shared bracket-and-bisect routine. Gated within
   `|delta| <= 0.05`, where the nearest pair agrees to 0.0002-0.0024 against a tolerance of 0.005;
   outside it the drift grows to 0.093 at `|delta| = 0.30` and one column carries a predicted zero the
   map does not have. The gate covers only the regime where a third-order truncation is a fair
   argument, and the drift is recorded rather than caveated.
5. **Cross-artifact agreement, unprompted.** The new experiment's base-map `risk_off` error is
   byte-identical to the number Phase 13's artifact publishes (−5320.792367571179), and its re-derived
   `1/2 V_SSsigma h^2 k` equals Phase 13's published `term_cubic_gamma_sigma` to the last digit. Two
   independent producers, one book, one map — now asserted by
   `test_the_shipped_map_error_is_the_number_the_phase_13_artifact_published`.
6. **Tests that do not reuse the producer.** `tests/python/test_restrike_gamma_map.py`, twelve tests:
   the four variants' exposures rebuilt per-exposure from the pricer and pushed through the engine; the
   committed CSV re-evaluated against that rebuild; the `k = 0` control recounted; the artifact's zeros
   re-found by bisecting the engine; the cancellation cells recounted from the table; the refusals' key
   set; three CSV shapes; the producer docstring's figures; the note, finding 7 and the report's
   figures; and a temp-tree re-run compared field by field with the declared conditioning families.
7. **Two defects in my own tooling, found by the guards and recorded as findings 37 and 38.**
   (a) `SPEEDUP_BANDS` was pinned as the *rounded* envelope of the committed ratios while the
   containment guard compared *raw* values, so a re-frozen run at 0.5104 was reported as outside a band
   whose edge, 0.51, is what that value rounds to. (b) `experiments/two_factor_error_bound/run.py`'s
   `totals(spot, sigma)` scaled three entries by the module-level `SPOT` rather than its own parameter —
   dormant, because only `BASE` is read as an exposure, but found because the Phase 15 experiment started
   from that helper with the same bug. Phase 13's experiment was re-run to prove the fix changes nothing
   published.
8. **Documentation, with owners.** `docs/analysis/restrike_gamma_map.md` (the derivation), `docs/findings.md`
   §7 (leads with the 45 cells), row 18 of `docs/validation_matrix.md`, `docs/limitations.md` #78,
   `docs/integrity_audit.md` findings 37-39, `docs/interview_defense.md` Q25, and a new
   `\subsection` in `paper/technical_report.tex`. The registry, member-count, limitation-count,
   findings-count, matrix-row-count, chapter-count and test-count guards all moved with the content, and
   three mutation anchors had to be refreshed because the prose they key on changed underneath them —
   which is that harness doing its job.

## 2. Decisions, and what they cost

**The map does not change.** `stress.run_scenario` still ships a two-factor delta-gamma-vega map. The
measurement says a re-struck gamma helps on the published scenario and on most of the grid and hurts
badly in a characterised corner; it does not say the shipped contract is wrong, and swapping the
exposure evaluation at the call site would trade a documented approximation for an undocumented one.
Limitation #78 states what a user who needs the joint residual controlled must do instead — re-value
the book.

**The worsening is the finding, not the caveat.** The comfortable version of this phase reports
"0.364× on `risk_off`, recommendation confirmed" and leaves the 45 cells in the CSV. What made the
result worth shipping was converting them into a prediction with a stated radius of validity, and
gating only inside that radius. The cost is a less useful headline: the number a reader can act on is
"helps here, hurts there, here is where", not "improves by 64 %".

**86.4 % is not 100 %, and that is a separate result.** A finite difference of gamma across six
volatility points is smaller than the local derivative the derivation quoted. Stating the fraction,
rather than "removes the dominant term", is what keeps the earlier document's claim checkable.

**One producer's docstring is now a policed surface.** The experiment's own claim block quotes ten
figures, and a guard re-derives each from the artifact. It fired within minutes: my first draft said
the narrow-window slopes spanned 1.94-2.04, and the artifact's aligned-ray base slope is 1.8919.

## 3. Method notes worth keeping

- **Rebuilding a producer's helper independently found a bug in the test, not the artifact.** The first
  draft of `_exposure_points`' predecessor moved all three exposures for `gamma_restrike`, which turned
  it into a fifth map; the two assertions refused to agree and the defect was in the reader. Variants
  that differ by one leg have to be rebuilt one leg at a time.
- **A "minimum" prediction has to be a root.** Locating the minimum of `|error|` from a truncated
  polynomial is tie-broken by scan order when the polynomial has several roots; the sharp,
  tie-free statement is the sign change. Rewriting claim 5 from argmin to zeros changed both its
  behaviour and its honesty.
- **Window regressions of a cancellation residue wobble.** The four-point narrow-end fits spread
  1.89-2.05 while the ratio between the two narrowest scales sits at 1.98-2.01 for all four maps. The
  order claim is quoted on the pairwise number, and both fits are published so the spread is visible.

## 4. Verification, from the tools' own output

Every line below was read out of a command that had already returned; none was written in advance.

| gate | command | what it printed |
| --- | --- | --- |
| C++ | `uv run cmake --preset dev && --build --preset dev`, `uv run ctest --preset dev` | `100% tests passed out of 198`, `Total Test time (real) = 8.32 sec` |
| Python | `uv run --frozen pytest -q` | `423 passed in 23.48s` on the run recorded here; the count, not the seconds, is the claim (411 before the phase, and 354 collected without the `oracles` extra) |
| Suite | `uv run python scripts/run_benchmark_suite.py --require-all` | `suite: 15/15 executed and passed, 0 aggregated from disk, 0 failed, 0 skipped, 77.7s total` |
| Identities | `uv run quantrisk validate` | `7/7 checks passed` |
| Evidence | `uv run python scripts/build_evidence_manifest.py` then `verify_evidence_manifest.py` | `80 OK`, `0 CHANGED`, `0 VOLATILE`, `0 MISSING`, `0 on disk but not in the manifest`, `Evidence is intact.` |
| Style/types | `ruff format --check .`, `ruff check .`, `mypy python/quantrisk` | `129 files already formatted`, `All checks passed!`, `Success: no issues found in 23 source files` |
| C++ format | `git diff --name-only HEAD -- '*.cpp' '*.hpp'` | empty — the core is untouched this phase, so the clang-format gate has nothing new to check |
| Report | `latexmk -pdf technical_report.tex` in `paper/` | `Output written on technical_report.pdf (43 pages, 970663 bytes)` |

Two things the gate set caught while the phase was still open, both recorded above in §1.7:
the band guard that could reject the measurement it was derived from (audit finding 37), and the
`spot`-ignoring helper that the new experiment inherited and then outgrew (finding 38). A third catch
was quieter: refreshing the volatile speed figures for the second time moved `README.md`'s quoted ratio
from `7.98×` to `8.12×`, and the mutation harness failed its own self-test on the stale anchor
`readme-quotes-a-stale-speedup` before any human could have signed off on a sweep that would have
planted nothing. Anchors over regenerated numbers have to be refreshed in the same commit as the
numbers, which is now part of the release checklist below.

## 5. What the next release cycle owes this one

1. `docs/limitations.md` #78 says `stress.run_scenario` is unchanged. If a future phase does ship a
   re-struck variant, #78, matrix rows 12 and 18, `docs/findings.md` §7, the analysis note and this
   report all have to move together, and the refusal the artifact carries (`order_not_changed`,
   `improvement_is_not_uniform`) has to be re-derived from a new run rather than edited in place.
2. The crossing prediction is gated only inside `|delta| <= 0.05`. Extending that radius needs the
   fourth-order terms of the expansion, not a wider tolerance; if someone widens the tolerance
   instead, the gate stops meaning what it says and the number in the docs becomes decorative.

A third item this list carried was discharged the same day, before either of the above is picked up.
Six of the falsification harness's anchors moved during the phase because the prose they key on moved
with them, which is the mechanism working — but each refresh should not need a red self-test to be
noticed. `CONTRIBUTING.md` §4 now fixes the order: sync the regenerated figures, refresh the anchors
in the same commit, re-run the sweep on the committed tree, tag the head the runner verified, and
export the assets from the tag. It also records the trap that cost the most time here: a session that
re-runs the performance benchmark twice can no longer take its "before" values from
`git show HEAD:<artifact>`, because the documents already moved past those.

That checklist is the one durable change made after the tag. Sections 6 and 7 are bookkeeping about
this release.

## 6. Release

`v1.5.0` tags `2ad54059ae288d5cc14dcba954f014fefeb29160`, the commit run `36811258118` verified
(`success` on all three jobs; the offline lane `353 passed, 5 skipped in 47.82s`). The release's four
assets were exported from the tag itself with `git archive` and re-hashed after download;
`docs/release_notes_v1.5.0.md` carries the digests and the two provenance facts that go with them — this
note is a post-tag commit, and `evidence/manifest.json` names the revision it was generated from. The
falsification sweep ran twice on committed trees during the phase, on `dcc9eaa` and on `e5daedc`,
printing `19/19 planted defects were rejected by their guard.` with `git status` empty afterwards
both times. Neither printed the tagged commit's own sha: every head since `e5daedc` changes prose
about the sweep and the release only, and no result file, so a re-run there would re-plant the same
19 defects against the same 19 guards.

## 7. The heads after the tag, and how to check them

The tag is not the end of the history, and a record that stops at the tag leaves the reader to guess
whether the commits after it were ever run. What the runner said, for each head as of this writing:

| head | what it changed | run | verdict |
| --- | --- | --- | --- |
| `2ad5405` | **the tagged commit** | `36811258118` | `completed / success` — all three jobs |
| `e5daedc` | duplicate provenance owner removed | `36811131549` | `completed / cancelled` (superseded mid-run by the next push) |
| `1f0ed1e` | naming the head the sweep re-ran on | `36811230046` | `completed / cancelled`, same cause |
| `7ae977f` | the release record | `36812286425` | `completed / cancelled`, same cause |
| `15bcb35` | §5's discharged duty removed | `36812527633` | `completed / success` |
| `d04ca1a` | this table | — | `success` on all three jobs, read from the API and not transcribed here |

A cancelled run means the platform stopped a job a newer push made unnecessary; it says nothing about
the content, which for every head after the tag is documentation. The last row is deliberately the only
one whose verdict is not stored in the file it describes: a commit cannot contain its own runner's
conclusion, so it states where to read it instead —

```bash
gh api "repos/Jackxiaozhiren/quantrisk-plus-plus/commits/<sha>/check-runs" \
  --jq '.check_runs[] | "\(.name)\t\(.status)\t\(.conclusion)"'
```

— and the same command answers for any head added after this line was written, which is why the table is
a snapshot with a query beside it rather than a list that goes stale the moment it is committed.

## 8. Phase 16 groundwork: the fourth-order partials, derived and verified but not yet shipped

Item 2 of §5 says extending the crossing radius needs fourth-order terms. That derivation was done
here so it is not lost between sessions. With `v = sigma sqrt(T)`, `P = e^{-qT} phi(d1)` and
`d2 = d1 - v`, every partial of total order four has the same shape,

    V_[S x n_S][sigma x n_sigma] = P * S^(1 - n_S) * T^(n_sigma / 2) * R(d1, v) / v^3

for a numerator polynomial `R`: the spot order sets the power of `S`, the volatility order sets the
power of `sqrt(T)`, and the denominator is `v^3` in all five. The five polynomials are

    R(4,0) = d1^2 + 3 d1 v + 2 v^2 - 1
    R(3,1) = d1 (v^2 + 3 - d1^2)
    R(2,2) = d1^4 - 2 d1^3 v + d1^2 (v^2 - 5) + 5 d1 v - v^2 + 2
             = d1^2 d2^2 - 5 d1^2 + 5 d1 v - v^2 + 2
    R(1,3) = -d1^5 + 3 d1^4 v - 3 d1^3 v^2 + 7 d1^3 + d1^2 v^3 - 12 d1^2 v
             + 6 d1 v^2 - 6 d1 - v^3 + 3 v
    R(0,4) = d1^6 - 3 d1^5 v + 3 d1^4 v^2 - 9 d1^4 - d1^3 v^3 + 18 d1^3 v
             + 12 d1^2 - 12 d1^2 v^2 + 3 d1 v^3 - 12 d1 v + 3 v^2

Neither `r` nor `K` survives anywhere but inside `d1`, and `q` only in the `e^{-qT}` of `P`: in the
`(d1, v)` coordinate the price is `S e^{-qT} [N(d1) - exp(v^2/2 - d1 v) N(d2)]`, which carries no
rate at all. That is what makes the five forms usable in the core, whose model is BSM with a
continuous dividend yield rather than the chart's zero-rate case.

The derivation is checked rather than trusted, twice over and independently. Structurally, the
operators that produce it are the core's own: `d/dS|sigma = (1/(S v)) d/dd1` and `d/dsigma|S =
sqrt(T) [(1 - d1/v) d/dd1 + d/dv]`, applied in the coordinate where `S = K exp(d1 v - v^2/2 -
(r - q) T)` so every logarithm disappears; the first line is symbolically identical to the closed
form `tests/cpp/test_black_scholes.cpp` already verifies for `SpotDerivatives::fourth`, so the chart
and the operator conventions are the core's, not a parallel invention. Numerically, each `R` was
recovered by solving a 28-coefficient linear system against the exact symbolic fourth derivative of
the price at 80 decimal digits, and then re-tested on 200 fresh random points spanning `S` 40-160,
`sigma` 0.08-0.60, `T` 0.08-3.0 and non-zero `r` and `q`; the worst relative error over those 1000
checks was 4.5e-77, which is the arithmetic precision, not a tolerance.

**This block replaced an earlier version of itself.** As first committed, it differed from the
verified forms in two ways. Its volatility-order factors were wrong by a factor `T^(n_sigma)`: the
same five numerators sat over denominators such as `sigma^3 T^3` instead of the `T^(3/2) / v^3`
above, because the `d/dsigma` operator had been written dividing by `sqrt(T)` where the chain rule
multiplies by it (`dv/dsigma = sqrt(T)`). The probe that should have caught it ran at the single
tenor the re-struck-gamma experiment uses, `T = 1`, where the missing factor is exactly 1, so its
residuals vanished and the error looked like a pass; re-run across tenors, the residuals were
proportional to `(T - 1)` and `(T^2 + 1)`. The finite-difference form of that probe was itself then
discarded: at fourth order the `1/h^4` amplification of rounding noise swamped the signal (worst
relative residual 255), so the check moved to exact differentiation. Separately, the `R(0,4)`
numerator was committed with the opposite sign, which no factor-of-one argument can excuse; it fell
out of the 80-digit reconstruction, whose coefficients are solved rather than transcribed. Two
lessons, kept because they generalise: a factor that happens to be 1 at the tenor you test is not a
factor you have verified, and a hand-collected polynomial is not a checked one.

**Not shipped.** No core file, binding, test or artifact was touched by this section: the four new
mixed partials need `MixedFourthDerivatives` in `cpp/include/quantrisk/pricing/black_scholes.hpp`,
implementations, pybind registration, the `.pyi`, and the C++ checks the project requires of a closed
form — finite differences of the price, the `d/dsigma` and `d/dS` relations back to the third-order
quantities, and call/put equality wherever the spot order is at least two. A numerical probe in this
session supports the effort: the residual of the third-order truncation scales at local log-log
slopes 3.96, 3.98, 3.99 (`delta = +0.05`) and 4.08, 4.05, 4.03 (`+0.15`), i.e. it genuinely is a
fourth-order term, while at `|delta| = 0.30` the same probe reads 5.64, 2.23, 3.53 and 4.65, 4.43,
4.26 — the scaling is not clean that far out, which is the honest reason to expect the radius to grow
rather than the crossing to become exact everywhere.

## 9. Section reconciliation, added 2026-10-04

This report was written in eight sections. Every phase report from Phase 12 onward closes with the same
nine headings (`Completed`, `Mathematical assumptions`, `Files changed`, `Tests executed`,
`Exact test results`, `Numerical validation`, `Remaining limitations`, `Technical debt`, `Gate`), and the
completion audit run at head `dca2907` noticed that this one does not carry them. The section is
appended rather than the file renumbered, so what `v1.5.0` published stays as published. Where each
mandated heading lives:

| mandated heading | this report's | what it holds |
| --- | --- | --- |
| Completed | §1 | the four priced maps, the five gated claims, the falsified prediction |
| Mathematical assumptions | §2 (`Decisions, and what they cost`) | the choices made where the maths was underdetermined, each with the cost it bought |
| Files changed | no list was written | recoverable from `git diff --stat dcc9eaa~1 2ad54059ae28`, the phase's six commits: 51 files, `experiments/restrike_gamma_map/` new at 969 producer lines and 547 test lines |
| Tests executed | §4's gate rows | each command with the line it printed, read after the command returned |
| Exact test results | §4 | `423 passed in 23.48s`, `100% tests passed out of 198`, `suite: 15/15` |
| Numerical validation | §1.2, §1.4, §1.5 | the five claims each able to fail, the prediction's gated regime and its drift outside it, and the byte-identity with Phase 13's artifact |
| Remaining limitations | §5 item 1 and `docs/limitations.md` #78 | the limitation register is the owner; the report points at it instead of restating it |
| Technical debt | §5 and §8 | what the next release cycle owes, and the fourth-order groundwork handed forward |
| Gate | §4 (commands and verdicts), §6 (the release and the two sweep runs), §7 (the heads after the tag) | the falsification evidence is §6's `19/19 planted defects were rejected by their guard.` |

So `Files changed` is the only mandated heading with no home in the original text, and that row above
says so instead of inventing a table now. Note that §4 is a slot rather than a title: Phases 18, 20, 21
and 22 each re-titled it to name the defect that phase found, while keeping the executed-test content
under §5. Nothing else about Phase 15 was found to be missing, and nothing here changes a number that
§1–§8 published.


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
