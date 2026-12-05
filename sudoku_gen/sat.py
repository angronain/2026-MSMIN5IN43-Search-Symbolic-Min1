"""SAT encoding of Sudoku and SAT-based uniqueness proofs (python-sat).

Encoding (Simonis 2005 / Lynce & Ouaknine "extended encoding"):
    x(r, c, v) is true  <=>  cell (r, c) holds value v.
    * every cell holds at least one value and at most one value
    * every unit (row / column / box) contains every value at least once
      and at most once
Both the "definedness" and the redundant "uniqueness" constraints are kept:
the redundant half lets unit propagation alone solve most easy puzzles.

Uniqueness
----------
A puzzle P with a known solution S is uniquely solvable iff

        CNF(P)  AND  NOT(S)                         is UNSAT

where NOT(S) is the *blocking clause* OR_{cells} -x(r, c, S[r][c]).  When the
solution is not known we iterate: solve, add the blocking clause of the model,
solve again ... until UNSAT or ``limit`` models were found.  An UNSAT answer is
a proof of uniqueness; with ``proof=True`` the solver additionally emits a DRAT
refutation that an external checker (``drat-trim``) can verify.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations
from typing import Dict, List, Optional, Tuple

from pysat.solvers import Solver

from .grid import Geometry, Grid

DEFAULT_SOLVER = "cd19"      # CaDiCaL 1.9.5: fast incremental solving with assumptions
PROOF_SOLVER = "g4"          # Glucose 4: supports DRAT proof logging


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def var(geo: Geometry, r: int, c: int, v: int) -> int:
    """DIMACS variable for 'cell (r, c) = v' (v in 1..n)."""
    n = geo.n
    return (r * n + c) * n + v


def decode(geo: Geometry, lit: int) -> Tuple[int, int, int]:
    x = lit - 1
    n = geo.n
    return x // (n * n), (x // n) % n, x % n + 1


def _exactly_one(lits: List[int]) -> List[List[int]]:
    clauses = [list(lits)]
    clauses.extend([-a, -b] for a, b in combinations(lits, 2))
    return clauses


@lru_cache(maxsize=16)
def base_cnf(geo: Geometry) -> Tuple[Tuple[int, ...], ...]:
    """Clauses shared by every puzzle of this geometry (cached)."""
    n = geo.n
    clauses: List[List[int]] = []
    # each cell: exactly one value
    for r in range(n):
        for c in range(n):
            clauses += _exactly_one([var(geo, r, c, v) for v in range(1, n + 1)])
    # each unit: each value exactly once
    for unit in geo.units:
        for v in range(1, n + 1):
            clauses += _exactly_one([var(geo, i // n, i % n, v) for i in unit])
    return tuple(tuple(c) for c in clauses)


def clue_literals(grid: Grid) -> List[int]:
    return [var(grid.geo, r, c, v) for r, c, v in grid.clues()]


def blocking_clause(solution: Grid, free_only_of: Optional[Grid] = None) -> List[int]:
    """Clause forbidding ``solution``.

    If ``free_only_of`` is a puzzle, only its empty cells are used: clue cells
    are forced anyway, so the shorter clause is equivalent and propagates faster.
    """
    geo = solution.geo
    n = geo.n
    out = []
    for i, v in enumerate(solution.values):
        if free_only_of is not None and free_only_of.values[i]:
            continue
        out.append(-var(geo, i // n, i % n, v))
    return out


def model_to_grid(geo: Geometry, model: List[int]) -> Grid:
    g = Grid.empty(geo)
    n = geo.n
    for lit in model:
        if lit > 0 and lit <= n * n * n:
            r, c, v = decode(geo, lit)
            g.values[r * n + c] = v
    return g


@dataclass
class SatStats:
    calls: int = 0
    time: float = 0.0
    conflicts: int = 0
    decisions: int = 0
    propagations: int = 0

    def add(self, solver: Solver, dt: float) -> None:
        self.calls += 1
        self.time += dt
        try:
            st = solver.accum_stats() or {}
        except Exception:  # some back-ends do not expose statistics
            st = {}
        self.conflicts = st.get("conflicts", self.conflicts)
        self.decisions = st.get("decisions", self.decisions)
        self.propagations = st.get("propagations", self.propagations)

    def as_dict(self) -> Dict[str, float]:
        return dict(calls=self.calls, time=self.time, conflicts=self.conflicts,
                    decisions=self.decisions, propagations=self.propagations)


# ---------------------------------------------------------------------------
# Solving and counting
# ---------------------------------------------------------------------------
def _new_solver(geo: Geometry, name: str = DEFAULT_SOLVER, **kw) -> Solver:
    s = Solver(name=name, **kw)
    s.append_formula(base_cnf(geo))
    return s


def solve(puzzle: Grid, solver_name: str = DEFAULT_SOLVER,
          stats: Optional[SatStats] = None) -> Optional[Grid]:
    """Return one solution of ``puzzle`` or None if it has none."""
    with _new_solver(puzzle.geo, solver_name) as s:
        t0 = time.perf_counter()
        ok = s.solve(assumptions=clue_literals(puzzle))
        if stats is not None:
            stats.add(s, time.perf_counter() - t0)
        return model_to_grid(puzzle.geo, s.get_model()) if ok else None


def count_solutions(puzzle: Grid, limit: int = 2, solver_name: str = DEFAULT_SOLVER,
                    stats: Optional[SatStats] = None) -> Tuple[int, List[Grid]]:
    """Enumerate up to ``limit`` solutions by iterated blocking clauses.

    Returns ``(count, solutions)``; ``count < limit`` means the enumeration was
    exhaustive (the final call was UNSAT), so ``count == 1`` with ``limit >= 2``
    is a proof of uniqueness.
    """
    sols: List[Grid] = []
    with _new_solver(puzzle.geo, solver_name) as s:
        for lit in clue_literals(puzzle):
            s.add_clause([lit])
        while len(sols) < limit:
            t0 = time.perf_counter()
            ok = s.solve()
            if stats is not None:
                stats.add(s, time.perf_counter() - t0)
            if not ok:
                break
            sol = model_to_grid(puzzle.geo, s.get_model())
            sols.append(sol)
            s.add_clause(blocking_clause(sol, free_only_of=puzzle))
    return len(sols), sols


def has_unique_solution(puzzle: Grid, solver_name: str = DEFAULT_SOLVER) -> bool:
    return count_solutions(puzzle, 2, solver_name)[0] == 1


# ---------------------------------------------------------------------------
# Incremental oracle used during generation
# ---------------------------------------------------------------------------
class UniquenessOracle:
    """Incremental uniqueness checker for puzzles derived from one solution S.

    The solver is loaded once with ``base CNF + blocking_clause(S)``; checking a
    candidate puzzle P is then a single call ``solve(assumptions = clues(P))``:

        UNSAT -> no solution other than S  -> P is unique   (proof)
        SAT   -> the model is a second solution (counter-example)

    This makes each retrieval step of the generator a proved step, at the cost
    of one incremental SAT call.
    """

    def __init__(self, solution: Grid, solver_name: str = DEFAULT_SOLVER):
        if not solution.is_valid_solution():
            raise ValueError("oracle needs a complete, valid solution")
        self.solution = solution
        self.geo = solution.geo
        self.stats = SatStats()
        self._s = _new_solver(self.geo, solver_name)
        self._s.add_clause(blocking_clause(solution))
        self.last_counterexample: Optional[Grid] = None

    def is_unique(self, puzzle: Grid) -> bool:
        if not puzzle.agrees_with(self.solution):
            raise ValueError("puzzle clues disagree with the oracle solution")
        t0 = time.perf_counter()
        sat = self._s.solve(assumptions=clue_literals(puzzle))
        self.stats.add(self._s, time.perf_counter() - t0)
        if sat:
            self.last_counterexample = model_to_grid(self.geo, self._s.get_model())
            return False
        self.last_counterexample = None
        return True

    def close(self) -> None:
        self._s.delete()

    def __enter__(self) -> "UniquenessOracle":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Final certificate
# ---------------------------------------------------------------------------
@dataclass
class Certificate:
    """Independent evidence that a puzzle is well-formed."""

    unique: bool
    solution: Optional[Grid]
    clues_consistent: bool
    solution_valid: bool
    solutions_found: int
    proof_lines: int = 0
    proof: List[str] = field(default_factory=list, repr=False)
    sat_stats: Dict[str, float] = field(default_factory=dict)
    # Independent confirmation by Daphnée's backtracking solver
    # (None when skipped: grid too large for plain backtracking).
    backtrack_unique: Optional[bool] = None
    backtrack_nodes: int = 0

    @property
    def ok(self) -> bool:
        return (self.unique and self.clues_consistent and self.solution_valid
                and self.backtrack_unique is not False)

    def as_dict(self) -> Dict[str, object]:
        return dict(ok=self.ok, unique=self.unique, solutions_found=self.solutions_found,
                    backtrack_unique=self.backtrack_unique,
                    backtrack_nodes=self.backtrack_nodes, proof_lines=self.proof_lines)


def certify(puzzle: Grid, expected_solution: Optional[Grid] = None,
            with_proof: bool = False, cross_check: bool = True) -> Certificate:
    """Re-check a puzzle from scratch with a fresh solver.

    1. clues must not conflict;
    2. enumerate solutions with blocking clauses (limit 2) -> exactly one;
    3. the solution is a valid full grid that extends the clues (and equals
       ``expected_solution`` if given);
    4. optionally produce a DRAT refutation of ``P AND NOT(S)`` with Glucose;
    5. confirm with the independent backtracking solver (sizes <= 9): it must
       find exactly one solution, the same one.
    """
    stats = SatStats()
    consistent = puzzle.is_consistent()
    count, sols = count_solutions(puzzle, 2, stats=stats)
    sol = sols[0] if count == 1 else None
    valid = bool(sol and sol.is_valid_solution() and puzzle.agrees_with(sol))
    if expected_solution is not None and sol is not None:
        valid = valid and sol == expected_solution
    cert = Certificate(unique=count == 1, solution=sol, clues_consistent=consistent,
                       solution_valid=valid, solutions_found=count,
                       sat_stats=stats.as_dict())
    if with_proof and sol is not None:
        with _new_solver(puzzle.geo, PROOF_SOLVER, with_proof=True) as s:
            for lit in clue_literals(puzzle):
                s.add_clause([lit])
            s.add_clause(blocking_clause(sol, free_only_of=puzzle))
            refuted = not s.solve()
            cert.proof = list(s.get_proof() or []) if refuted else []
            cert.proof_lines = len(cert.proof)
            cert.unique = cert.unique and refuted
    if cross_check:
        from . import backtracking
        if backtracking.supported(puzzle):
            bt = backtracking.count_solutions(puzzle, 2)
            cert.backtrack_nodes = bt.nodes
            cert.backtrack_unique = bt.count == 1 and (sol is None or bt.solution == sol)
    return cert


def write_dimacs(puzzle: Grid, solution: Grid, path: str) -> None:
    """Write the uniqueness query P AND NOT(S) as DIMACS (for drat-trim checks)."""
    clauses = [list(c) for c in base_cnf(puzzle.geo)]
    clauses += [[l] for l in clue_literals(puzzle)]
    clauses.append(blocking_clause(solution, free_only_of=puzzle))
    nvars = puzzle.geo.n ** 3
    with open(path, "w") as fh:
        fh.write(f"p cnf {nvars} {len(clauses)}\n")
        for c in clauses:
            fh.write(" ".join(map(str, c)) + " 0\n")
