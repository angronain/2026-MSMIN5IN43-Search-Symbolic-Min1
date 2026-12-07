"""Benchmark: generate N certified puzzles across the five levels and measure them.

For every puzzle we record the generation cost and two *independent*
difficulty measures:

* the human-technique grade (level + weighted score, :mod:`sudoku_gen.human`);
* the effort of reference solvers that know nothing about techniques:
  Daphnée's backtracking solver (:mod:`sudoku_gen.solveur`: nodes and time to
  solve, nodes to solve *and* prove uniqueness) and a fresh SAT solve
  (conflicts / decisions / wall time).

Outputs (in ``out_dir``): ``results.csv``, ``summary.json``,
``puzzles.txt`` and the matplotlib figures ``difficulty_distribution.png``
and ``solver_effort_vs_score.png``.
"""

from __future__ import annotations

import csv
import json
import os
import statistics as st
import time
from typing import Dict, List, Optional

from .generator import Generator, GeneratorConfig
from .grid import DIFFICULTY_NAMES, Grid
from . import backtracking
from .sat import SatStats, solve
from .verifier import verify

# Ordinal single-hue ramp (light -> dark = easy -> master), validated for
# monotone lightness and >= 2:1 contrast of the lightest step on white.
LEVEL_COLORS = ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"]
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID_INK = "#e4e3df"


def backtrack_nodes(puzzle: Grid) -> int:
    """Search nodes for Daphnée's backtracking solver to solve the puzzle."""
    return backtracking.count_solutions(puzzle, 1).nodes


def _spearman(xs: List[float], ys: List[float]) -> float:
    def ranks(a):
        order = sorted(range(len(a)), key=lambda i: a[i])
        r = [0.0] * len(a)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and a[order[j + 1]] == a[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r

    rx, ry = ranks(xs), ranks(ys)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else 0.0


def run_benchmark(n: int = 100, size: int = 9, symmetry: str = "none",
                  seed: int = 2026, out_dir: str = "benchmark_results",
                  levels: Optional[List[str]] = None, plot: bool = True,
                  verbose: bool = True) -> Dict:
    levels = levels or list(DIFFICULTY_NAMES)
    os.makedirs(out_dir, exist_ok=True)
    rows: List[Dict] = []
    t_start = time.perf_counter()
    for k in range(n):
        target = levels[k % len(levels)]
        cfg = GeneratorConfig(size=size, difficulty=target, symmetry=symmetry,
                              seed=seed + k)
        res = Generator(cfg).generate_one()
        p = res.puzzle
        sat = SatStats()
        t0 = time.perf_counter()
        sol = solve(p, stats=sat)
        sat_ms = (time.perf_counter() - t0) * 1000
        assert sol == res.solution
        bt1 = backtracking.count_solutions(p, 1)   # time to solve
        bt2 = backtracking.count_solutions(p, 2)   # solve + prove uniqueness
        assert bt1.solution == res.solution and bt2.count == 1
        verified = verify(p.to_string(), res.solution.to_string(),
                          (p.geo.box_rows, p.geo.box_cols), check_unique=size <= 9)["ok"]
        row = dict(
            idx=k, target=target, rated=res.rating.name, level=res.rating.level,
            matched=res.matched, score=res.rating.score, hardest=res.rating.hardest,
            guesses=res.rating.guesses, clues=p.num_clues, gen_time=res.elapsed,
            attempts=res.attempts, sat_calls=res.sat["calls"],
            removals_tried=res.removals_tried, removals_accepted=res.removals_accepted,
            certified=bool(res.certificate and res.certificate.ok),
            verified=verified,
            bt_nodes=bt1.nodes, bt_solve_ms=bt1.time * 1000,
            bt_proof_nodes=bt2.nodes, bt_unique=bt2.count == 1, sat_solve_ms=sat_ms,
            sat_conflicts=sat.conflicts, sat_decisions=sat.decisions,
            puzzle=p.to_string(), solution=res.solution.to_string(), seed=seed + k,
        )
        rows.append(row)
        if verbose:
            print(f"[{k + 1:3d}/{n}] {target:7s} -> {row['rated']:7s} "
                  f"clues={row['clues']:3d} score={row['score']:6.0f} "
                  f"bt={row['bt_nodes']:7d} t={row['gen_time']:.2f}s "
                  f"{'OK' if row['certified'] else 'CERT-FAIL'}", flush=True)
    total = time.perf_counter() - t_start

    with open(os.path.join(out_dir, "results.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out_dir, "puzzles.txt"), "w") as fh:
        fh.write(f"# {n} generated {size}x{size} puzzles: target level, clues, puzzle\n")
        for r in rows:
            fh.write(f"{r['target']}\t{r['clues']}\t{r['puzzle']}\n")

    summary = {
        "n": n, "size": size, "symmetry": symmetry, "seed": seed,
        "total_time_s": round(total, 2),
        "certified": sum(r["certified"] for r in rows),
        "matched_target": sum(r["matched"] for r in rows),
        "independent_verifier_ok": sum(r["verified"] for r in rows),
        "backtracking_confirms_unique": sum(r["bt_unique"] for r in rows),
        "spearman_score_vs_bt_nodes": round(_spearman(
            [r["score"] for r in rows], [r["bt_nodes"] for r in rows]), 3),
        "spearman_level_vs_bt_nodes": round(_spearman(
            [r["level"] for r in rows], [r["bt_nodes"] for r in rows]), 3),
        "per_level": {},
    }
    for lv in levels:
        rs = [r for r in rows if r["target"] == lv]
        if not rs:
            continue
        summary["per_level"][lv] = {
            "count": len(rs),
            "matched": sum(r["matched"] for r in rs),
            "clues_mean": round(st.mean(r["clues"] for r in rs), 1),
            "clues_range": [min(r["clues"] for r in rs), max(r["clues"] for r in rs)],
            "score_median": round(st.median(r["score"] for r in rs), 1),
            "gen_time_median_s": round(st.median(r["gen_time"] for r in rs), 3),
            "gen_time_max_s": round(max(r["gen_time"] for r in rs), 3),
            "bt_nodes_median": st.median(r["bt_nodes"] for r in rs),
            "bt_solve_ms_median": round(st.median(r["bt_solve_ms"] for r in rs), 3),
            "bt_proof_nodes_median": st.median(r["bt_proof_nodes"] for r in rs),
            "sat_solve_ms_median": round(st.median(r["sat_solve_ms"] for r in rs), 3),
            "attempts_mean": round(st.mean(r["attempts"] for r in rs), 2),
            "hardest_techniques": sorted({r["hardest"] for r in rs}),
        }
    with open(os.path.join(out_dir, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=2)
    if plot:
        plot_results(rows, out_dir, levels)
    return summary


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------
def _style(ax, title: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=11, color=INK, pad=8)
    ax.set_ylabel(ylabel, color=INK_2, fontsize=9)
    ax.tick_params(colors=INK_2, labelsize=8.5, length=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID_INK)
    ax.yaxis.grid(True, color=GRID_INK, linewidth=0.8)
    ax.set_axisbelow(True)


def _box_with_points(ax, data: List[List[float]], labels: List[str], log: bool = False):
    import random as _r
    jit = _r.Random(0)
    bp = ax.boxplot(data, widths=0.5, patch_artist=True, showfliers=False,
                    medianprops=dict(color=INK, linewidth=1.5),
                    whiskerprops=dict(color=INK_2, linewidth=1),
                    capprops=dict(color=INK_2, linewidth=1))
    for patch, col in zip(bp["boxes"], LEVEL_COLORS):
        patch.set(facecolor=col, alpha=0.35, edgecolor=col, linewidth=1)
    for k, (ys, col) in enumerate(zip(data, LEVEL_COLORS), start=1):
        xs = [k + jit.uniform(-0.16, 0.16) for _ in ys]
        ax.scatter(xs, ys, s=16, color=col, edgecolor="white", linewidth=0.6, zorder=3)
    ax.set_xticks(range(1, len(labels) + 1), labels)
    if log:
        ax.set_yscale("log")
        _plain_log_ticks(ax.yaxis)


def _plain_log_ticks(axis) -> None:
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
    axis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    axis.set_minor_formatter(NullFormatter())


def plot_results(rows: List[Dict], out_dir: str, levels: List[str]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    by = {lv: [r for r in rows if r["target"] == lv] for lv in levels}
    labels = [f"{lv}\n(n={len(by[lv])})" for lv in levels]

    fig, axes = plt.subplots(2, 2, figsize=(12, 8.5), facecolor="white")
    _box_with_points(axes[0, 0], [[r["score"] for r in by[lv]] for lv in levels], labels)
    _style(axes[0, 0], "Human-technique score by target level", "weighted technique score")

    _box_with_points(axes[0, 1], [[r["clues"] for r in by[lv]] for lv in levels], labels)
    _style(axes[0, 1], "Clue count by target level", "clues")

    _box_with_points(axes[1, 0], [[max(r["gen_time"], 1e-3) for r in by[lv]] for lv in levels],
                     labels, log=True)
    _style(axes[1, 0], "Generation time (incl. certification)", "seconds (log)")

    # Confusion matrix: target vs measured level
    ax = axes[1, 1]
    m = [[sum(1 for r in by[t] if r["rated"] == rl) for rl in levels] for t in levels]
    ax.imshow(m, cmap=matplotlib.colors.LinearSegmentedColormap.from_list(
        "seq", ["#ffffff", "#cde2fb", "#5598e7", "#104281"]), aspect="auto")
    vmax = max(max(row) for row in m) or 1
    for i, row in enumerate(m):
        for j, v in enumerate(row):
            if v:
                ax.text(j, i, str(v), ha="center", va="center", fontsize=10,
                        color="white" if v > vmax * 0.55 else INK)
    ax.set_xticks(range(len(levels)), levels)
    ax.set_yticks(range(len(levels)), levels)
    ax.set_xlabel("measured level (reference human solver)", color=INK_2, fontsize=9)
    ax.set_ylabel("target level", color=INK_2, fontsize=9)
    ax.set_title("Calibration: target vs measured", loc="left", fontsize=11, color=INK, pad=8)
    ax.tick_params(colors=INK_2, labelsize=8.5, length=0)
    for s in ax.spines.values():
        s.set_visible(False)

    n = len(rows)
    ok = sum(r["certified"] for r in rows)
    hit = sum(r["matched"] for r in rows)
    fig.suptitle(f"Benchmark of {n} generated {int(len(rows[0]['puzzle']) ** 0.5)}x"
                 f"{int(len(rows[0]['puzzle']) ** 0.5)} puzzles: {ok}/{n} proved unique, "
                 f"{hit}/{n} on target", x=0.01, ha="left", fontsize=13, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(os.path.join(out_dir, "difficulty_distribution.png"), dpi=150)
    plt.close(fig)

    # Independent solver effort vs human score
    fig, ax = plt.subplots(figsize=(8, 5.2), facecolor="white")
    for lv, col in zip(levels, LEVEL_COLORS):
        rs = by[lv]
        ax.scatter([r["score"] for r in rs], [r["bt_nodes"] for r in rs], s=28, color=col,
                   edgecolor="white", linewidth=0.8, label=lv, zorder=3)
    ax.set_xscale("log")
    ax.set_yscale("log")
    _plain_log_ticks(ax.xaxis)
    _plain_log_ticks(ax.yaxis)
    _style(ax, "Backtracking effort (Daphnée's solver) grows with human difficulty",
           "backtracking nodes to solve (log)")
    ax.xaxis.grid(True, color=GRID_INK, linewidth=0.8)
    ax.set_xlabel("human-technique score (log)", color=INK_2, fontsize=9)
    rho = _spearman([r["score"] for r in rows], [r["bt_nodes"] for r in rows])
    ax.text(0.01, 0.97, f"Spearman ρ = {rho:.2f}", transform=ax.transAxes,
            va="top", color=INK_2, fontsize=9)
    leg = ax.legend(title="target level", frameon=False, fontsize=8.5, title_fontsize=9,
                    loc="lower right")
    for t in leg.get_texts():
        t.set_color(INK_2)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "solver_effort_vs_score.png"), dpi=150)
    plt.close(fig)
