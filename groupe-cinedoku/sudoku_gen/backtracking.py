"""Adapter around Daphnée's backtracking solver (:mod:`sudoku_gen.solveur`).

Her solver is an exact MRV backtracking search on bitmasks that knows nothing
about SAT or human techniques.  We use it as the *independent* second opinion
everywhere a non-SAT solver is needed:

* certification: uniqueness is proved by SAT *and* confirmed by backtracking;
* calibration: the number of search nodes is the "temps de résolution"
  difficulty measure of the benchmark;
* tests: reference solution counter.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from .grid import Geometry, Grid
from .solveur import Geometrie, count_solutions as _count

# Plain backtracking explodes on large sparse grids; above this size the
# cross-check is skipped (SAT remains the proof).
MAX_BACKTRACK_SIZE = 9


@lru_cache(maxsize=16)
def geometrie(geo: Geometry) -> Geometrie:
    return Geometrie(geo.box_rows, geo.box_cols)


@dataclass
class BacktrackResult:
    count: int                 # solutions found (stops at limit)
    solution: Optional[Grid]   # first solution
    nodes: int                 # search nodes visited
    time: float                # seconds


def count_solutions(puzzle: Grid, limit: int = 2) -> BacktrackResult:
    t0 = time.perf_counter()
    n, first, nodes = _count(list(puzzle.values), geometrie(puzzle.geo), limit=limit)
    dt = time.perf_counter() - t0
    sol = Grid(puzzle.geo, first) if first is not None else None
    return BacktrackResult(n, sol, nodes, dt)


def is_unique(puzzle: Grid) -> bool:
    return count_solutions(puzzle, 2).count == 1


def supported(puzzle: Grid) -> bool:
    return puzzle.geo.n <= MAX_BACKTRACK_SIZE
