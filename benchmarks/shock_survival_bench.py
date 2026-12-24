"""The shock-survival benchmark: measure the two arms and draw the comparison.

    uv run python benchmarks/shock_survival_bench.py

The computation lives in `quantrisk.service.shock` so the web service and this script produce
the same numbers from the same code; this file only chooses where the artifacts go and draws
them. Outputs:

* ``benchmarks/shock_survival/results/shock_survival.json`` -- the full payload, including the
  SHA-256 of both frozen sources and the measured per-check latency;
* ``benchmarks/shock_survival/results/shock_survival_equity.csv`` -- the two equity paths, so a
  reader can re-plot them without this script;
* ``docs/assets/shock_survival.svg`` -- the figure the README embeds.

Nothing here invents a number. Every value comes from replaying the frozen tape through the
shipped C++ pricing kernel and the shipped pre-trade guard; the script's only arithmetic is the
axis scaling matplotlib does.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS = REPO_ROOT / "benchmarks" / "shock_survival" / "results"
FIGURE = REPO_ROOT / "docs" / "assets" / "shock_survival.svg"

UNPROTECTED = "#c0392b"
PROTECTED = "#0f766e"
GRID = "#d7dee7"
TEXT = "#1f2933"
MUTED = "#5b6b7c"


def _svg(payload: dict[str, object], target: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    dates = payload["dates"]
    arms = payload["arms"]
    unprotected = arms["unprotected"]["equity"]
    protected = arms["protected"]["equity"]
    x = list(range(len(dates)))

    figure, axis = plt.subplots(figsize=(10.4, 5.0), dpi=180)
    figure.patch.set_facecolor("white")
    axis.set_facecolor("white")
    for spine in ("top", "right"):
        axis.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        axis.spines[spine].set_color(GRID)

    axis.plot(
        x[: len(unprotected)],
        unprotected,
        color=UNPROTECTED,
        lw=1.5,
        label="No guard: 6x notional, ruin",
    )
    axis.plot(
        x[: len(protected)],
        protected,
        color=PROTECTED,
        lw=1.8,
        label="Guard: VaR99 / ES95 / 2020 stress",
    )
    axis.set_xlim(0, len(dates) - 1)
    axis.set_ylim(0.0, max(protected + unprotected) * 1.06)
    top = axis.get_ylim()[1]

    for first, last, label in (
        (
            payload["episodes"]["covid_2020"]["first"],
            payload["episodes"]["covid_2020"]["last"],
            "COVID 2020",
        ),
        (
            payload["episodes"]["bear_2022"]["first"],
            payload["episodes"]["bear_2022"]["last"],
            "bear 2022",
        ),
    ):
        left = next((i for i, day in enumerate(dates) if day >= first), None)
        right = next((i for i, day in enumerate(dates) if day > last), len(dates) - 1)
        if left is not None and right > left:
            axis.axvspan(left, right, color="#eef2f7", zorder=0)
            axis.text(
                (left + right) / 2,
                top * 0.985,
                label,
                ha="center",
                va="top",
                fontsize=8,
                color=MUTED,
            )

    axis.axhline(1_000_000.0, color=MUTED, lw=0.8, ls=":")
    axis.set_ylabel("Account equity (USD)")
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1e6:.1f}M"))
    axis.set_xlabel("")
    ticks = list(range(0, len(dates), 126))
    axis.set_xticks(ticks)
    axis.set_xticklabels([dates[i][:7] for i in ticks], fontsize=8, color=MUTED)
    axis.tick_params(colors=MUTED, labelsize=8)
    axis.grid(axis="y", color=GRID, lw=0.6, alpha=0.7)
    axis.set_axisbelow(True)

    wreck = next((i for i, value in enumerate(unprotected) if value <= 0.0), None)
    if wreck is not None:
        axis.annotate(
            f"account wiped: {dates[wreck]}",
            xy=(wreck, 0.0),
            xytext=(wreck + 60, max(protected) * 0.55),
            fontsize=8,
            color=UNPROTECTED,
            arrowprops={"arrowstyle": "->", "color": UNPROTECTED, "lw": 0.9},
        )
    drawdown_pct = payload["arms"]["protected"]["max_drawdown"] * 100.0
    axis.text(
        0.28,
        0.03,
        (
            f"max drawdown  unprotected {payload['arms']['unprotected']['max_drawdown']:.0%}"
            f"  ·  guarded {drawdown_pct:.1f}%\n"
            f"VaR99 breaches  unprotected {payload['arms']['unprotected']['var99_breaches']}"
            f"  ·  guarded {payload['arms']['protected']['var99_breaches']}\n"
            f"guard compute  median {payload['latency']['median_microseconds']:.0f} µs"
            f"  ·  p95 {payload['latency']['p95_microseconds']:.0f} µs"
            f"  ({payload['latency']['iterations']} checks)"
        ),
        transform=axis.transAxes,
        va="bottom",
        ha="left",
        fontsize=8.5,
        color=TEXT,
        bbox={"facecolor": "white", "edgecolor": GRID, "boxstyle": "round,pad=0.4"},
    )
    axis.legend(loc="lower right", frameon=False, fontsize=8.5)
    figure.tight_layout()
    target.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(target, format=target.suffix.lstrip("."), bbox_inches="tight")
    plt.close(figure)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--figure", type=Path, default=FIGURE)
    arguments = parser.parse_args(argv)

    from quantrisk.riskengine.engine import data_root
    from quantrisk.service.shock import load_tape, replay

    tape = load_tape(data_root())
    payload = replay(tape)

    out: Path = arguments.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "shock_survival.json").write_text(
        json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    with (out / "shock_survival_equity.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["date", "unprotected_equity", "protected_equity"])
        unprotected = payload["arms"]["unprotected"]["equity"]
        protected = payload["arms"]["protected"]["equity"]
        for index, day in enumerate(payload["dates"]):
            writer.writerow(
                [
                    day,
                    f"{unprotected[index]:.2f}" if index < len(unprotected) else "",
                    f"{protected[index]:.2f}" if index < len(protected) else "",
                ]
            )

    _svg(payload, arguments.figure)

    for arm in ("unprotected", "protected"):
        data = payload["arms"][arm]
        print(
            f"{arm:>12}  final {data['final_equity']:>12,.0f}  "
            f"maxDD {data['max_drawdown']:>6.2%}  breaches {data['var99_breaches']:>3}  "
            f"ruin {str(data['ruined']):>5}  breaker days {data['breaker_days']:>3}  "
            f"reductions {data['reductions']:>4}"
        )
    guarded = payload["arms"]["protected"]
    print(
        f"guard latency  median {guarded['median_compute_microseconds']:.1f} µs  "
        f"p95 {guarded['p95_compute_microseconds']:.1f} µs  "
        f"over {guarded['guarded_sessions']} sessions"
    )
    print(f"wrote {out / 'shock_survival.json'}")
    print(f"wrote {out / 'shock_survival_equity.csv'}")
    print(f"wrote {arguments.figure}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
