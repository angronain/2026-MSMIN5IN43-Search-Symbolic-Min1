"""Simple baseline generator, and the comparison bench against our method.

The baseline is the textbook generator found in most tutorials:

1. fill an empty grid by randomised backtracking;
2. visit the cells in random order and blank each one if the puzzle stays
   unique, uniqueness being checked by counting solutions with Daphnée's
   backtracking solver (stop at 2) -- no SAT, no proof object;
3. "difficulty" = number of clues only: stop removing once the clue count of
   the level is reached (easy 40, medium 34, hard 30, expert 27, master: as
   few as possible, for 9x9; scaled with the grid area for other sizes).

The comparison runs the baseline, an ablation of our generator (SAT proof but
random removal order, no calibration retries) and our full generator on the
same targets, then grades *all* outputs with the same reference human solver
and checks them with the independent verifier.  Outputs: ``comparison.csv``,
``comparison.json`` and ``comparison.png``.
"""

from __future__ import annotations

import csv
import json
import os
import random
import statistics as st
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from . import backtracking
from .generator import Generator, GeneratorConfig, parse_difficulty
from .grid import DIFFICULTY_NAMES, Geometry, Grid
from .human import Rating, rate
from .verifier import verify

# clue counts targeted by the baseline for a 9x9 grid
BASELINE_CLUES_9 = {"easy": 40, "medium": 34, "hard": 30, "expert": 27, "master": 0}


def random_full_grid_bt(geo: Geometry, rng: random.Random) -> Grid:
    """Randomised backtracking fill of an empty grid."""
    n = geo.n
    vals = [0] * geo.ncells
    peers = geo.peers

    def fill(i: int) -> bool:
        if i == len(vals):
            return True
        used = {vals[p] for p in peers[i]}
        opts = [v for v in range(1, n + 1) if v not in used]
        rng.shuffle(opts)
        for v in opts:
            vals[i] = v
            if fill(i + 1):
                return True
        vals[i] = 0
        return False

    fill(0)
    return Grid(geo, vals)


@dataclass
class BaselinePuzzle:
    puzzle: Grid
    solution: Grid
    target: str
    elapsed: float
    checks: int          # uniqueness checks performed
    check_time: float    # seconds spent in those checks
    rating: Optional[Rating] = None


def generate_baseline(difficulty="medium", size: int = 9,
                      seed: Optional[int] = None) -> BaselinePuzzle:
    target = parse_difficulty(difficulty)
    geo = Geometry(size)
    rng = random.Random(seed)
    floor = round(BASELINE_CLUES_9[target] * geo.ncells / 81)
    t0 = time.perf_counter()
    solution = random_full_grid_bt(geo, rng)
    puzzle = solution.copy()
    cells = list(range(geo.ncells))
    rng.shuffle(cells)
    checks, check_time = 0, 0.0
    for i in cells:
        if puzzle.num_clues <= floor:
            break
        keep = puzzle.values[i]
        puzzle.values[i] = 0
        r = backtracking.count_solutions(puzzle, 2)
        checks += 1
        check_time += r.time
        if r.count != 1:
            puzzle.values[i] = keep
    return BaselinePuzzle(puzzle, solution, target, time.perf_counter() - t0,
                          checks, check_time)


# ---------------------------------------------------------------------------
# Comparison bench
# ---------------------------------------------------------------------------
METHODS = ("baseline", "sat_random", "ours")
METHOD_LABELS = {
    "baseline": "Baseline: backtracking + random removal + clue count",
    "sat_random": "Ablation: SAT proof, random removal, no calibration",
    "ours": "Our generator: SAT proof + guided removal + calibration",
}
METHOD_COLORS = {"baseline": "#b4b2ab", "sat_random": "#86b6ef", "ours": "#104281"}


def _run_ours(target: str, size: int, seed: int, ablation: bool) -> Dict:
    cfg = GeneratorConfig(size=size, difficulty=target, seed=seed)
    if ablation:
        cfg.strategy = "random"
        cfg.max_attempts = 1
        cfg.harden_iters = 0
    res = Generator(cfg).generate_one()
    calls = max(res.sat["calls"], 1)
    return dict(puzzle=res.puzzle, solution=res.solution, elapsed=res.elapsed,
                checks=res.sat["calls"], check_ms=res.sat["time"] * 1000 / calls,
                rating=res.rating)


def run_comparison(per_level: int = 20, size: int = 9, seed: int = 2026,
                   out_dir: str = "benchmark_results", plot: bool = True,
                   verbose: bool = True) -> Dict:
    os.makedirs(out_dir, exist_ok=True)
    rows: List[Dict] = []
    for target in DIFFICULTY_NAMES:
        for k in range(per_level):
            s = seed + k
            for method in METHODS:
                if method == "baseline":
                    b = generate_baseline(target, size, s)
                    out = dict(puzzle=b.puzzle, solution=b.solution, elapsed=b.elapsed,
                               checks=b.checks,
                               check_ms=b.check_time * 1000 / max(b.checks, 1),
                               rating=rate(b.puzzle, b.solution))
                else:
                    out = _run_ours(target, size, s, ablation=method == "sat_random")
                rep = verify(out["puzzle"].to_string(), out["solution"].to_string())
                r: Rating = out["rating"]
                rows.append(dict(
                    method=method, target=target, seed=s, rated=r.name, level=r.level,
                    matched=r.name == target, score=r.score, clues=out["puzzle"].num_clues,
                    gen_time=out["elapsed"], checks=out["checks"],
                    check_ms=out["check_ms"], verified=rep["ok"],
                    puzzle=out["puzzle"].to_string()))
            if verbose:
                last = rows[-3:]
                print(f"{target:7s} #{k + 1:2d}  " + "  ".join(
                    f"{x['method']}: {x['rated']:7s} {x['clues']:2d}c {x['gen_time']:.2f}s"
                    for x in last), flush=True)

    with open(os.path.join(out_dir, "comparison.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    summary: Dict = {"per_level": per_level, "size": size, "seed": seed, "methods": {}}
    for m in METHODS:
        rs = [r for r in rows if r["method"] == m]
        summary["methods"][m] = {
            "label": METHOD_LABELS[m],
            "n": len(rs),
            "verified_unique": sum(r["verified"] for r in rs),
            "on_target": sum(r["matched"] for r in rs),
            "on_target_per_level": {lv: sum(r["matched"] for r in rs if r["target"] == lv)
                                    for lv in DIFFICULTY_NAMES},
            "measured_levels_per_target": {
                lv: {x: sum(1 for r in rs if r["target"] == lv and r["rated"] == x)
                     for x in DIFFICULTY_NAMES} for lv in DIFFICULTY_NAMES},
            "clues_mean_per_level": {lv: round(st.mean(r["clues"] for r in rs
                                                       if r["target"] == lv), 1)
                                     for lv in DIFFICULTY_NAMES},
            "min_clues": min(r["clues"] for r in rs),
            "gen_time_median_s": round(st.median(r["gen_time"] for r in rs), 3),
            "gen_time_total_s": round(sum(r["gen_time"] for r in rs), 2),
            "uniqueness_check_ms_median": round(st.median(r["check_ms"] for r in rs), 3),
        }
    with open(os.path.join(out_dir, "comparison.json"), "w") as fh:
        json.dump(summary, fh, indent=2)
    if plot:
        plot_comparison(rows, summary, out_dir)
    return summary


def plot_comparison(rows: List[Dict], summary: Dict, out_dir: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from .bench import GRID_INK, INK, INK_2, _style

    levels = list(DIFFICULTY_NAMES)
    per = summary["per_level"]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8), facecolor="white")
    width = 0.26
    xs = range(len(levels))

    ax = axes[0]
    for j, m in enumerate(METHODS):
        vals = [100 * summary["methods"][m]["on_target_per_level"][lv] / per for lv in levels]
        bars = ax.bar([x + (j - 1) * width for x in xs], vals, width,
                      color=METHOD_COLORS[m], label=METHOD_LABELS[m])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f}", ha="center",
                    fontsize=7.5, color=INK_2)
    ax.set_xticks(list(xs), levels)
    ax.set_ylim(0, 112)
    _style(ax, "Grids on target level (%)", "% graded at the requested level")

    ax = axes[1]
    for j, m in enumerate(METHODS):
        vals = [summary["methods"][m]["clues_mean_per_level"][lv] for lv in levels]
        ax.bar([x + (j - 1) * width for x in xs], vals, width, color=METHOD_COLORS[m])
    ax.set_xticks(list(xs), levels)
    _style(ax, "Mean number of clues", "clues")

    ax = axes[2]
    for j, m in enumerate(METHODS):
        vals = [st.median(r["gen_time"] for r in rows if r["method"] == m and r["target"] == lv)
                for lv in levels]
        ax.bar([x + (j - 1) * width for x in xs], vals, width, color=METHOD_COLORS[m])
    ax.set_xticks(list(xs), levels)
    _style(ax, "Median generation time per grid", "seconds")

    handles, labels = axes[0].get_legend_handles_labels()
    leg = fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, fontsize=9)
    for t in leg.get_texts():
        t.set_color(INK_2)
    n = len(rows) // len(METHODS)
    fig.suptitle(f"Baseline vs our generator on {n} targets each "
                 f"({per} per level, same seeds, same reference grader)",
                 x=0.01, ha="left", fontsize=13, color=INK)
    fig.tight_layout(rect=(0, 0.08, 1, 0.94))
    fig.savefig(os.path.join(out_dir, "comparison.png"), dpi=150)
    plt.close(fig)
