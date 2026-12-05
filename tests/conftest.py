import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sudoku_gen.grid import Grid  # noqa: E402


def brute_force_count(puzzle: Grid, limit: int = 2) -> int:
    """Independent reference counter: Daphnée's backtracking solver (no SAT)."""
    from sudoku_gen.backtracking import count_solutions
    return count_solutions(puzzle, limit).count


def naive_count(puzzle: Grid, limit: int = 2) -> int:
    """Tiny unoptimised backtracker, used only to test the other solvers."""
    geo = puzzle.geo
    vals = list(puzzle.values)
    n = geo.n
    count = 0

    def candidates(i):
        used = {vals[p] for p in geo.peers[i]}
        return [v for v in range(1, n + 1) if v not in used]

    def rec():
        nonlocal count
        empties = [i for i, v in enumerate(vals) if not v]
        if not empties:
            count += 1
            return count >= limit
        i = min(empties, key=lambda j: len(candidates(j)))
        for v in candidates(i):
            vals[i] = v
            if rec():
                return True
        vals[i] = 0
        return False

    rec()
    return count
