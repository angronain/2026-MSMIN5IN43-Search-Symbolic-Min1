"""Puzzle synthesis: full grid -> guided, proof-checked clue removal -> grading.

Pipeline for one puzzle
-----------------------
1. **Full grid synthesis.**  The SAT solver completes an empty grid whose
   decision phases are randomised, then the result is shuffled with
   validity-preserving transformations (digit relabelling, row/column swaps
   inside bands/stacks, band/stack swaps, transposition for square boxes).
2. **Guided removal.**  Cells are grouped into *orbits* of the requested
   symmetry and removed orbit by orbit.  Every tentative removal is checked
   by the incremental :class:`UniquenessOracle` (one SAT call with the
   blocking clause NOT(S)); the removal is kept only if the call is UNSAT,
   i.e. uniqueness is *proved* at every step.  A difficulty cap rejects
   removals that would make the puzzle harder than requested.
3. **Calibration.**  The final puzzle is graded by the human-technique
   solver (:mod:`sudoku_gen.human`); attempts are retried / hardened until
   the measured level equals the target.
4. **Certification.**  The accepted puzzle is re-verified from scratch with
   a fresh solver (and optionally a DRAT proof).
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .grid import DIFFICULTY_NAMES, Geometry, Grid
from .human import Rating, rate, solvable_within
from .sat import (DEFAULT_SOLVER, Certificate, SatStats, UniquenessOracle,
                  _new_solver, certify, model_to_grid)

SYMMETRIES = ("none", "rotational", "rot90", "horizontal", "vertical",
              "diagonal", "antidiagonal", "dihedral")


# ---------------------------------------------------------------------------
# Difficulty profiles
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LevelProfile:
    """How to dig for one difficulty level.

    ``min_clue_ratio``  floor on the clue count (fraction of cells), keeps easy
                        grids generous;
    ``cap``             hardest technique level allowed during digging
                        (None = no cap);
    ``min_score``       optional lower bound on the weighted score per empty
                        cell, separates easy from medium inside 'singles only'.
    """

    level: int
    min_clue_ratio: float
    cap: Optional[int]
    min_score_per_empty: float = 0.0


PROFILES: Dict[str, LevelProfile] = {
    "easy":   LevelProfile(1, 0.44, 1),
    "medium": LevelProfile(2, 0.34, 2),
    "hard":   LevelProfile(3, 0.0, 3),
    "expert": LevelProfile(4, 0.0, 4),
    "master": LevelProfile(5, 0.0, None),
}


def parse_difficulty(d) -> str:
    if isinstance(d, int) or (isinstance(d, str) and d.isdigit()):
        i = int(d)
        if not 1 <= i <= 5:
            raise ValueError("difficulty level must be 1..5")
        return DIFFICULTY_NAMES[i - 1]
    d = str(d).lower()
    aliases = {"evil": "master", "extreme": "master", "diabolical": "master",
               "beginner": "easy", "normal": "medium", "difficult": "hard"}
    d = aliases.get(d, d)
    if d not in PROFILES:
        raise ValueError(f"unknown difficulty {d!r}; choose from {DIFFICULTY_NAMES}")
    return d


# ---------------------------------------------------------------------------
# Full grid synthesis
# ---------------------------------------------------------------------------
def random_full_grid(geo: Geometry, rng: random.Random,
                     solver_name: str = DEFAULT_SOLVER) -> Grid:
    """Uniform-ish random valid full grid (SAT + random phases + shuffles)."""
    n = geo.n
    with _new_solver(geo, solver_name) as s:
        nv = n ** 3
        s.set_phases([v if rng.random() < 1.0 / n else -v for v in range(1, nv + 1)])
        # A random first row as assumptions further diversifies the start.
        perm = list(range(1, n + 1))
        rng.shuffle(perm)
        assumptions = [(0 * n + c) * n + perm[c] for c in range(n)]
        if not s.solve(assumptions=assumptions):  # pragma: no cover - always SAT
            raise RuntimeError("could not complete grid")
        g = model_to_grid(geo, s.get_model())
    g = shuffle_grid(g, rng)
    assert g.is_valid_solution()
    return g


def shuffle_grid(g: Grid, rng: random.Random) -> Grid:
    """Apply random validity-preserving transformations."""
    geo = g.geo
    n, br, bc = geo.n, geo.box_rows, geo.box_cols
    rows = g.to_rows()

    def perm_blocks(size: int, block: int) -> List[int]:
        blocks = list(range(size // block))
        rng.shuffle(blocks)
        out = []
        for b in blocks:
            inner = list(range(block))
            rng.shuffle(inner)
            out += [b * block + i for i in inner]
        return out

    row_order = perm_blocks(n, br)
    col_order = perm_blocks(n, bc)
    relabel = list(range(1, n + 1))
    rng.shuffle(relabel)
    rows = [[relabel[rows[r][c] - 1] for c in col_order] for r in row_order]
    if br == bc and rng.random() < 0.5:
        rows = [list(col) for col in zip(*rows)]
    return Grid.from_rows(rows, geo)


# ---------------------------------------------------------------------------
# Symmetry orbits
# ---------------------------------------------------------------------------
def symmetry_orbits(geo: Geometry, symmetry: str = "none") -> List[List[int]]:
    """Partition cells into orbits; removing a whole orbit keeps the symmetry."""
    if symmetry not in SYMMETRIES:
        raise ValueError(f"unknown symmetry {symmetry!r}; choose from {SYMMETRIES}")
    n = geo.n
    m = n - 1
    maps = {
        "none": [],
        "rotational": [lambda r, c: (m - r, m - c)],
        "rot90": [lambda r, c: (c, m - r), lambda r, c: (m - r, m - c),
                  lambda r, c: (m - c, r)],
        "horizontal": [lambda r, c: (m - r, c)],
        "vertical": [lambda r, c: (r, m - c)],
        "diagonal": [lambda r, c: (c, r)],
        "antidiagonal": [lambda r, c: (m - c, m - r)],
        "dihedral": [lambda r, c: (c, m - r), lambda r, c: (m - r, m - c),
                     lambda r, c: (m - c, r), lambda r, c: (m - r, c),
                     lambda r, c: (r, m - c), lambda r, c: (c, r),
                     lambda r, c: (m - c, m - r)],
    }[symmetry]
    seen = set()
    orbits = []
    for r in range(n):
        for c in range(n):
            i = r * n + c
            if i in seen:
                continue
            orb = {i}
            for f in maps:
                rr, cc = f(r, c)
                orb.add(rr * n + cc)
            seen |= orb
            orbits.append(sorted(orb))
    return orbits


def is_symmetric(puzzle: Grid, symmetry: str) -> bool:
    for orb in symmetry_orbits(puzzle.geo, symmetry):
        filled = {bool(puzzle.values[i]) for i in orb}
        if len(filled) > 1:
            return False
    return True


# ---------------------------------------------------------------------------
# Generation result + config
# ---------------------------------------------------------------------------
@dataclass
class StepRecord:
    """One tentative removal and the reason it was kept or rejected."""

    cells: List[int]
    clues_after: int
    unique: bool                 # SAT oracle verdict (UNSAT => True)
    accepted: bool
    reason: str = ""             # "ok" | "not-unique" | "too-hard" | "floor"


@dataclass
class GeneratorConfig:
    size: int = 9
    box_rows: int = 0
    box_cols: int = 0
    difficulty: str = "medium"
    symmetry: str = "none"
    seed: Optional[int] = None
    strategy: str = "balanced"           # "balanced" (guided) or "random"
    min_clues: Optional[int] = None      # overrides the profile floor
    max_clues: Optional[int] = None      # reject puzzles with more clues
    max_attempts: int = 200
    harden_iters: int = 40               # local search when below target
    time_limit: Optional[float] = None   # seconds per puzzle
    certify: bool = True
    proof: bool = False                  # attach a DRAT refutation
    keep_log: bool = False               # keep the per-step removal log

    def geometry(self) -> Geometry:
        return Geometry(self.size, self.box_rows, self.box_cols)


@dataclass
class GeneratedPuzzle:
    puzzle: Grid
    solution: Grid
    rating: Rating
    difficulty: str
    symmetry: str
    seed: Optional[int]
    attempts: int
    elapsed: float
    sat: Dict[str, float]
    removals_tried: int
    removals_accepted: int
    certificate: Optional[Certificate] = None
    log: List[StepRecord] = field(default_factory=list)

    @property
    def matched(self) -> bool:
        return self.rating.name == self.difficulty

    def as_dict(self) -> dict:
        d = dict(
            size=self.puzzle.geo.n,
            box=[self.puzzle.geo.box_rows, self.puzzle.geo.box_cols],
            puzzle=self.puzzle.to_string(),
            solution=self.solution.to_string(),
            clues=self.puzzle.num_clues,
            target=self.difficulty,
            matched=self.matched,
            rating=self.rating.as_dict(),
            symmetry=self.symmetry,
            seed=self.seed,
            attempts=self.attempts,
            elapsed=round(self.elapsed, 4),
            removals_tried=self.removals_tried,
            removals_accepted=self.removals_accepted,
            sat=self.sat,
        )
        if self.certificate is not None:
            c = self.certificate
            d["certificate"] = dict(ok=c.ok, unique=c.unique,
                                    solutions_found=c.solutions_found,
                                    proof_lines=c.proof_lines)
        return d


class GenerationError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# The generator
# ---------------------------------------------------------------------------
class Generator:
    def __init__(self, config: Optional[GeneratorConfig] = None, **kw):
        self.cfg = config or GeneratorConfig(**kw)
        self.geo = self.cfg.geometry()
        self.target = parse_difficulty(self.cfg.difficulty)
        self.profile = PROFILES[self.target]
        self.orbits = symmetry_orbits(self.geo, self.cfg.symmetry)
        self.rng = random.Random(self.cfg.seed)
        n2 = self.geo.ncells
        self.floor = (self.cfg.min_clues if self.cfg.min_clues is not None
                      else int(round(self.profile.min_clue_ratio * n2)))

    # -- digging ------------------------------------------------------------
    def _order(self, puzzle: Grid, candidates: List[List[int]]) -> List[List[int]]:
        """Guided order: remove first from the most crowded units."""
        if self.cfg.strategy == "random":
            orbs = list(candidates)
            self.rng.shuffle(orbs)
            return orbs
        geo = self.geo
        load = [sum(1 for i in u if puzzle.values[i]) for u in geo.units]

        def key(orb):
            return -sum(load[u] for i in orb for u in geo.units_of[i]) / len(orb) \
                - self.rng.random() * geo.n

        return sorted(candidates, key=key)

    def dig(self, solution: Grid, oracle: UniquenessOracle,
            start: Optional[Grid] = None, log: Optional[List[StepRecord]] = None,
            counters: Optional[Dict[str, int]] = None) -> Grid:
        """Remove orbits while uniqueness is proved and the cap is respected."""
        puzzle = (start or solution).copy()
        cap = self.profile.cap
        pending = [o for o in self.orbits if all(puzzle.values[i] for i in o)]
        # Re-order lazily: recompute the guided order every few removals.
        while pending:
            ordered = self._order(puzzle, pending)
            progressed = False
            for orb in ordered:
                pending.remove(orb)
                after = puzzle.num_clues - len(orb)
                if counters is not None:
                    counters["tried"] += 1
                if after < self.floor:
                    if log is not None:
                        log.append(StepRecord(orb, after, False, False, "floor"))
                    continue
                trial = puzzle.copy()
                for i in orb:
                    trial.values[i] = 0
                unique = oracle.is_unique(trial)
                ok = unique and (cap is None or solvable_within(trial, cap))
                if log is not None:
                    reason = "ok" if ok else ("not-unique" if not unique else "too-hard")
                    log.append(StepRecord(orb, after, unique, ok, reason))
                if ok:
                    puzzle = trial
                    if counters is not None:
                        counters["accepted"] += 1
                    progressed = True
                    if self.cfg.strategy != "random":
                        break  # re-rank the remaining orbits on the new grid
            if not progressed:
                break
        return puzzle

    def _harden(self, solution: Grid, oracle: UniquenessOracle, puzzle: Grid,
                rating: Rating, deadline: Optional[float],
                counters: Dict[str, int]) -> (Grid, Rating):
        """Local search: put one orbit back, re-dig elsewhere, keep if harder."""
        best, best_r = puzzle, rating
        tl = self.profile.level
        for _ in range(self.cfg.harden_iters):
            if best_r.level >= tl or (deadline and time.perf_counter() > deadline):
                break
            removed = [o for o in self.orbits if not best.values[o[0]]]
            if not removed:
                break
            start = best.copy()
            for o in self.rng.sample(removed, min(len(removed), self.rng.choice((1, 2)))):
                for i in o:
                    start.values[i] = solution.values[i]
            cand = self.dig(solution, oracle, start=start, counters=counters)
            r = rate(cand, solution)
            if (r.level, r.score) >= (best_r.level, best_r.score) and \
                    (self.profile.cap is None or r.level <= self.profile.cap):
                best, best_r = cand, r
        return best, best_r

    def _acceptable(self, puzzle: Grid, r: Rating) -> bool:
        if r.name != self.target:
            return False
        if self.cfg.max_clues is not None and puzzle.num_clues > self.cfg.max_clues:
            return False
        empties = self.geo.ncells - puzzle.num_clues
        if self.profile.min_score_per_empty and empties:
            if r.score / empties < self.profile.min_score_per_empty:
                return False
        return True

    def generate_one(self) -> GeneratedPuzzle:
        cfg = self.cfg
        t0 = time.perf_counter()
        deadline = t0 + cfg.time_limit if cfg.time_limit else None
        counters = {"tried": 0, "accepted": 0}
        sat_total = SatStats()
        best = None
        for attempt in range(1, cfg.max_attempts + 1):
            solution = random_full_grid(self.geo, self.rng)
            log: Optional[List[StepRecord]] = [] if cfg.keep_log else None
            with UniquenessOracle(solution) as oracle:
                puzzle = self.dig(solution, oracle, log=log, counters=counters)
                r = rate(puzzle, solution)
                if r.level < self.profile.level and cfg.harden_iters:
                    puzzle, r = self._harden(solution, oracle, puzzle, r, deadline, counters)
                for k in ("calls", "time", "conflicts", "decisions", "propagations"):
                    setattr(sat_total, k, getattr(sat_total, k) + getattr(oracle.stats, k))
            if best is None or abs(r.level - self.profile.level) < abs(best[2].level - self.profile.level):
                best = (puzzle, solution, r, log)
            if self._acceptable(puzzle, r):
                best = (puzzle, solution, r, log)
                break
            if deadline and time.perf_counter() > deadline:
                break
        puzzle, solution, r, log = best
        result = GeneratedPuzzle(
            puzzle=puzzle, solution=solution, rating=r, difficulty=self.target,
            symmetry=cfg.symmetry, seed=cfg.seed, attempts=attempt,
            elapsed=time.perf_counter() - t0, sat=sat_total.as_dict(),
            removals_tried=counters["tried"], removals_accepted=counters["accepted"],
            log=log or [])
        if cfg.certify:
            result.certificate = certify(puzzle, solution, with_proof=cfg.proof)
            if not result.certificate.ok:  # pragma: no cover - would be a bug
                raise GenerationError("certification failed: puzzle is not unique")
        result.elapsed = time.perf_counter() - t0
        return result

    def generate(self, count: int = 1) -> List[GeneratedPuzzle]:
        return [self.generate_one() for _ in range(count)]


def generate(difficulty="medium", size: int = 9, symmetry: str = "none",
             seed: Optional[int] = None, **kw) -> GeneratedPuzzle:
    """Convenience wrapper: one certified puzzle."""
    cfg = GeneratorConfig(size=size, difficulty=difficulty, symmetry=symmetry,
                          seed=seed, **kw)
    return Generator(cfg).generate_one()
