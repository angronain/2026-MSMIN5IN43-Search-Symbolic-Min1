"""Independent verifier for generated Sudoku puzzles.

This module deliberately imports **nothing** from the rest of ``sudoku_gen``:
no Grid class, no SAT encoding, no human solver, no backtracking adapter.  It
re-reads the puzzle and its claimed solution as plain strings and re-checks
every constraint from the rules of Sudoku, so a bug in the generator cannot
hide itself by being repeated in the checker.

Checks, in order:

1. format:         length n*n with n = box_rows * box_cols, legal symbols;
2. clues:          no value appears twice in a row, column or box;
3. solution:       complete, every row / column / box is a permutation of 1..n;
4. agreement:      the solution keeps every clue of the puzzle;
5. uniqueness:     an exhaustive search (its own simple DFS) finds exactly
                   one solution, and it is the claimed one.

Usage::

    python -m sudoku_gen.verifier PUZZLE [SOLUTION]
    python -m sudoku_gen.verifier --csv benchmark_results/results.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from typing import Dict, List, Optional, Tuple

SYMBOLS = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _parse(s: str) -> List[int]:
    out = []
    for ch in s.strip():
        if ch in ".0":
            out.append(0)
        elif ch.upper() in SYMBOLS:
            out.append(SYMBOLS.index(ch.upper()) + 1)
        elif ch.isspace():
            continue
        else:
            raise ValueError(f"illegal character {ch!r}")
    return out


def _box_shape(n: int, box: Optional[Tuple[int, int]]) -> Tuple[int, int]:
    if box:
        return box
    r = int(math.isqrt(n))
    while r > 1 and n % r:
        r -= 1
    return r, n // r


def _units(n: int, br: int, bc: int) -> List[List[int]]:
    rows = [[r * n + c for c in range(n)] for r in range(n)]
    cols = [[r * n + c for r in range(n)] for c in range(n)]
    boxes = [[(R + i) * n + (C + j) for i in range(br) for j in range(bc)]
             for R in range(0, n, br) for C in range(0, n, bc)]
    return rows + cols + boxes


def _count_solutions(vals: List[int], n: int, units: List[List[int]],
                     limit: int = 2) -> Tuple[int, Optional[List[int]]]:
    """Plain DFS on the most constrained cell; stops after ``limit`` solutions."""
    peers = [set() for _ in vals]
    for u in units:
        for i in u:
            peers[i].update(u)
    for i in range(len(vals)):
        peers[i].discard(i)
    grid = list(vals)
    found: List[List[int]] = []

    def options(i):
        return set(range(1, n + 1)) - {grid[p] for p in peers[i]}

    def dfs() -> None:
        if len(found) >= limit:
            return
        best, best_opts = -1, None
        for i, v in enumerate(grid):
            if not v:
                o = options(i)
                if best_opts is None or len(o) < len(best_opts):
                    best, best_opts = i, o
                    if len(o) <= 1:
                        break
        if best < 0:
            found.append(list(grid))
            return
        for v in sorted(best_opts):
            grid[best] = v
            dfs()
            grid[best] = 0
            if len(found) >= limit:
                return

    dfs()
    return len(found), (found[0] if found else None)


def verify(puzzle: str, solution: Optional[str] = None,
           box: Optional[Tuple[int, int]] = None, check_unique: bool = True) -> Dict:
    """Return a report dict; ``report["ok"]`` is True only if every check passes."""
    rep: Dict = {"ok": False, "errors": []}
    try:
        p = _parse(puzzle)
        s = _parse(solution) if solution else None
    except ValueError as e:
        rep["errors"].append(str(e))
        return rep
    n = math.isqrt(len(p))
    if n * n != len(p) or n < 1:
        rep["errors"].append(f"length {len(p)} is not a square")
        return rep
    br, bc = _box_shape(n, box)
    if br * bc != n:
        rep["errors"].append(f"box {br}x{bc} does not tile a {n}x{n} grid")
        return rep
    if any(v > n for v in p) or (s and any(v > n for v in s)):
        rep["errors"].append(f"value larger than {n}")
        return rep
    units = _units(n, br, bc)
    rep.update(size=n, box=[br, bc], clues=sum(1 for v in p if v))

    # 2. clues do not conflict
    for u in units:
        seen = [p[i] for i in u if p[i]]
        if len(seen) != len(set(seen)):
            rep["errors"].append("clues repeat a value in a row, column or box")
            break
    rep["clues_consistent"] = not rep["errors"]

    # 3-4. the claimed solution
    if s is not None:
        if len(s) != len(p):
            rep["errors"].append("solution and puzzle have different sizes")
        else:
            full = set(range(1, n + 1))
            rep["solution_valid"] = all(set(s[i] for i in u) == full for u in units)
            rep["solution_keeps_clues"] = all(not a or a == b for a, b in zip(p, s))
            if not rep["solution_valid"]:
                rep["errors"].append("solution breaks a row, column or box")
            if not rep["solution_keeps_clues"]:
                rep["errors"].append("solution changes a clue")

    # 5. uniqueness by exhaustive search
    if check_unique and rep["clues_consistent"]:
        count, first = _count_solutions(p, n, units, 2)
        rep["solutions_found"] = count
        rep["unique"] = count == 1
        if count == 0:
            rep["errors"].append("puzzle has no solution")
        elif count > 1:
            rep["errors"].append("puzzle has several solutions")
        elif s is not None and first != s:
            rep["errors"].append("the unique solution differs from the claimed one")
    rep["ok"] = not rep["errors"]
    return rep


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sudoku_gen.verifier",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("puzzle", nargs="?")
    ap.add_argument("solution", nargs="?")
    ap.add_argument("--csv", help="CSV with 'puzzle' and 'solution' columns (benchmark output)")
    ap.add_argument("--box", help="box shape ROWSxCOLS")
    a = ap.parse_args(argv)
    box = tuple(int(x) for x in a.box.lower().split("x")) if a.box else None
    if a.csv:
        with open(a.csv, newline="") as fh:
            rows = list(csv.DictReader(fh))
        bad = 0
        for k, r in enumerate(rows):
            rep = verify(r["puzzle"], r.get("solution"), box)
            if not rep["ok"]:
                bad += 1
                print(json.dumps({"row": k, **rep}))
        print(f"{len(rows) - bad}/{len(rows)} puzzles verified "
              f"(clues consistent, solution valid, exactly one solution)")
        return 1 if bad else 0
    if not a.puzzle:
        ap.error("give a puzzle or --csv")
    rep = verify(a.puzzle, a.solution, box)
    print(json.dumps(rep))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
