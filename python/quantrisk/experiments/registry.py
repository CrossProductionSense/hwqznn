# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""The one task registry: what can run, where its artifact is, and how it is invoked.

`REFACTOR_PROMPT.md` §5 D3 makes this table the source of truth for runnable work, and D4-prime
makes the recorded reproduction command *derived* rather than typed: an entry names its module, and
the command is the canonical prefix plus that module. A hand-typed command is refused at
construction, because a string nobody generated is exactly how 43 of this repository's 95 frozen
commands came to name a file that does not exist.

Three rules make the table worth having. An entry validates itself (§5 D3-prime): unknown keys
cannot appear on a dataclass, an unknown category is a build failure, and `absorbed=True` asserts
that the module is importable here. An entry declares the extra its artifact needs (`requires`), so
a wheel can say what is missing instead of raising a bare `ModuleNotFoundError` three frames into a
study. And the table is a literal, never a directory scan: a registry assembled by globbing would
share its source with the filesystem side of the parity test in
`tests/python/test_task_registry_parity.py`, and a two-sided guard computed from one list proves
nothing.
"""

from __future__ import annotations

import argparse
import importlib.util
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quantrisk.checkout import checkout_root

REGISTRY_VERSION = "2"
COMMAND_PREFIX = "uv run python -m "

# V3-01 / V2-24. `[project.optional-dependencies]` is the only place this distribution says what
# an extra installs, and until V3 nothing connected that declaration to the tasks that need it: a
# wheel advertised nineteen studies, four ran, and the other fifteen failed with a bare
# `ModuleNotFoundError` that named no remedy. The mapping below is the connection, and it is
# deliberately one-directional -- an extra names the *modules* it provides, and a task names the
# *extras* it needs, so neither table can be derived from the other by looking at itself.
EXTRA_MODULES: dict[str, tuple[str, ...]] = {
    "plot": ("matplotlib",),
    "oracles": ("scipy", "statsmodels", "QuantLib", "pypfopt", "cvxpy", "sklearn"),
}


def requirement_label(task: Task) -> str:
    """What `run --list` prints for one task: `base`, or the extras it needs, alphabetised.

    `base` is a word rather than an empty column on purpose. A blank cell reads as "not measured",
    and the one column that exists to stop a silent failure should not itself be able to look
    unmeasured.
    """
    return "+".join(sorted(task.requires)) if task.requires else "base"


def unsatisfied_requirements(task: Task) -> list[tuple[str, str]]:
    """Every (extra, module) pair a task declares whose module this environment cannot import.

    An extra is the unit of installation, so a declared extra counts as satisfied only when *all*
    the modules it provides resolve. That is stricter than "the one module this task imports" and
    deliberately so: the extra is what the user is told to install, and an environment carrying
    half of it is an environment the declaration does not describe.
    """
    missing: list[tuple[str, str]] = []
    for extra in sorted(task.requires):
        missing.extend(
            (extra, module) for module in EXTRA_MODULES[extra] if not module_resolves(module)
        )
    return missing


CATEGORIES = frozenset(
    {
        "correctness_benchmark",
        "performance_benchmark",
        "statistical_experiment",
    }
)

EXPERIMENTS = "experiments"
BENCHMARKS = "benchmarks"
PACKAGE_DIR = "python/quantrisk"


def canonical_command(module: str) -> str:
    """The one spelling of how a task is run, generated from its module path."""
    return f"{COMMAND_PREFIX}{module}"


def module_resolves(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def artifact_path(task: Task, out: Path | None = None) -> Path:
    """The published artifact of one task, under the root it is given.

    A study writes *here* rather than to a filename of its own, so the path the registry declares
    and the path the code produces cannot disagree -- which is the half of D3 that a directory
    alone leaves open.
    """
    root = checkout_root() if out is None else Path(out)
    return root / task.artifact


def results_directory(task: Task, out: Path | None = None) -> Path:
    """Where one task's artifacts land: its published path, under the root it is given.

    `--out` names a directory to treat as the repository root, so a replay in a temporary tree
    writes `tmp/experiments/<task>/results/…` and the layout a reviewer diffs against is the
    published one. With no `--out` the root is the checkout the working tree is in; there is no
    third answer, and none is guessed.
    """
    return artifact_path(task, out).parent


def parse_out(argv: Sequence[str], *, description: str = "") -> Path | None:
    """Read the one flag every published study accepts.

    Kept here rather than in each study because 14 copies of an argparse block is 14 chances for
    the flag to mean something slightly different in one of them, and `--out` is the flag the
    installed-user and the temporary-tree proofs both turn on.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="treat this directory as the repository root; required outside a checkout",
    )
    return parser.parse_args(argv).out


@dataclass(frozen=True)
class Task:
    """One runnable unit: its current source, its destination module, its artifact, its category.

    `source` is the path the unit is reachable at today; `module` is the dotted path it will be
    reachable at once absorbed. `absorbed` is flipped by the commit that moves the unit, and it is
    the flag that turns "this module exists" from a hope into an assertion.

    `requires` is the extra set this task needs to reproduce its published artifact. It is a
    declaration, not a derivation: `tests/python/test_task_registry_parity.py` re-derives the set
    from the task's own import tree and refuses an entry that disagrees in either direction, which
    is why a task that starts importing `scipy` cannot keep saying `plot` and stay green.
    """

    task_id: str
    source: str
    module: str
    artifact: str
    category: str
    requires: frozenset[str] = frozenset()
    absorbed: bool = False
    command: str | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        validate_task(self)

    @property
    def invocation(self) -> str:
        return canonical_command(self.module)

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "source": self.source,
            "module": self.module,
            "artifact": self.artifact,
            "category": self.category,
            "requires": sorted(self.requires),
            "command": self.invocation,
            "absorbed": self.absorbed,
        }


def validate_task(task: Task) -> None:
    """D3-prime: refuse an entry that cannot be honoured, at the moment it is declared."""
    if not task.task_id or not task.task_id.isidentifier():
        raise ValueError(f"task_id {task.task_id!r} is not a usable identifier")
    if task.category not in CATEGORIES:
        raise ValueError(
            f"{task.task_id}: category {task.category!r} is not one the evidence ledger knows "
            f"({sorted(CATEGORIES)})"
        )
    for field_name in ("source", "module", "artifact"):
        value = getattr(task, field_name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{task.task_id}: {field_name} must be a non-empty string")
    if not task.module.startswith(f"quantrisk.{EXPERIMENTS}.") and not task.module.startswith(
        f"quantrisk.{BENCHMARKS}."
    ):
        raise ValueError(
            f"{task.task_id}: module {task.module!r} is outside the layout "
            "this registry serves (quantrisk.experiments.* or quantrisk.benchmarks.*)"
        )
    if task.command is not None and task.command != canonical_command(task.module):
        raise ValueError(
            f"{task.task_id}: canonical invocation must be generated from the module path; "
            f"refusing the typed command {task.command!r}"
        )
    if not isinstance(task.requires, frozenset):
        raise ValueError(
            f"{task.task_id}: requires must be a frozenset of extra names, got "
            f"{type(task.requires).__name__}"
        )
    unknown = sorted(set(task.requires) - set(EXTRA_MODULES))
    if unknown:
        raise ValueError(
            f"{task.task_id}: requires {unknown}, which [project.optional-dependencies] does not "
            f"declare ({sorted(EXTRA_MODULES)}); an undeclared extra is a remedy nobody can install"
        )
    if task.absorbed and not module_resolves(task.module):
        raise ValueError(f"{task.task_id} claims to be absorbed but {task.module} does not resolve")


def _task(**kwargs: Any) -> Task:
    return Task(**kwargs)


def _study(
    task_id: str,
    directory: str,
    artifact: str,
    *,
    requires: frozenset[str] = frozenset(),
    absorbed: bool = False,
) -> Task:
    """A published study, named by its directory in both layouts the lane moves between."""
    package = f"{PACKAGE_DIR}/{EXPERIMENTS}/{directory}"
    return _task(
        task_id=task_id,
        source=(f"{package}/__main__.py" if absorbed else f"{EXPERIMENTS}/{directory}/run.py"),
        module=f"quantrisk.{EXPERIMENTS}.{directory}",
        artifact=f"{EXPERIMENTS}/{directory}/results/{artifact}",
        category="statistical_experiment",
        requires=requires,
        absorbed=absorbed,
    )


def _benchmark(
    task_id: str,
    suite: str,
    script: str,
    artifact: str,
    *,
    requires: frozenset[str] = frozenset(),
    absorbed: bool = False,
) -> Task:
    package = f"{PACKAGE_DIR}/{BENCHMARKS}/{suite}/{script}.py"
    return _task(
        task_id=task_id,
        source=package if absorbed else f"{BENCHMARKS}/{suite}/{script}.py",
        module=f"quantrisk.{BENCHMARKS}.{suite}.{script}",
        artifact=f"{BENCHMARKS}/{suite}/results/{artifact}",
        category="correctness_benchmark",
        requires=requires,
        absorbed=absorbed,
    )


TASKS: tuple[Task, ...] = (
    _benchmark(
        "pricing_vs_quantlib",
        "quantlib",
        "pricing_validation",
        "pricing_vs_quantlib.json",
        requires=frozenset({"oracles"}),
        absorbed=True,
    ),
    _benchmark(
        "monte_carlo_vs_analytic",
        "quantlib",
        "monte_carlo_validation",
        "monte_carlo_validation.json",
        requires=frozenset({"oracles"}),
        absorbed=True,
    ),
    _benchmark(
        "path_dependent_vs_quantlib",
        "quantlib",
        "path_dependent_validation",
        "path_dependent_vs_quantlib.json",
        requires=frozenset({"oracles"}),
        absorbed=True,
    ),
    _benchmark(
        "optimisation_vs_oracles",
        "pyportfolioopt",
        "optimisation_validation",
        "optimisation_vs_oracles.json",
        requires=frozenset({"oracles"}),
        absorbed=True,
    ),
    _task(
        task_id="mc_speed",
        source="python/quantrisk/benchmarks/performance/monte_carlo_speed.py",
        module=f"quantrisk.{BENCHMARKS}.performance.monte_carlo_speed",
        artifact="benchmarks/performance/results/monte_carlo_speed.json",
        category="performance_benchmark",
        absorbed=True,
    ),
    _study(
        "pricing_grid",
        "pricing_validation",
        "summary.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "mc_convergence",
        "monte_carlo_convergence",
        "summary.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "variance_reduction",
        "variance_reduction",
        "summary.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "var_backtesting",
        "var_backtesting",
        "var_backtesting_validation.json",
        requires=frozenset({"plot", "oracles"}),
        absorbed=True,
    ),
    _study(
        "portfolio_estimation_cost",
        "portfolio_optimization",
        "portfolio_optimisation_study.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "linearisation_error_bound",
        "linearisation_error_bound",
        "linearisation_error_bound.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "two_factor_error_bound",
        "two_factor_error_bound",
        "two_factor_bound.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "stress_testing",
        "stress_testing",
        "stress_testing_study.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "real_data_risk_study",
        "real_data_risk_study",
        "real_data_risk_study.json",
        requires=frozenset({"plot", "oracles"}),
        absorbed=True,
    ),
    _study(
        "restrike_gamma_map",
        "restrike_gamma_map",
        "restrike_gamma_map.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "fourth_order_crossing_map",
        "fourth_order_crossing_map",
        "fourth_order_crossing_map.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "second_book_crossing_map",
        "second_book_crossing_map",
        "second_book_crossing_map.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "fifth_order_crossing_map",
        "fifth_order_crossing_map",
        "fifth_order_crossing_map.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
    _study(
        "sixth_book_crossing_map",
        "sixth_book_crossing_map",
        "sixth_book_crossing_map.json",
        requires=frozenset({"plot"}),
        absorbed=True,
    ),
)

TASKS_BY_ID: dict[str, Task] = {task.task_id: task for task in TASKS}

# The order absorption must follow, derived from the sibling-study loads measured in Phase 1
# (finding V2-02): a study that imports a published sibling cannot be absorbed before it. The
# parity test refuses a sequence that is not a permutation of TASKS, so an entry added here
# without an order entry goes red rather than being absorbed in a sequence that breaks its input.
ABSORPTION_ORDER: tuple[str, ...] = (
    "stress_testing",
    "restrike_gamma_map",
    "fourth_order_crossing_map",
    "second_book_crossing_map",
    "fifth_order_crossing_map",
    "sixth_book_crossing_map",
    "two_factor_error_bound",
    "pricing_grid",
    "mc_convergence",
    "variance_reduction",
    "var_backtesting",
    "portfolio_estimation_cost",
    "linearisation_error_bound",
    "real_data_risk_study",
    "pricing_vs_quantlib",
    "monte_carlo_vs_analytic",
    "path_dependent_vs_quantlib",
    "optimisation_vs_oracles",
    "mc_speed",
)


def tasks_in_absorption_order() -> Sequence[Task]:
    if sorted(ABSORPTION_ORDER) != sorted(TASKS_BY_ID):
        raise ValueError(
            "ABSORPTION_ORDER is not a permutation of TASKS; missing "
            f"{sorted(set(TASKS_BY_ID) - set(ABSORPTION_ORDER))}, "
            f"extra {sorted(set(ABSORPTION_ORDER) - set(TASKS_BY_ID))}"
        )
    return [TASKS_BY_ID[task_id] for task_id in ABSORPTION_ORDER]
