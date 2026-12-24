# V3_LEDGER.md — the cross-session state of the V3 series

Companion to `V3_PROMPT.md`. V2's state lives in `REFACTOR_LEDGER.md` and is not amended here. Every session
working V3 writes its baseline capture, findings and liveness table in this file and commits this file before
touching a source file (`V3_PROMPT.md` §0).

---

### 2026-10-26, opening — the prompt was written from evidence, and no V3 phase has run yet

`V3_PROMPT.md` exists. Nothing else in this series does: Phase 0 has not been run, no premises have been
re-derived under V3's own instruments, and no finding is registered. This entry records what the prompt's
claims were built on, so the first V3 session can check them rather than inherit them.

*Superseded in date order, not rewritten.* Phase 0 ran the same day and its entry is at the foot of this file:
eleven lanes read, all three premises re-derived, and one contradiction recorded against a V2 finding's
rationale. The paragraph above stays because it is that session's dated record; the entry below is the state.

**Readings the prompt quotes, and where each came from.**

| Claim in `V3_PROMPT.md` | The reading | Where it is reproducible |
|---|---|---|
| `quantrisk run --list` advertises 19 tasks and 4 run from a wheel | 19 ids enumerated; 4 exit 0, 15 exit 1 (8 `matplotlib`, 2 `scipy`, 1 `cvxpy`, 3 exit-2 QuantLib validators, 1 `RuntimeError` naming the committed-sibling dependency) | the recipe, not a committed file: `git archive HEAD` into a scratch export, `uv build --wheel`, a fresh venv installing the wheel with base dependencies only (numpy, pandas, python-dateutil, six, tzdata), `cd` to a directory outside the checkout, then every id from `run --list` through `quantrisk run <id> --out <scratch>`. The transcript sits in the gitignored `build/` tree, so it is a recipe a later session re-runs rather than an artifact it trusts |
| `quantrisk validate` runs on no CI job | the workflow contains no `validate` step; `[project.scripts]` declares the CLI; the local reading is 7/7 | `REFACTOR_LEDGER.md` §6 row V2-29 and the Phase 5 not-done list |
| V2 terminated with three premises at zero | bootstrap sites 0, by-path loads 0, unfusable commands 0, files in no static-check bucket 0, corpus 46 files outside the package | the collector's `--check-ceilings` output at `32c6355` |
| Nine of thirteen census-"unreachable" files are live | the orphan census names 13, of which 9 are reached by pytest's path convention or by `importlib.import_module` | `REFACTOR_LEDGER.md`, the P4.3 entry "The guard, and the 13 files that are not dead" |
| The size ratchet baseline is 431 prose lines | heading-span sum of `REFACTOR_PROMPT.md` §1–§3 and §6–§15 | the same measurement as V2's Phase 0 note, re-taken at `32c6355` |
| `V3_PROMPT.md` is inside its own ratchet | 248 prose lines against 431, file total 441 lines | `ruff format --check .` 229 files, and the heading-span sum |
| V2's close-out confirmation is the model for §12's last item | push parity across 12 commits; `812caa0` cancelled and `32c6355` success, both named as such; register 28 rows against a 28-row ledger | `REFACTOR_LEDGER.md`, the close-out entry of 2026-10-26 |

**What the first V3 session must do before designing anything.** Run §7 in full: prove the baseline revision
and vantage, capture each lane's own exit code, re-derive the three premises with the §4.1 instruments, and
record all of it here. The 4-of-19 figure above is a `035e797` reading, not a current one — the wheel has been
rebuilt since, and a premise quoted from another session's tree is exactly the kind of inherited claim V2's
Facts Protocol exists to break.

**Deliberately not yet decided.** `run --list`'s widened contract (K6 names it a decision, not a consequence),
the shape of the lane contract file (§5 lists its role, not its schema), and whether runtime reachability
replaces the `ast` census or sits beside it as a diff — §5 currently proposes the diff, and Phase 1 may refute
that.

---

### 2026-10-26, V3 Phase 0 — baseline, eleven lanes, and the three premises re-derived at `4e85539`

**Revision and vantage.** `HEAD` = `4e85539`, tree clean, and the remote says the same thing: `git fetch`
*failed* (`Failed to connect to github.com port 443`), so the parity claim was taken from
`api.github.com` instead of the cached ref — `repos/…/branches/main` → `4e85539…`, and
`git/ref/tags/v1.9.0` → `d9deb7f76…`, the tag V2 recorded, unmoved. `git rev-list --left-right --count
origin/main...HEAD` reads `0 0`, which after a failed fetch only says the *local* remote-tracking ref agrees
with `HEAD`; the API read is what makes it a statement about the server. Newest revision with a CI run of its
own: `4e85539` itself, run `40443705626`, `completed success`. Between the previous green tip `79caa34` and
this baseline there is exactly one commit and ten added lines of `REFACTOR_LEDGER.md`.

Vantage: the development checkout itself — working directory, tests, fixtures and build tree all under
`/Users/jackson/QuantRisk++`, `.venv` Python 3.12.14, AppleClang 21.0.0.21000334, oracles installed. V2's
Phase 0 needed a detached export because the checkout then carried another session's work; this tree is clean
and equal to the remote, so the checkout *is* a single vantage, and the installed-surface premise is measured
in its own export (below) rather than by mixing vantages. One environment fact worth naming: `cmake --preset
ci` discovers Homebrew Python 3.14 as `FindPython`'s interpreter while `.venv` is 3.12, and the preset builds
both `_quantrisk.cpython-314-darwin.so` and `.cpython-312-darwin.so`. What the pytest lane imports is the 3.12
module under `.venv/lib/python3.12/site-packages/`, refreshed by the lane's own `uv pip install -e .` — so the
lane is honest, but the preset's "discovered interpreter" is not the interpreter under test, and a future
reading that assumes it is would be wrong.

#### The eleven lanes of §7.1

| lane | the command's own rc | the reading |
|---|---|---|
| ruff | 0 | `All checks passed!` |
| ruff format | 0 | **230** files already formatted |
| clang-format | 0 | enumerates **77** sources; the empty-corpus refusal is present and did not fire |
| mypy | 0 | `Success: no issues found in 74 source files` |
| `cmake --preset ci` | 0 | configured into `build/ci` |
| `cmake --build --preset ci` | 0 | 25 targets, linking `quantrisk_tests` and both `_quantrisk` modules |
| `ctest --preset ci` | 0 | **100% tests passed out of 204** in 10.3 s |
| `uv pip install -e .` | 0 | `~ quantrisk==1.9.0 (from file:///Users/jackson/QuantRisk++)`, `uv.lock` untouched |
| pytest | 0 | **559 passed** in 206 s, against the `build/ci` reference tool |
| manifest verifier | 0 | `0 on disk but not in the manifest` / `Evidence is intact.` — **95** entries |
| `--check-ceilings` | 0 | 8 keys at their ceiling, 2 declared SKIP with their reasons |

`git status --porcelain` after the whole sequence is empty, so no lane left the tree dirty and no lockfile was
rewritten.

#### Premise 1 — the advertised surface is false for an installed user

**Confirmed, unchanged in kind and in number.** Recipe (recorded rather than trusted from V2's run): `git
archive HEAD` into `/tmp/v3-p0-export`, `uv build --wheel` there, a fresh `uv venv` installing only that wheel
— base dependencies resolve to numpy, pandas, python-dateutil, six, tzdata — then `cd
/Users/jackson/quantrisk-v3p0-neutral` and run every id `run --list` prints. Identity asserted before any
conclusion: `quantrisk.__file__` under the venv's site-packages, `sys.prefix` equal to the venv, `in-checkout:
False`. Reading: **19 ids, 4 exit 0, 15 exit 1, 4 artifacts written** — 8 `No module named 'matplotlib'`, 2
`scipy`, 1 `cvxpy`, 3 `exit 2` inside the QuantLib validators, and `sixth_book_crossing_map` raising the
checkout-dependent `RuntimeError` that names the committed sibling artifact it validates against. The
transcript is `build/v3-p0-surface.out` on a gitignored path, so the *recipe above* is the reference, not the
file.

#### Premise 2 — gates executing where they claim to

**Holds, but narrower than V2-29's rationale reads, and that is a contradiction worth naming.** Three
readings, all from the workflow and the two lane blocks:

- The `-m` invocations documented in `REFACTOR_PROMPT.md` §7 step 4 and `V3_PROMPT.md` §7.1 are
  `tools.inventory_orphan_code` and `tools.verify_evidence_manifest`; both are executed by the `lint` job.
  Documented-but-unexecuted: **empty**. V2-28's fix holds at this revision.
- The CI's own module invocations are `pytest`, `tools.inventory_orphan_code`, `tools.run_benchmark_suite`,
  `tools.verify_evidence_manifest`, and one `quantrisk run --list`. The console script `quantrisk` is invoked
  for `run` only: `validate`, `benchmark` and `demo` appear in **no** step of any job.
- The mitigation V2-29's "why it matters" cell did not weigh: `tests/python/test_research_api.py` calls
  `cli.main(["validate"])`, `["demo"]`, `["benchmark", "--iterations", …]` and pins each one's output by digest
  (`1641f50f239d95da`, `e077aed0cd074780`, `cb18d49dabffd62c`, plus the `--json` form), and that module runs in
  CI. So "a build that breaks `validate` ships green" is **false as written** — an in-process break is caught.
  What is actually unexercised on the runner is the *entry-point path*: `[project.scripts]` resolution, the
  installed distribution, and the packaged environment, which today is proven only by
  `tools.verify_installed_surface.py` in a second venv, and whose ceiling key is declared SKIP on the runner.
  Phase 1 registers that as the finding; V2-29 stays as V2 recorded it, with this reading as its correction.
- Two more gates with no runner home, both currently declared: the mutation sweep (`plants_not_rejected_by_their_guard`
  SKIPs by declaration) and `tools.measure_offline_collection.py`, which produces the oracle-free count that
  documents quote while nothing on the runner executes that producer — the runner's own no-oracle pytest is a
  different instrument reading a different number: 489 passed and 5 skipped in 219 s on run `40443705626`,
  against 490 collected with four named skips here.

#### Premise 3 — the audit instruments read source, not runtime

**Confirmed, and stronger than the way V2 recorded it.** The collector still classifies **13** tracked files
outside `python/quantrisk` as `not_reachable`. Two independent runtime instruments were then run against that
list, and they do not agree with each other:

- `importlib.import_module` on each path as a module name: **12 of 13 import cleanly**; the failure is
  `tests/python/test_second_book_crossing_map.py` → `ModuleNotFoundError: No module named
  'test_two_factor_bound'`, because line 30 of that module does `from test_two_factor_bound import
  _assert_same_result, _noise_decided_verdicts` — a test reaching a *sibling test* by bare top-level name,
  which resolves only under pytest's own path insertion. That line is itself a Phase 1 seed: it is invisible
  to the import census, unchecked by mypy (tests are ruff-only by declaration), and it is why "importable by
  name" is not a sound runtime instrument either.
- pytest's own `--collect-only -q` log names **6** of the 13 as collected modules, including the one that
  failed the import probe.

The union of the two runtime views covers **13 of 13**, and nothing remains that both instruments fail to
reach — so the honest statement is not "nine of thirteen are live" but "the source parser calls all thirteen
dead and every one of them is reached by something at runtime, while the two runtime instruments disagree on
one". A deletion decision made on the census alone would have removed live code today.

**Provisional instruments, deliberately.** No second measurement tool was written: §4.1 permits one collector,
and the readings above were produced by the commands quoted in each section and recorded here, not committed as
scripts. Promoting them — `declared_cli_surface`, `tasks_runnable_from_wheel`, `lanes_documented_vs_executed`,
`runtime_reachability_gap` — into `tools/inventory_orphan_code.py` is Phase 1 work, and it lands with guards
that can disagree with each of them (§13 N5), not before.

**Not done in this phase, on purpose.** No finding is registered — Phase 0 measures and records; Phase 1
diagnoses. The seeds this phase leaves for Phase 1 are: the entry-point gap above (the narrowed V2-29), the
bare sibling import in `test_second_book_crossing_map.py:30`, the runtime-reachability gap of 13/13 against a
census that reports 0, `tools/generate_shim_stubs` being named by no document's `-m` invocation while nothing
imports it statically, and V2-24 carried open as the premise-1 work item.

---

### 2026-11-02, V3 Phase 1 — eight lanes at `ed9db5a`, five findings, and one instrument that answers before it measures

**Revision, vantage, and the parity reading this time is not a cached ref.** `HEAD` = `ed9db5a`, working tree
clean except one untracked file (`tools/derive_requires.py`, finding V3-04), branch `main`. `git fetch` now
*reaches* the network where the Phase 0 session could not: `git ls-remote origin refs/heads/main` returns
`ed9db5aa9c9f64eb9d618cbee5654a73d3ba5322`, equal to `HEAD`, so parity is a statement about the server read
from the server. CI for the tip: run `40445732572`, event `push`, `completed success`. Two facts about the
remote are recorded rather than acted on: three `pull_request` runs (`3f5b28d`, `79f031f`, `7db01e8`) and two
`codex/*` branches exist on the server and none of them is `main`; they are another session's work and this
session did not fetch, check out, or touch them.

**The five findings.** Each is a measurement taken in this checkout at this revision; the probe is quoted so a
later session can re-run it rather than inherit it.

| id | lane | severity | the reading | the probe |
|---|---|---|---|---|
| V3-01 | installed surface | High | the registry declares no requirement for any of its 19 tasks, and `[project.optional-dependencies]` declares two extras (`plot`, `oracles`) that nothing compares with the modules that need them | `Task.__dataclass_fields__` has no `requires`; `run --list` prints three columns, none of them a requirement; `pyproject.toml` §optional-dependencies |
| V3-02 | CI and gates | Medium | `validate`, `benchmark` and `demo` are invoked by no step of any job; the only execution of `validate` is in-process, through `cli.main(["validate"])` in `tests/python/test_research_api.py`, which pins its output by digest | `.github/workflows/ci.yml` parsed as YAML: every `run:` string, searched for the three subcommands — zero hits; the `study-catalogue` step runs `run --list` only |
| V3-03 | runtime reachability | Medium | the `ast` census calls 13 tracked files outside the package unreachable; `importlib.import_module` reaches 12 of them and pytest's collection log reaches 6, and the union is 13 of 13 | Phase 0's two probes, re-read here as a finding rather than a premise: the census prints `not_reachable: 13`, and no runtime reading is emitted by any committed instrument |
| V3-04 | process artifacts | Low | the untracked `tools/derive_requires.py` computes `REPO_ROOT = Path(__file__).parents[2]`, which is `/Users/jackson`, so every source path it builds is absent and it prints `base` for all 19 tasks — including the 14 whose trees import `matplotlib` | `uv run python -m tools.derive_requires --json` → 19 rows, `["base"]` in each; `pathlib.Path('tools/derive_requires.py').resolve().parents[2]` → `/Users/jackson` |
| V3-05 | documentation coherence | Low | three documents describe what `run --list` prints (`README.md` 105, `docs/reproducibility.md` 77, `CONTRIBUTING.md` 39) and all three describe a surface with no requirement column, because that is what the code prints | read at the line cited, not grepped |

**V3-01's measurement, because the remedy is only as good as this table.** The declaration cannot be derived
from the four-way split in a ledger entry; it has to come from each task's own import tree. Two probes were
run, and they disagree in a way worth recording:

1. **Import-time probe** — each task's module imported in a subprocess whose `sys.meta_path` raises
   `ModuleNotFoundError` for a named set of roots. Under `base` (all seven optional roots blocked) seven
   modules fail to import: `pricing_grid`, `mc_convergence`, `variance_reduction`, `portfolio_estimation_cost`,
   `stress_testing` on `matplotlib`; `var_backtesting`, `real_data_risk_study` on `scipy`.
2. **Execution probe** — Phase 0's own transcript (`build/v3-p0-surface.out`, gitignored) records **15**
   failures, eight of them `No module named 'matplotlib'`. The three extras beyond the import probe —
   `fourth_order_crossing_map`, `restrike_gamma_map`, `two_factor_error_bound` — import cleanly without
   matplotlib and fail later, from a plotting helper reached inside a function.

So an import-time-only reading under-declares by three tasks, and the derivation §5 asks for must walk the
whole tree rather than the import-time frontier. The measured union, root-by-root:

| extras | tasks |
|---|---|
| `plot` only | `pricing_grid`, `mc_convergence`, `variance_reduction`, `portfolio_estimation_cost`, `stress_testing`, `linearisation_error_bound`, `two_factor_error_bound`, `restrike_gamma_map`, `fourth_order_crossing_map`, `second_book_crossing_map`, `fifth_order_crossing_map`, `sixth_book_crossing_map` |
| `oracles` only | `pricing_vs_quantlib`, `monte_carlo_vs_analytic`, `path_dependent_vs_quantlib`, `optimisation_vs_oracles`, `real_data_risk_study` |
| `plot` and `oracles` | `var_backtesting` |
| `base` | `mc_speed` |

Fourteen tasks import matplotlib somewhere reachable; eight of them fail on it from a wheel and three of the
remaining six produce a figure of `not generated (matplotlib unavailable)` instead. That gap is the decision
the K6 contract change turns on, and it is recorded below rather than smoothed into the number.

**Decision, K6 — the widened `run --list` (recorded here because §5 calls it a decision, not a consequence).**
`requires` names the extras needed to reproduce a task's published artifact, not the minimum needed to exit 0.
A study whose figure degrades to a string when matplotlib is absent declares `plot`, because its committed
artifact carries a PNG that a bare run cannot reproduce; declaring `base` would make the list honest about
startability and dishonest about the artifact. The consequence is priced and accepted: a bare wheel will refuse
18 of 19 tasks instead of silently under-producing six of them, every refusal names the module and the install
line, and `--list` says which extra buys which task. The alternative — refusing nothing that would have limped
— was considered and rejected because the six would then keep writing artifacts that do not match the ones the
repository publishes.

**Two things this phase did not do, named so Phase 3 cannot inherit them silently.** The eight-lane read did
not touch the evidence chain beyond re-running the Phase 0 verifier reading, and it did not open the cost lane
past `pyproject.toml` (no dependency change is proposed, so the lane has no movement to price). `sixth_book_
crossing_map`'s `RuntimeError` is not a requirement defect and is not filed as one: it names the committed
sibling artifact it validates against, which is the acceptable failure shape of §15 #8, and K2 freezes that
path.

#### The liveness table at Phase 1

| # | law | precondition holds? | state |
|---|---|---|---|
| N1 | requirement truth | no — the declaration does not exist yet | ACTIVE, unexecuted; Phase 3 item 1 is its first run |
| N2 | advertised surface honesty | no — `run --list` prints no requirement | ACTIVE, unexecuted |
| N3 | lane contract | partly — the contract file does not exist; the `validate` gap is V3-02 | ACTIVE, unexecuted |
| N4 | no silence by count | yes — the census prints names, not totals | ACTIVE; `--check-ceilings` read at Phase 0 |
| N5 | declarations are checkable | no — V3-01 and V3-05 are both this shape | ACTIVE, unexecuted |
| N6 | runtime reachability | no — only the `ast` reading is committed | ACTIVE; V3-03 is its first run |
| N7 | plan equals log | yes — the plan rows are the three Phase 3 items | ACTIVE; audited at each close |
| N8 | no gate weakened | yes — the §7.1 suite is green at the tip | ACTIVE |
| N9 | plant liveness | yes — 183 plants declared, last sweep 183/183 per `REFACTOR_LEDGER.md` §9 | ACTIVE; re-run at Phase 5 on a clean tree |
| N10 | one re-run | yes — the evidence chain is frozen at 95 entries | ACTIVE; not run this series |
| N11 | facts precedence | yes — the leak list is a named exclusion in the collector | ACTIVE |
| N12 | baseline purity | yes — one vantage, one revision, one CI run read | ACTIVE |

#### Phase 2 — the approval this session runs under

The maintainer's instruction for this session is the handoff prompt that opened it, and its scope is quoted
rather than paraphrased: *"Execute **Phase 3 targeted fixes first** (three items), then proceed to Phases 4-5"*,
with Fix #1 = V2-24/V3-01 (`requires` derivation, widened `run --list`, declared-vs-actual guard, one plant),
Fix #2 = V2-29/V3-02 (the `validate` step and the CLI-surface guard), Fix #3 = V3-03 (the runtime reading).
Read against §9, that is a blanket approval for those three rows and nothing else: no push, release, PR or
comment is approved by it, and §0's one-scope-unit-per-session rule caps this session at the first of the
three. This entry is committed before any source file is touched, which is the order §0 requires.

**Owner per row, as §9 asks.** All three rows: this session, at the maintainer's direction. Priced locks
expected: K6 only (the widened list, with its own guard updated in the same commit), and K2 not at all —
`sixth_book_crossing_map`'s artifact path stays where it is.

---

### 2026-11-02, V3-01 fixed — the registry declares what each task needs, and a wheel that lacks it says so

**One finding, one commit.** V2-24 carried into V3 as V3-01: nineteen tasks advertised, four runnable from a
wheel, and fifteen failures naming no remedy. This commit adds the declaration, the widened `run --list` (K6's
priced contract change), the preemptive refusal, the guard that re-derives the declaration from each task's
import tree, one plant, and the three documents that described the old three-column list.

**What the declaration is, and what it is not.** `Task.requires` is a `frozenset` of names drawn from
`[project.optional-dependencies]`, and `EXTRA_MODULES` maps each extra to the modules it installs.
`requirement_label` prints `base` rather than a blank column, because the one column that exists to stop a
silent failure must not itself be able to look unmeasured. The semantic is *what reproduces the published
artifact*, not *what exits 0*: a study whose figure degrades to `not generated (matplotlib unavailable)` still
declares `plot`, because the committed artifact holds a PNG a bare run cannot produce. That decision was
priced in the Phase 1 entry and is unchanged here.

**The derivation, measured before it was written.** The corrected walker follows every `quantrisk.*` import
into the package at any nesting depth, and the two probes disagree in a way that mattered: `restrike_gamma_map`,
`fourth_order_crossing_map` and `two_factor_error_bound` import cleanly with matplotlib blocked and fail later,
so an import-time-only walker under-declares by three. The measured table, 19 rows:

| extras | count | tasks |
|---|---|---|
| `plot` only | 12 | `pricing_grid`, `mc_convergence`, `variance_reduction`, `portfolio_estimation_cost`, `linearisation_error_bound`, `two_factor_error_bound`, `stress_testing`, `restrike_gamma_map`, `fourth_order_crossing_map`, `second_book_crossing_map`, `fifth_order_crossing_map`, `sixth_book_crossing_map` |
| `oracles` only | 4 | `pricing_vs_quantlib`, `monte_carlo_vs_analytic`, `path_dependent_vs_quantlib`, `optimisation_vs_oracles` |
| `plot` and `oracles` | 2 | `var_backtesting`, `real_data_risk_study` |
| `base` | 1 | `mc_speed` |

**Correction to the Phase 1 entry's table.** That entry listed `real_data_risk_study` under `oracles` only.
The measurement above says `plot` as well: the task reaches matplotlib through a guarded figure call the first
walker did not follow, and the package's own `quantrisk.plotting` is where most of these studies meet it. The
Phase 1 table is left as written — superseded in date order — and this line is the supersession.

**The guard, and what makes it able to disagree.** `test_the_registry_declared_requirements_match_their_import_trees`
reads each task's module, follows `import`, `from … import …` and relative imports with the package anchor
computed from the file's own position, and compares the resulting extra set with the declaration in
**both** directions: an over-declaration would ask a reader to install what the task never touches, an
under-declaration is V2-24 itself. A third comparison keeps the mapping honest: any non-stdlib root the walk
reaches that is neither a base dependency from `pyproject.toml` nor named by an extra is refused, so a new
import cannot slip in unclassified. Both sides are printed for all nineteen tasks on every run.

**The installed-surface reading, taken on a wheel built from this tree and installed outside the checkout.**
Identity first, because the number means nothing without it: `quantrisk.__file__` =
`/private/tmp/v3-01-venv/lib/python3.12/site-packages/quantrisk/__init__.py`, `sys.prefix` =
`/private/tmp/v3-01-venv`, checkout path absent, version `1.9.0`. Then every id `run --list` printed, from
`/tmp/v3-01-neutral`:

- **1 ran**: `mc_speed`, the one task declaring `base`, writing
  `benchmarks/performance/results/monte_carlo_speed.json` and exiting 0.
- **18 refused**, each naming its declared extras, the absent modules and the install line, each exiting 1:
  `needs the plot extra: No module named 'matplotlib'` / `install it with: pip install 'quantrisk[plot]'`,
  and for the two-extra tasks `needs the oracles, plot extras: …` / `pip install 'quantrisk[oracles,plot]'`.
- **No refusal left anything behind**: `out-plot`, `out-or` and the eighteen `census/` roots do not exist
  after the sweep; only the successful run's directory does.

That is N2's first half measured in full — every advertised id either runs or names the extra it needs — and
its second half is *not* claimed here: no environment with `plot` and `oracles` installed was built in this
session, so "the declaration is sufficient to run each task" is unmeasured and belongs to the Phase 3
acceptance or the runner's own `benchmark-suite` job, which already installs `oracles` and executes all
nineteen.

**The cascade this one case cost, paid in the same commit.** Adding a pytest case moves the counted pair and
the plant count, exactly as §10 warns. Measured after the guard landed: 559 → **560** collected, the
oracle-free probe 490 → **491**, the plant inventory 183 → **184**. That moved twenty-two quotations across
`docs/reproducibility.md`, `docs/interview_defense.md`, `docs/limitations.md` and `paper/technical_report.tex`,
re-keyed the three claim-inventory gold lists in `test_artifact_metadata.py`, and invalidated five existing
plant anchors that pointed at the moved strings (`# 490 tests collected offline`, `and 559 pytest tests with
the validation`, `# 183/183 planted defects rejected`, `oracles installed, 490 collected without them`,
`# 559 pytest tests with the oracles extra here`) — all five re-keyed, and the anchor-uniqueness guard is what
caught them. Editing the `.tex` also broke the report's PDF binding, so `tools.build_report` re-rendered it:
6 sources, 1,005,924 bytes, `{"bundle": "b7f5ccc598b0", "pdf": "f06c296f6b6c"}`, and the three guards that
compare the PDF with its source are green again.

**Two instruments were retired rather than kept.** `tools/derive_requires.py` — the untracked script from the
previous session, V3-04 — is deleted: `REPO_ROOT = Path(__file__).parents[2]` resolved to `/Users/jackson`, so
it printed `base` for all nineteen tasks including the twelve that import matplotlib. A second measurement tool
would also have violated §4.1, which asks for one collector; the derivation lives in the guard, where it can
fail. `tools/verify_installed_surface`'s defaults moved with the contract: the study probe is now `mc_speed`
(the only `base` task, and the only one a bare wheel can still run) and the refusal probe is `pricing_grid`
(whose refusal is the new message rather than an accident of a missing fixture).

**Environment caveat, marked rather than smoothed.** The full suite printed **559 passed, 1 failed** in 221 s.
The failure is `test_a_restored_plant_cannot_be_read_back_from_a_stale_bytecode_cache`, and it is this
sandbox: `uv run python -c "import sys; print(sys.dont_write_bytecode)"` prints `True` here, so the test's own
control — a first import that must leave a `.pyc` beside the module — cannot hold. Nothing in this commit
touches bytecode handling; the lane is **unverified on this machine**, not green, and CI is where it gets its
reading. Everything else in the suite, `--check-ceilings` (184 declared plants, 19 registry sources, 8 keys at
their ceiling, 2 declared SKIP), `ruff`, `ruff format` (230 files) and `mypy` (74 files) is green.

**Not done, and why.** Fix #2 (V3-02, the `validate` step and the CLI-surface guard) and Fix #3 (V3-03, the
runtime-reachability reading) are not started: §0's one-scope-unit rule and the size of this one's cascade put
them past this session's boundary. The `oracles`-and-`plot` installed census is unmeasured, as above. No push
has happened: §14 makes a push an outward action needing per-case approval, and the handoff's "push after each
commit" is a plan, not that approval.

**The sweep, run after the commit on a clean tree** (N9: a plant cannot fire while its target carries
uncommitted edits). `--only registry-declares-a-study-that-needs-no-plot` printed `caught` and the summary
`1/1 planted defects were rejected by their guard.` The five re-keyed anchors were then run the same way, by
id, and printed `5/5 planted defects were rejected by their guard.` — so the re-key preserved what it touched
rather than silencing it, which is the failure mode a moved anchor would otherwise hide. The declaration count
in the Phase 1 liveness table (183) is now 184; the row is left as the reading of its own date.

**One gap this commit leaves open, recorded rather than papered over.** The refusal path itself has no pytest
guard. Its *input* is guarded — the declaration cannot drift from the import tree — but nothing in the suite
would redden if `command_run` stopped calling `unsatisfied_requirements`, because the only instrument that
executes the refusal against a real absence is `tools/verify_installed_surface --refusal pricing_grid`, and
that gate is declared dev-only (its ceiling key SKIPs on the runner by design). Closing it costs a new pytest
case, which costs the counted pair again — 560 → 561, three gold lists, five or six plant anchors, the report
PDF — for a mechanism this session measured on eighteen real tasks. Deferred deliberately, priced, and left
for the session that takes Fix #2, which already pays a count cascade for its own guard.

---

### 2026-11-02, V3-02 fixed — `validate` gets a runner home, and the guard compares the parser's whole surface

**The finding.** V2-29's "why it matters" cell said a build that breaks `validate` ships green. The Phase 0
reading narrowed it and this commit closes the narrowed form: the function was executed in process by a
digest-pinned test, and the *entry point* — `[project.scripts]`, the installed distribution, the packaged
environment — was executed by nothing. `.github/workflows/ci.yml` gains one step after `pytest`, in the job
that already installed the package from this tree:

```
- name: Validate installed CLI
  run: uv run quantrisk validate
```

**The guard, extended rather than added.** A new pytest case would have cost the counted pair again — 560 to
561, three gold lists, six plant anchors, the report PDF — for a reading that belongs inside a guard already
reading this workflow. `test_the_ci_lane_that_runs_the_guards_fetches_what_they_read` gained a clause that
takes the declared set from `quantrisk.cli.subcommands()` (the parser, not a second list), scrapes the
executed set from every `run:` line, and compares them in both directions. Its print on this tree:

```
cli declares ['benchmark', 'demo', 'run', 'validate']; the workflow executes ['run', 'validate']
```

`benchmark` and `demo` are declared in-process-only **with their reasons in the guard**, and the same clause
refuses a declaration that outlives its command, or one that stays behind after a step starts running it.

**The deflection, run before the plant was written.** Replacing the new step's command with
`uv run quantrisk --version` and re-running the guard printed:

```
the parser declares ['benchmark', 'demo', 'run', 'validate'] and the workflow executes ['run'];
declared, expected to run and absent: ['validate']; executed but declared in-process-only: []
```

The file was restored from a copy, and `git diff --stat` confirms the step is the only change on that path.

**The cascade.** Adding a plant moves the inventory 184 → **185**, which moves
`docs/interview_defense.md`'s `# 184/184 planted defects rejected` and re-keys the plant that anchors on that
line. No test-count movement: the guard was extended, not added, so the pair stays at **560/491**. The plant
`ci-lane-stops-validating-the-installed-cli` replaces the step's command with `--version`.

**What this does not prove yet.** The step has executed on no runner at the moment this entry is written; the
commit that carries it is not pushed. Until a run reads it, the lane's own verdict is unknown, and this entry
claims only what the local guard printed.

**The sweep, on a clean tree after that commit.** `--only ci-lane-stops-validating-the-installed-cli`
printed `caught` and `1/1 planted defects were rejected by their guard.`; the re-keyed
`docs-command-comment-counts-superseded-plants` printed the same. Both claims therefore have a guard that
fails without them, and the anchor this commit moved still points at a live defect.

---

### 2026-11-02, the two runs that read it — what each commit's verdict actually is

**Run `41453407921`, event `push`, tip `7007f19`, `completed success`.** Four jobs, all `success`:
`Format and static checks`; `Configure, build, C++ tests, Python tests`; `macOS native C++ and Python
parity`; `Benchmark suite against live oracles`. Three readings from it matter here:

- **The pytest lane printed `490 passed, 5 skipped in 231.94s`.** That is 495 nodes, and the arithmetic now
  closes with the moved numbers: the offline probe collects **491**, the four oracle-gated modules collapse
  into four records, and the fifth skip is the `latexmk` guard the Ubuntu runner cannot satisfy. Before this
  session the same line read `489 passed, 5 skipped` against a probe of 490; the extra case moved both sides.
- **The bytecode-cache plant passed on the runner.** It is the test this session's machine cannot run —
  `sys.dont_write_bytecode` is `True` in that sandbox — and the runner's pass is the confirmation that the
  local failure was the environment's and not the commit's. N12's rule applied: the lane was marked
  unverified here and green only where it ran.
- **The benchmark suite printed `19/19 executed and passed, 0 aggregated from disk, 0 failed, 0 skipped`** in
  a job that installs `--extra oracles` and carries `matplotlib` from the dev group. That is N2's second
  half, which the V3-01 entry explicitly did not claim: with both extras present, every one of the nineteen
  tasks starts and finishes, so the declaration names what is *missing* rather than excusing what is broken.

**Run `41459024242`, event `push`, tip `0e8b900`, `completed success`.** Same four jobs green, and the new
step executed: `Run uv run quantrisk validate` → `7/7 checks passed`. So V3-02's claim is now a reading about
a runner rather than about a guard: the console script that `[project.scripts]` publishes, resolved in the
environment the job installed from this tree, runs the identities and passes.

**What no run covers, stated rather than glossed.** `cancel-in-progress` means a push produces one run on its
tip, so `87207d4`, `6696059`, `1501bde` have no verdict of their own — they are ancestors of a green tip, not
individually verified — and `999af8d` shares `0e8b900`'s run. That is the V2 close-out's "cancelled run named
as cancelled" rule applied forward: a commit carried by a green tip inherits the tip's evidence and nothing
more.

**Where the liveness table stands after these runs.** N1 and N2 are satisfied by readings (the guard's
two-sided output, the bare-wheel census, the 19/19 suite); N3 is satisfied for the `validate` row and remains
open for the contract file §5 describes, which V3 has not written; N6, N7, N8, N9, N11, N12 keep the status
their Phase 1 rows recorded, with N9's plant count now 185. N10 — the one re-run — remains unexecuted in this
series, which is correct: no evidence category has moved.

---

### 2026-11-02, V3-03 fixed — the census keeps its verdict and gains two runtime readers

**The finding, restated as what it is.** `inspect_corpus` classifies a file as `not_reachable` when it
holds no `sys.path` bootstrap, no by-path load and no `quantrisk` import. That is a statement about static
import edges, and it was being read as a statement about liveness: thirteen files, every one of them reached
by something at runtime, and the thirteenth of them the collector that writes the census. The class name is
kept — renaming it would hide that the parser still holds one view — and a second reading is put beside it.

**What shipped.**

- `tools/inventory_orphan_code.py` gains `runtime_reachability`, built from two instruments that are named in
  the snapshot with their own controls: `import_probe` imports every dead file by the name a consumer would
  use, in one child interpreter, with `quantrisk` itself as the control; `pytest_collection` runs
  `pytest --collect-only -q -p no:cacheprovider` once and maps node ids back to files. The reading returns
  `ast_dead`, `import_reachable`, `pytest_collected`, `reached_by_neither`, `ast_dead_but_runtime_reaches`,
  both instruments' commands and both controls.
- `tools/refactor_ceilings.json` gains `runtime_reachability_gap`: the **residual** — files dead by the parser
  *and* by both runtime instruments — with `max: 0` and no `may_be_unmeasured`. A broken instrument yields no
  measurement, and this row does not excuse that, so the gate fails rather than skipping. The other
  direction, `ast_dead_but_runtime_reaches`, is printed and deliberately not counted: it is the finding this
  key exists for, not a budget to stay under. The file now holds eleven keys.
- `by_path_load_sites`' note says why a dynamic load is invisible to this census by construction, which is the
  sentence whose absence let this count reaching zero read as "those thirteen files are dead".
- The guard is a clause inside `test_the_ci_lane_that_runs_the_guards_fetches_what_they_read`, not a new case:
  the counted pair stays at **560/491** and the plant count pays the only movement (185 → **186**). The clause
  asserts the controls first — collection reached something, the probe's control import succeeded, the probe
  reached something — and the residual second, because an instrument that cannot say it measured anything is
  the failure mode, not a zero.

**The reading on this tree, printed by the census itself.**

```
orphan_inventory         {"installed_import": 33, "not_reachable": 13}
runtime_reachability     {"ast_dead": 13, "available": true, "import_reachable": 13,
                          "pytest_collected": 6, "reached_by_neither": 0}
```

Six of the thirteen are test modules pytest collects; `tests/python/conftest.py` is reached by import and
never by a node id, which is why the collection count is 6 and not 7. The six tools are reached by import —
including `tools/inventory_orphan_code.py` itself, whose only execution path is `-m tools.inventory_orphan_code`
and which therefore had no static edge for the census to see.

**Why two instruments and not one.** Import-by-name alone is unsound in the direction that matters: Phase 0
measured `test_second_book_crossing_map.py` failing with `ModuleNotFoundError: No module named
'test_two_factor_bound'`, because it reaches a sibling test by bare name and resolves only under pytest's path
insertion; the probe now inserts `tests/python` and reaches it, but the class of failure is real and silent.
Collection alone is blind to everything pytest does not collect. The union is the reading, and the word it
supports is *reachable*, not *executed* — nothing here proves a tool ran, only that nothing in the repository
is dead by every available reading.

**Two deflections, run before the plant was written.** Replacing the collection command with
`pytest --version` (a command that prints no node ids) reddened the guard with
`["pytest's collection reached no file at all"]`. Adding a tracked `docs/unreached_probe.py` with no importer
reddened it with `these files are called dead by the census and reached by neither runtime instrument, so a
deletion decision would be acting on one reading: ['docs/unreached_probe.py']`. Both were reverted; `git
status` after each showed only the three files this finding touches.

**Cost, measured.** The collector runs in 5.5 s end to end, up from roughly 1.5 s: one child interpreter and
one collect-only pass. `--check-ceilings` prints `ok runtime_reachability_gap: 0 against a ceiling of 0 due V3
Phase 3 item 3` beside the ten existing rows. No evidence category moved, so N10's single re-run stays
unexecuted and stays correct.

**Not done, and why.** No file was deleted: N6 does not say the thirteen are dead, it says a deletion now
needs this reading first, and no deletion is proposed. The `not_reachable` class is not renamed for the reason
above. And the reading is not a liveness claim — a tool that nothing invokes still counts as reachable here,
which is why `tools/generate_shim_stubs.py` remains a Phase 4 question rather than being closed by a zero.

**The sweep, on a clean tree after that commit.** `--only reachability-reading-drops-one-of-its-instruments`
printed `caught` and `1/1 planted defects were rejected by their guard.` — so the clause's residual assertion
has a defect that fires it, not merely a deflection that was seen once. The re-keyed
`docs-command-comment-counts-superseded-plants` printed `caught` as well, and the inventory now declares 186
plants. N6 moves from "ACTIVE, unexecuted" to satisfied by a reading: both instruments exist, the difference is
printed by name, and the ceilings gate refuses a residual above zero.

**The push that did not happen.** `676b7d3` and `15e09e0` are local only. Two attempts failed at the
transport, not at the remote: `fatal: unable to access …: CONNECT tunnel failed, response 502` and, on the
retry, `Error in the HTTP2 framing layer`. `gh api rate_limit` answered on the same machine, so the failure is
the git-over-HTTPS tunnel rather than a credential or a permission. The pushes were not retried a third time;
`origin/main` stands at `06ac057`, and these two commits have **no runner verdict** — they are not green by
inheritance and this line is the reason a later session must not assume otherwise. Everything they claim was
measured locally: the census reading, both deflections, the plant sweep, the full suite at `559 passed, 1
failed` (the bytecode plant this sandbox cannot run), and the ceilings gate at eleven keys.

**Run `41836020533`, event `push`, tip `02bf7a9`, `completed success`.** Four jobs green. The readings that
matter, and why each is a different claim from the local ones:

- **The lint job printed the new reading, and it is the same reading this machine produced.**
  `runtime_reachability {"ast_dead": 13, "available": true, "import_reachable": 13, "pytest_collected": 6,
  "reached_by_neither": 0}`, followed by `ok runtime_reachability_gap: 0 against a ceiling of 0 due V3 Phase 3
  item 3`. Two operating systems, two interpreter builds, one answer: the instrument is not measuring this
  laptop. That is the property a census needs and the one V2-05 lacked.
- **`490 passed, 5 skipped in 156.46s`** — unchanged from the previous run, which is the point: V3-03 extended a
  guard's loop and added no case, so the counted pair did not move.
- **`7/7 checks passed`** and **`19/19 executed and passed`** — the two V3-02/V3-01 readings hold at this tip as
  well, so the three fixes compose rather than merely coexist.

**What this run does not cover.** `676b7d3` and `15e09e0` reached the remote in the same push as `02bf7a9` and
share its single run; they are ancestors of a green tip, not individually verified. The push itself is now part
of the record: two transport failures on 2026-11-02 (`CONNECT tunnel failed, response 502`, then `Error in the
HTTP2 framing layer`), retried on 2026-11-04 and accepted on the first attempt, `06ac057..02bf7a9`.

---

### 2026-11-04, V3 Phase 4 — three audits, one finding, and the declaration that was a literal

**Audit 1, plan versus log.** The approved plan was three rows (V3-01, V3-02, V3-03). `git log
--oneline 79caa34..HEAD` enumerates **13** commits, and every one maps to a registered finding or a named step:

| commit | maps to |
|---|---|
| `4e85539` | V2 close-out addendum, carried into the range by the opening commit |
| `ed9db5a` | Phase 0 |
| `87207d4` | Phase 1 (five findings, K6 decision) |
| `6696059`, `1501bde`, `7007f19` | V3-01 |
| `999af8d`, `0e8b900` | V3-02 |
| `676b7d3`, `15e09e0`, `02bf7a9`, `efb8edd` | V3-03 |
| `06ac057` | the CI-record entry |

Difference: **empty**. No approved row went unexecuted, and no commit is an orphan. All five Phase 1 findings
are closed: V3-01, V3-02, V3-03 by the fixes above; V3-04 by deleting the broken instrument rather than
repairing it; V3-05 by re-deriving the three documents that described the old three-column list.

**Audit 2, diff-shaped laws.** Two of the twelve have predicates over a range, and both were run at this tip:

- **N7** — the table above, produced by comparing the approved rows with `git log`, not by memory.
- **N8** — `git diff 79caa34..HEAD` over `tests/` and `pyproject.toml`: 270 added lines, 8 removed, and
  **zero** added or removed `pytest.mark.skip` / `xfail` / `skipif` markers, **zero** tolerance-shaped
  constants (`tol=`, `atol=`, `rtol=`) added or removed. The suite got a new case and two extended guards; it
  did not lose a comparison.
- **N10** is not applicable and is recorded as such rather than as satisfied: `git diff --stat 79caa34..HEAD --
  evidence/ experiments/ benchmarks/` is empty, so no evidence category moved and the single re-run stays
  unspent.

**Audit 3, declarations versus measurements — and the finding it produced.** Every row in
`tools/refactor_ceilings.json` was walked for a comparison that can disagree with it. Ten had one: eight are
computed by the collector from the tree and gated by `--check-ceilings`, two are declared SKIP with their
verdicts in this ledger, and two of the eight also carry a pytest guard. The eleventh did not.

**V3-06.** `external_spend_usd` was `"external_spend_usd": 0` in `metrics()` — a literal the collector returned,
compared with a `max` of 0 that it could never exceed. A policy file asserting a budget and an instrument
echoing it: V2-27's shape exactly, in the one row whose whole purpose is to prove nothing was bought. The row
is replaced by `external_dependencies_added`, which set-differences pyproject's runtime and optional dependency
names against a `declared_dependencies` list in the same file, both directions, with `max: 0`. The measured set
is nine names and the declared set is the same nine, so the reading is
`{"added": [], "declared": 9, "measured": 9, "removed": []}`. The paid-call half of L12 has no static detector
and is named as a ledger reading rather than dressed as a number. A guard clause asserts both directions, and
the plant `project-adds-a-dependency-the-declaration-does-not-name` adds `requests` to the manifest to prove
the clause can fire.

**The liveness table after Phase 4.** N1, N2, N4, N5, N6, N7, N8 satisfied by readings taken in this session;
N3 satisfied for the `validate` row and open for the lane-contract file §5 describes, which V3 has not written;
N9 **partial** — the eight plants this series added or re-keyed were run by id and fired, but the full sweep
over 187 plants is Phase 5 work; N10 not applicable, as above; N11 and N12 hold, with N12's per-lane table
still to be assembled.

**Deliberately not done.** The full plant sweep; the refusal path's pytest guard (priced in the V3-01 entry);
the lane-contract file; and Phase 5's report, per-lane table and archival confirmation. None is blocked — each
is a scope unit this session did not open.

**The sweep, after that commit.** `--only project-adds-a-dependency-the-declaration-does-not-name` printed
`caught` and `1/1 planted defects were rejected by their guard.`, and the re-keyed
`docs-command-comment-counts-superseded-plants` printed the same. The declaration now has a defect that fires
its guard, which is what separates a policy row from a comment.

**Run `41840394202`, event `push`, tip `fdad068`, `completed success`.** Four jobs green, and the two readings
this session added are both in the lint job's output, on a runner, at this tip:

```
runtime_reachability     {"ast_dead": 13, "available": true, "import_reachable": 13,
                          "pytest_collected": 6, "reached_by_neither": 0}
external_dependencies    {"added": [], "declared": 9, "measured": 9, "removed": []}
ok      runtime_reachability_gap: 0 against a ceiling of 0 due V3 Phase 3 item 3
ok      external_dependencies_added: 0 against a ceiling of 0 due continuously
```

`490 passed, 5 skipped`, `7/7 checks passed`, `19/19 executed and passed` — the counted pair did not move,
because neither of the two fixes added a case. `ba09c20` shares this run with `fdad068` and is an ancestor of
a green tip rather than an individually verified commit, the same attribution the earlier entries record.

---

## V3 Phase 5 — the report, and the archival confirmation

**Revision and vantage.** `HEAD` = `origin/main` = `d502a61`, working tree clean, tag `v1.9.0` still at
`d9deb7f` (read from the API when the git tunnel refused, and read again here), `evidence/manifest.json`
verifying as **`Evidence is intact.`** with 95 entries. V3 opened at `79caa34`; **16 commits** carry it,
`ed9db5a` being the Phase 0 baseline the series inherited.

### 1. Evidence ledger

| id | verdict | the probe that decided it | closing commit |
|---|---|---|---|
| V3-01 | **fixed** | `run --list` prints a requirement per task; a wheel installed outside the checkout runs 1 of 19 and refuses the other 18 naming the extra and the install line; the declaration is re-derived from each task's import tree in both directions | `6696059` |
| V3-02 | **fixed** | `uv run quantrisk validate` is a CI step and printed `7/7 checks passed` on run `41459024242`; the guard compares the parser's four subcommands with the executed set in both directions | `999af8d` |
| V3-03 | **fixed** | the census prints `ast_dead 13, import_reachable 13, pytest_collected 6, reached_by_neither 0` on this machine and identically on the runner; `runtime_reachability_gap` is a ceiling key | `676b7d3` |
| V3-04 | **fixed by deletion** | the untracked `tools/derive_requires.py` resolved its root one directory too high and printed `base` for all nineteen tasks; deleted rather than repaired, because §4.1 asks for one collector | `6696059` |
| V3-05 | **fixed** | three documents described a three-column list; re-derived to four columns in the same commit as the contract change | `6696059` |
| V3-06 | **fixed** | Phase 4's third audit: `external_spend_usd` was the literal `0` in `metrics()`, a declaration nothing could disagree with; replaced by a dependency-set comparison whose reading is `{"added": [], "declared": 9, "measured": 9, "removed": []}` | `ba09c20` |

### 2. The liveness table, final

| # | law | state | the reading that decided it |
|---|---|---|---|
| N1 | requirement truth | **satisfied** | guard prints both sides for 19 tasks, both directions empty |
| N2 | advertised surface honesty | **satisfied** | 1 ran / 18 refused on a bare wheel at this tip; `19/19 executed and passed` on the runner with both extras |
| N3 | lane contract | **PARTIAL** | the `validate` row is satisfied and guarded; the contract file §5 asks for was never written |
| N4 | no silence by count | **satisfied** | every producer names its corpus; the sweep's own line names the 182 and the 5 |
| N5 | declarations are checkable | **satisfied for ceilings** | eleven rows, each with a comparison; the eleventh was V3-06 |
| N6 | runtime reachability | **satisfied** | both instruments exist, their difference is printed, and the ceiling refuses a residual above zero |
| N7 | plan equals log | **satisfied** | 13 commits enumerated, every one mapped, difference empty |
| N8 | no gate weakened | **satisfied** | zero skip/xfail and zero tolerance movements across the range |
| N9 | plant liveness | **VOID for the full-census form** | the sweep printed **182/187**; the five named exceptions pass 30/30 when run as the last thirty, and each passes alone. A single clean line was not obtained, and this row is not green |
| N10 | one re-run | **not applicable** | no evidence category moved; the re-run stays unspent |
| N11 | facts precedence | **satisfied** | `V3_PROMPT.md` was not edited this series, so its corpus is unchanged; the collector reading was re-run and agrees |
| N12 | baseline purity, per-lane provenance | **satisfied with two named exceptions** | the table below |

### 3. Ceilings final state — eleven keys

`bootstrap_sites_outside_package 0`, `by_path_load_sites 0`, `commands_not_module_path 0`,
`commands_unrunnable_from_the_root 0`, `external_dependencies_added 0`, `registry_parity_mismatch 0`,
`runtime_reachability_gap 0`, `tracked_files_outside_the_formatter_corpus 0`,
`tracked_python_files_in_no_static_check_bucket 0`; `installed_user_identity_mismatch` and
`plants_not_rejected_by_their_guard` declared SKIP with their reasons and their verdicts in this ledger.

**For the maintainer's review, three changes this series made to the policy asset rather than to code:** the
`external_spend_usd` row became `external_dependencies_added` (V3-06, a metric that could not fail became one
that can); `runtime_reachability_gap` was added with `max: 0` **and no `may_be_unmeasured`**, so a broken
instrument fails the gate instead of skipping; and `by_path_load_sites`' note now says why a dynamic load is
invisible to a static census. No ceiling was raised, no exemption was added, and the two SKIPs are the same two
V2 declared.

### 4. Deliberately not done

1. **The refusal path has no pytest guard.** Its input is guarded (the declaration cannot drift); nothing would
   redden if `command_run` stopped consulting it. Priced in the V3-01 entry, deferred to keep the counted pair
   still twice in one series.
2. **The lane-contract file does not exist.** §5 and N3 name it; V3 shipped the `validate` row of it inside a
   guard instead of a contract a reader can open. This is the largest gap the series leaves.
3. **The five full-census sweep failures are named, not diagnosed.** `tree-did-not-recover` for
   `experiment-results-the-evidence-freeze-never-saw`, `project-adds-a-dependency-the-declaration-does-not-name`,
   `reachability-reading-drops-one-of-its-instruments`, `ci-lane-stops-validating-the-installed-cli` and
   `registry-declares-a-study-that-needs-no-plot`. They pass 30/30 as the last thirty plants and each passes
   alone, so the failure lives in the long run's accumulated state rather than in the plants — but that is an
   inference from two readings, not a cause, and it is recorded as an open question rather than a dismissal.
4. **`tools/generate_shim_stubs.py` is reachable but nothing invokes it.** The runtime reading says it can be
   imported, not that anything runs it; whether it should exist is a V4 question.
5. **The `docs/` row of §5 ("the same five re-derived")** was paid only where a claim moved: three documents
   that describe `run --list`, and the report PDF that quotes the test counts. The other documents were read
   and their claims did not change, which this line records rather than claiming a re-derivation that did not
   happen.

### 5. Premises audit

1. **The advertised surface is false for an installed user — CLOSED.** At `d502a61`, a wheel built from this
   tree and installed outside the checkout gives `1 ran, 18 refused, 0 other`, and every refusal names the
   modules, the extra and the install line; with `plot` and `oracles` present the runner executes all nineteen.
   The residual is semantic, not silent: `plot` means "reproduce the published artifact", so a study whose
   figure would degrade still refuses rather than under-producing. That is the K6 decision, priced in Phase 1.
2. **Some gates execute nowhere the project names — CLOSED for the entry point, PARTIAL overall.** `validate`
   ran through `[project.scripts]` on two runners. `benchmark` and `demo` are declared in-process-only with
   reasons, which makes the omission a decision; the contract file that would hold that declaration for a
   reader does not exist.
3. **The audit instruments read source, not runtime — CLOSED for the census.** `runtime_reachability` gives the
   runtime reading beside the `ast` verdict, and the ceilings gate refuses a residual. The other instruments
   (`static_check_coverage`, `formatter_census`) read source because that is their subject; no claim of
   liveness is made from them.

### 6. Per-lane verification table

| lane | revision | environment | reading |
|---|---|---|---|
| `ruff check` | `d502a61` | local, macOS, Python 3.12.14 | `All checks passed!` |
| `ruff format --check` | `d502a61` | local | 230 files already formatted |
| `mypy python/quantrisk tools` | `d502a61` | local | 74 source files, no issues |
| clang-format | `d502a61` | runner `ubuntu-latest` | green in run `41841699451` |
| `cmake --preset ci`, build, `ctest` | `d502a61` | runner | green in run `41841699451` |
| `pytest` | `d502a61` | local | **559 passed, 1 failed** — the bytecode-cache plant, which this sandbox cannot run (`dont_write_bytecode`) |
| `pytest` | `d502a61` | runner `ubuntu-latest` | `490 passed, 5 skipped` |
| manifest verifier | `d502a61` | local | `Evidence is intact.` |
| `--check-ceilings` | `d502a61` | local | 11 keys, 9 at their ceiling, 2 SKIP |
| installed-surface proof | `d502a61` | `/tmp/v3-p5-venv`, outside the checkout | identity holds, list is the registry, `mc_speed` ran, `validate` 7/7, refusal named what it needed |
| bare-wheel census, 19 tasks | `d502a61` | same venv, cwd `/tmp/v3-p5-neutral` | 1 ran, 18 refused, 0 other, 1 artifact |
| mutation sweep | `d502a61` | local, clean tree | **182/187**; the five named in §4, passing 30/30 as the last thirty |

Two lanes are marked rather than green: the local pytest lane, for the reason in its cell, and the sweep,
because 182 is not 187.

### 7. Series handoff — what V4 must contain

1. **A lane contract as a file**, with `lanes_documented_vs_executed` as its reading, so N3 stops being a
   clause inside a guard.
2. **A mutation harness that can tell a crash from an objection.** `decide()` accepts any non-zero guard exit
   as a rejection; the eleven `tree-did-not-recover` results in the first census were guards erroring on a
   temp directory, not guards objecting. The same harness needs per-plant isolation that survives 187
   consecutive runs — §4's open question is the entry point.
3. **The with-extras installed census as its own reading**, rather than as a by-product of the benchmark job.
4. **The refusal path's pytest guard**, whose absence is the one place this series left a mechanism unguarded.
5. **The re-derivation of `docs/`** as a lane, not as three files that happened to quote a moved number.

### 8. Archival confirmation

- Tree clean at `d502a61`; `HEAD` equal to `origin/main` (read from the API when the tunnel refused).
- Every commit the series created is an ancestor of that tip; **CI was read for each tip** — `41453407921`
  (`7007f19`), `41459024242` (`0e8b900`), `41460928526` (`06ac057`), `41836020533` (`02bf7a9`),
  `41837439249` (`efb8edd`), `41840394202` (`fdad068`), `41841699451` (`d502a61`) — all `success`. Commits that
  shared a push with a tip are named as sharing it rather than credited individually.
- Tag `v1.9.0` = `d9deb7f`, unmoved; no release asset replaced; `evidence/manifest.json` intact at 95 entries.
- Registers, ledgers and documents re-counted against the artifacts they describe: 19 registry tasks, 187
  plants, 11 ceiling keys, 95 manifest entries, 230 formatter-tracked files, 560/491 pytest nodes.
- No stray instrument tracked: `tools/derive_requires.py` is deleted, and the two sweep wrappers live only in
  the gitignored `build/` tree.

### 9. 2026-11-05, post-report addendum — the CI reading for the report commit

**The gap this closes.** §8 was written at the vantage of `d502a61`, before the report commit existed. Its list
of seven successful runs therefore does not name the report commit `487bd19` itself. §16 item 8 asks for a CI
read for every commit in the range, and §15.5 forbids reading a cancelled run as green. This addendum is written
after the push, from tool readings only; it changes no source, lock, artifact, guard or policy asset.

**The approval for this case, recorded verbatim (§14).** The instruction that continued the session was
`继续`; the decision for this specific addendum and its push was `补记并推送（推荐）`. The push below is that
case and no other.

**Run `41858982944`, event `push`, head_sha `487bd19afa1d`, three attempts.**

| attempt | macOS native C++ and Python parity | the three ubuntu jobs | run conclusion |
|---|---|---|---|
| 1 | `cancelled`, 0 steps, `runner_name` empty, label `macos-15` | `success` | `failure` |
| 2, `gh run rerun --failed` | `cancelled`, 0 steps, `runner_name` empty | the same three `success` jobs carried forward | `failure` |
| 3, `gh run rerun --failed` | `success`, 14 steps, runner `GitHub Actions 1000009905`, label `macos-15` | the same three `success` jobs carried forward | `success`, updated `2026-11-05T05:12:27Z` |

The two cancelled attempts are named as cancelled and credited with nothing: the job never received a runner and
executed no step. The macOS lane's verification belongs to attempt 3, produced `2026-11-05T05:08:46Z` to
`05:12:27Z` on `macos-15`; the three ubuntu lanes belong to attempt 1, produced `2026-11-04T15:33:33Z` to
`15:41:14Z` on `ubuntu-latest` runners `1000009857`, `1000009858` and `1000009859`. That is the attribution
§16 item 8 asks for, rather than one green line for a run that did not execute all four jobs in one attempt.

**The four readings at this tip.**

| lane | runner / attempt | what the log printed |
|---|---|---|
| Format and static checks | `ubuntu-latest` / 1 | `All checks passed!`; `230 files already formatted`; `Success: no issues found in 74 source files`; `runtime_reachability {"ast_dead": 13, "import_reachable": 13, "pytest_collected": 6, "reached_by_neither": 0}`; `external_dependencies {"added": [], "declared": 9, "measured": 9, "removed": []}`; 11 ceiling keys, 9 `ok` and 2 `SKIP`; `Evidence is intact.` |
| Configure, build, C++ tests, Python tests | `ubuntu-latest` / 1 | `100% tests passed out of 204`; `490 passed, 5 skipped in 124.44s`; `7/7 checks passed` |
| Benchmark suite against live oracles | `ubuntu-latest` / 1 | `suite: 19/19 executed and passed, 0 aggregated from disk, 0 failed, 0 skipped, 287.2s total` |
| macOS native C++ and Python parity | `macos-15` / 3 | `100% tests passed out of 204`; `98 passed in 3.08s` |

**One caveat the report did not name, recorded rather than explained.** The benchmark job's own summary at this
tip prints `revision: 487bd19afa1d (working tree was dirty at run time)`, `Because the tree was dirty, these
artifacts describe uncommitted work.` and `Re-run on a clean tree before citing them.` The condition is emitted
by `tools/run_benchmark_suite.py:952` when `working_tree_dirty` is set. Its cause was not diagnosed in this
session and is not asserted here. The `19/19` line above is a count of executions, not a scientific figure from
that run, and no number from the job's generated artifacts is cited in this ledger.

**Archival re-check at `487bd19`, read after the retry.** `v1.9.0` = `d9deb7f`, unmoved; local `HEAD` =
`origin/main` = `487bd19afa1dd1d684d19ad29d04498b76aa0ecf` (the remote value read from the API); `git status
--porcelain` printed 0 lines before this edit. `evidence/manifest.json` was verified on the runner by the lint
job's `Evidence is intact.` No tag moved and no published asset was replaced.

**The local gates at this edit, and one transient they caught.** `ruff check .` → `All checks passed!`;
`ruff format --check .` → `230 files already formatted`; `mypy python/quantrisk tools` → `Success: no issues
found in 74 source files`; `--check-ceilings` → 11 keys, 9 `ok`, 2 `SKIP`; `verify_evidence_manifest` →
`Evidence is intact.`. The first ceilings reading instead printed
`VIOLATION tracked_files_outside_the_formatter_corpus: 1`, because the agent-local
`.workbuddy/memory/2026-11-05.md` is an untracked `.md` that the formatter walks while `git ls-files` does not
name it — the case `formatter_census()`'s docstring describes as "any file neither tracked nor ignored". That
directory was then made ignored in `.git/info/exclude`, a local untracked configuration rather than a repository
file, and the same gate printed `0`. No ceiling moved, no file joined the tracked corpus, and the runner never
has that path. `git status --short` at the commit shows this one modified file.

**Scope.** This is a post-series process commit, not a fourteenth V3 fix: §7's thirteen-commit enumeration and
N7's plan-versus-log comparison are readings of the V3 range that closed at `487bd19` and are unchanged. This
commit's own CI is read after the push and reported in the handoff rather than written into the file whose
content is fixed before that push — the same terminal-commit convention V2's close-out used.


---

📡 free trading signals — daily picks → [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
