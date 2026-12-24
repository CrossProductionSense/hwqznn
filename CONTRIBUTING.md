# Contributing

Practical notes for working in this repository. The rules below are not style preferences: every one
of them is enforced by a test, a CI job, or a command that fails loudly, because this project's product
is the *traceability* of its numbers rather than the number of its features.

If you are looking for what the project claims and where each claim is checked, read
[`docs/validation_matrix.md`](docs/validation_matrix.md). For the architecture and the layer
boundaries, [`docs/architecture.md`](docs/architecture.md). For the derivations behind specific
results, [`docs/analysis/`](docs/analysis/).

## 1. Environment

```bash
uv sync --extra oracles          # interpreter, dependencies, and the correctness oracles
uv pip install -e . --no-cache   # builds the C++ core and the pybind11 module
```

`--no-cache` is not optional paranoia. A plain `uv pip install -e .` can be served from the wheel
cache in milliseconds and install a binary built *before* your edit, whose only symptom is that a new
binding looks unregistered. Build inside the environment you will test in: configure with
`uv run cmake --preset dev`, not a bare `cmake`, or the extension is built against a different
interpreter. Both traps and their symptoms are in
[`docs/reproducibility.md`](docs/reproducibility.md).

## 2. Verifying a change

Run the gates in this order, and quote each tool's own output rather than summarising it:

```bash
uv run ruff check .                      # lint
uv run ruff format --check .             # format
uv run mypy python/quantrisk tools       # types (the scope CI enforces)
uv run cmake --build --preset dev
uv run ctest --preset dev                # C++ suite
uv run pytest tests/python -q            # Python suite
uv run python -m tools.run_benchmark_suite --require-all
uv run quantrisk validate                # seven identities against the build you just made
uv run quantrisk run --list              # the studies the registry owns, with their extras and artifacts
uv run python -m tools.verify_evidence_manifest
uv run python -m quantrisk.interface.drift --lock build/site.lock --check --out <dir>
```

The last command's `--out` directory is the published site: `drift --check` rebuilds the pages and
compares them to `build/site.lock` in the same pass, so CI's `deploy` job uploads the very bytes it
verified. That job runs only on pushes to `main`, requires `lint` (and so the drift gate) to have
passed, and adds no stored secret — only GitHub's per-deployment `pages: write` and short-lived
`id-token: write`. Publication never moves a tag.

`--require-all` on the suite is what makes the run mean something: without the `oracles` extra some
members *skip*, and a green that skipped is a claim about a measurement that was not made.

`quantrisk run --list` prints, per task, the extra its published artifact needs. That field is not
typed twice: `registry.py` declares it and
`test_the_registry_declared_requirements_match_their_import_trees` re-derives it from the task's own
import tree, in both directions. A study that starts importing `scipy` therefore reddens the suite
instead of shipping a wheel that advertises it and fails three frames into the run. Running a task
without its extra refuses up front, naming the module and the install line — `pip install
'quantrisk[plot]'` — rather than raising a traceback from inside the study.

Local green is not evidence about the runner. CI is where a change is verified, and a job that passes
here and fails there is the normal case on a project whose numerics depend on `libm`
([`docs/limitations.md`](docs/limitations.md) items 64, 71–77 are that history).

## 3. Regenerating evidence

`experiments/`, `benchmarks/` and `benchmarks/suite/` outputs are **generated**, committed, and hashed.

1. Change the script, then re-run it — never hand-edit a result file, a CSV row or a figure.
2. Re-run the suite so the aggregates match the members.
3. Re-freeze the manifest last: `uv run python -m tools.build_evidence_manifest`.

Each artifact records the commit and the uncommitted paths it was produced from, so a frozen tree that
lies about its own provenance is visible. `verify_evidence_manifest.py` distinguishes
`OK / VOLATILE / CHANGED / MISSING / unlisted`; only `CHANGED` means a result moved.

Raising the library version invalidates every committed artifact, because each one records
`environment.quantrisk_version`. Bump it deliberately, in one commit, and re-freeze after.

## 4. Releasing a version

A release is a sequence with a fixed order, because each step invalidates the one before it. The
ordering below is the one `v1.4.0` and `v1.5.0` learned the expensive way: three of its steps were
performed out of order in Phase 15, and every one of those produced a red gate rather a review comment.

1. Land the change, then run the gates: `ctest`, the suite with `--require-all`, `quantrisk validate`,
   `pytest`, `ruff`, `mypy`, `clang-format` on any touched C++, then `build_evidence_manifest.py` and
   `verify_evidence_manifest.py`. The report render is not in this list: it comes after step 2, because
   step 2 edits the very source it is built from.
2. **Sync the prose last among the regenerations.** Re-running the suite rewrites
   `benchmarks/performance/results/monte_carlo_speed.json`, whose ratios, means, standard deviations
   and paths/s are quoted in `README.md`, `docs/interview_defense.md`, `docs/validation_matrix.md`,
   `docs/reproducibility.md` and the report — and the guards re-derive all of them from the artifact.
   Snapshot the spellings the documents currently carry before re-running anything: once a session has
   re-run twice, `git show HEAD:<artifact>` is no longer what the prose says, and replacing from it
   silently no-ops. The report is the last thing rebuilt, not the first: the sync edits
   `paper/technical_report.tex`, so `uv run python -m tools.build_report` runs *after* the prose is
   settled and before the commit. Its record is what
   `test_the_committed_report_pdf_is_bound_to_the_sources_that_rendered_it` reads, which is how Phase 31's
   own test-count sync was caught mid-flight.
3. Refresh the falsification harness's anchors, in the same commit as step 2. Several defects in
   `python/quantrisk/verification/runner.py` key on exactly the figures step 2 moves, and
   `tests/python/test_mutation_suite.py` fails on an anchor that no longer occurs — that failure is
   the mechanism working, not a nuisance to route around.
4. Commit, then re-run the sweep **on the committed tree**, because it refuses a dirty target and its
   verdict is a claim about the revision it ran on. Re-measure any lane whose *count* the report quotes
   at the same time: `ruff format --check .` walks markdown as well as Python, so a phase report written
   after that lane ran records a file count one smaller than the commit it describes (finding 81).
5. Tag the commit the runner verified, never a later one. `commits/<sha>/check-runs` is the ground
   truth; `gh run watch` can report completion while the run is still `in_progress`, and its
   `--exit-status` is not the verdict (`docs/integrity_audit.md` finding 36).
6. Build the assets from `git archive <tag>`, not from a working tree, and hash each one on the way up
   and again after downloading it back.
7. State what the record cannot contain. A release note cannot describe its own publication, a manifest
   cannot carry its own hash, and a table of post-tag runs cannot hold the verdict of the commit that
   adds the table. Those are read from the API; `docs/phase_reports/phase-15-restrike-gamma.md` §7 is
   the worked example.

## 5. Rules this repository enforces, not suggests

- **Own implementation.** Black–Scholes, the lattice, Monte Carlo, the Greeks, variance reduction,
  VaR/ES, the backtests, covariance estimation and the optimizers are implemented here.
  QuantLib, PyPortfolioOpt, SciPy and cvxpy are oracles: they check us, they never compute a shipped
  result, and no expected value in a test is a value copied out of them.
- **A number in prose needs an owner in the artifact.** If a figure appears in a README, model card,
  analysis note or phase report, a test re-formats it from the artifact and fails if they diverge
  (`test_every_figure_the_finding_and_the_note_quote_is_in_the_artifact`,
  `test_every_figure_the_note_quotes_is_owned_by_the_artifact`). Ratios must name their denominator
  in the field name — see limitation #76 for why a correct digit in a wrong sentence is still wrong.
- **Every test must be shown capable of failing.** New assertions get a negative control: a mutation
  that must be caught and a benign change that must not be. A green test nobody has falsified is
  decoration (finding 25). The controls are declared in `python/quantrisk/verification/runner.py`; adding a
  guard means adding a mutation to its list, and `tests/python/test_mutation_suite.py` fails if an
  anchor stops resolving, so the sweep cannot rot into a script that reports success while planting
  nothing. Run it before pushing a change to a guard: `uv run python -m quantrisk.verification.runner`
  (it edits tracked files and rebuilds `quantrisk_tests`). CI runs the same sweep in a detached
  worktree under `$RUNNER_TEMP` — the `mutation-census` job — so a plant that stops firing is red on
  the runner, not only on the machine that remembered to type the command.
- **A census of a past revision is checked where ancestry is provable.** `V9_LEDGER.md` fixes the
  V8 census between two markers, and `uv run python -m tools.verify_final_tip_census` refuses that
  block unless the revision it names is a strict ancestor of `HEAD` and the block agrees with
  itself. CI runs it in `build-and-test`, the job with full history; a shallow checkout would make
  the ancestry check meaningless, which is why it is not in `lint`.
- **The installed wheel is proved, not assumed.** A wheel is not validated by the checkout that
  built it. `uv run python -m tools.verify_installed_surface --python <clean venv>/bin/python
  --work <empty dir>` proves the four things the checkout cannot: that the import resolves inside
  the environment it was installed into, that `run --list` is the same registry from there, that one
  offline study runs end to end, and that a task missing an extra refuses loudly. CI runs it in the
  `installed-surface` job; `--self-test` proves the instrument can object.
- **Never go green by weakening a check.** No lowering a tolerance, no deleting a failing test, no
  `# noqa`, no adding an exclude to a linter — including in scratch tooling. Fix the thing or record
  the failure; failed experiments are published, not dropped.
- **Nothing is claimed that has not been measured.** No invented benchmarks, speedups, coverage,
  Sharpe ratios or conclusions; no "production ready". An outcome is written down only after the tool
  that produced it has reported it — including CI runs, deployments and release assets.
- **Determinism is a contract.** Same seed and same platform family means bit-identical output. The
  tests assert exact equality for that, and documented relative slack across platforms, and they
  distinguish the two: a fitted statistic estimated from a cancellation residue may have no
  cross-platform *value* to reproduce at all (items 73–75).
- **$0.** Free tools and free data only. If something you want costs money, find the free alternative;
  do not propose the paid one.
- **Look-ahead bias is a defect, not a simplification.** Any series used to make a claim must have been
  knowable at the decision time it is applied to.

## 6. Committing

Conventional Commits, subject line in the imperative, and the body states **why** — what was wrong,
what was measured, and what the evidence says. A commit that records a mistake is worth more than one
that hides it; several of this repository's best guards exist because a commit message claimed
something its tree did not do, and the runner proved it (findings 28–32).

Write the docs in English so the repository reads as one artifact; keep the code comments in English
for the same reason.

## 7. Where the boundaries are

`docs/limitations.md` is the complete list of what is *not* claimed — read it before adding a feature,
because several entries exist precisely to stop a future contributor from "finishing" something that was
deliberately left open. `docs/validation_matrix.md` says what each component is validated against and
at which level. Frozen public surfaces (`Greeks`, the pybind11 module's shape, the CLI's four
subcommands) are listed in `docs/project_scope.md`; extending them means a new type or a new function,
not a new field.


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
