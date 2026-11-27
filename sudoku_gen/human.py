"""Reference "human" solver used to calibrate difficulty.

The solver only uses deductions a person would make, always applying the
*easiest* technique that makes progress, then restarting from the easiest one
(the usual grading convention of Sudoku Explainer / HoDoKu-style graders).

Technique ladder  ->  difficulty level
    1 easy    hidden single (incl. full house)
    2 medium  naked single
    3 hard    locked candidates (pointing / claiming), naked & hidden pairs
    4 expert  naked & hidden triples, X-wing, XY-wing, swordfish,
              XYZ-wing, naked & hidden quads
    5 master  none of the above suffices: the puzzle needs trial & error
              (bifurcation).  We then count how many guesses are needed.

The difficulty *level* is the level of the hardest technique required; the
*score* is a weighted sum over every technique application and is used for
finer-grained calibration inside a level.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from typing import Callable, Dict, List, Optional, Tuple

from .grid import DIFFICULTY_NAMES, Geometry, Grid


@dataclass(frozen=True)
class Technique:
    name: str
    level: int
    weight: float


TECHNIQUES: Dict[str, Technique] = {t.name: t for t in [
    Technique("hidden_single", 1, 1.0),
    Technique("naked_single", 2, 2.0),
    Technique("locked_candidates", 3, 6.0),
    Technique("naked_pair", 3, 8.0),
    Technique("hidden_pair", 3, 9.0),
    Technique("naked_triple", 4, 14.0),
    Technique("hidden_triple", 4, 16.0),
    Technique("x_wing", 4, 16.0),
    Technique("xy_wing", 4, 18.0),
    Technique("swordfish", 4, 22.0),
    Technique("xyz_wing", 4, 22.0),
    Technique("naked_quad", 4, 24.0),
    Technique("hidden_quad", 4, 26.0),
    Technique("guess", 5, 40.0),
]}

MAX_LOGIC_LEVEL = 4


def popcount(x: int) -> int:
    return bin(x).count("1")


def bits(x: int) -> List[int]:
    """Values (1-based) present in mask x."""
    out = []
    v = 1
    while x:
        if x & 1:
            out.append(v)
        x >>= 1
        v += 1
    return out


@dataclass
class Rating:
    level: int                       # 1..5
    score: float
    solved_logically: bool           # True if levels 1-4 sufficed
    guesses: int
    counts: Dict[str, int] = field(default_factory=dict)
    hardest: str = ""
    steps: int = 0

    @property
    def name(self) -> str:
        return DIFFICULTY_NAMES[self.level - 1]

    def as_dict(self) -> dict:
        return dict(level=self.level, name=self.name, score=round(self.score, 1),
                    solved_logically=self.solved_logically, guesses=self.guesses,
                    hardest=self.hardest, steps=self.steps, counts=dict(self.counts))


class Contradiction(Exception):
    pass


class HumanSolver:
    """Candidate-based logical solver on bitmasks."""

    def __init__(self, puzzle: Grid):
        self.geo: Geometry = puzzle.geo
        g = self.geo
        self.n = g.n
        self.full = (1 << g.n) - 1
        self.vals = [0] * g.ncells
        self.cand = [self.full] * g.ncells
        self.counts: Counter = Counter()
        self.log: List[Tuple[str, str]] = []
        for i, v in enumerate(puzzle.values):
            if v:
                if not self.cand[i] >> (v - 1) & 1:
                    raise Contradiction(f"clue {v} at {divmod(i, self.n)} conflicts")
                self.place(i, v)
        # Ordered from easiest to hardest.
        self.techniques: List[Tuple[str, Callable[[], bool]]] = [
            ("hidden_single", self.hidden_single),
            ("naked_single", self.naked_single),
            ("locked_candidates", self.locked_candidates),
            ("naked_pair", lambda: self.naked_subset(2)),
            ("hidden_pair", lambda: self.hidden_subset(2)),
            ("naked_triple", lambda: self.naked_subset(3)),
            ("hidden_triple", lambda: self.hidden_subset(3)),
            ("x_wing", lambda: self.fish(2)),
            ("xy_wing", self.xy_wing),
            ("swordfish", lambda: self.fish(3)),
            ("xyz_wing", self.xyz_wing),
            ("naked_quad", lambda: self.naked_subset(4)),
            ("hidden_quad", lambda: self.hidden_subset(4)),
        ]

    # ------------------------------------------------------------------
    # primitive operations
    # ------------------------------------------------------------------
    def place(self, i: int, v: int) -> None:
        bit = 1 << (v - 1)
        self.vals[i] = v
        self.cand[i] = 0
        for p in self.geo.peers[i]:
            if self.vals[p] == v:
                raise Contradiction(f"{v} placed twice")
            self.cand[p] &= ~bit

    def eliminate(self, cells, mask: int) -> bool:
        changed = False
        for i in cells:
            if self.cand[i] & mask:
                self.cand[i] &= ~mask
                changed = True
                if not self.vals[i] and not self.cand[i]:
                    raise Contradiction(f"cell {divmod(i, self.n)} has no candidate")
        return changed

    def solved(self) -> bool:
        return all(self.vals)

    def grid(self) -> Grid:
        return Grid(self.geo, list(self.vals))

    # ------------------------------------------------------------------
    # level 1-2: singles
    # ------------------------------------------------------------------
    def hidden_single(self) -> bool:
        for unit in self.geo.units:
            placed = 0
            for i in unit:
                if self.vals[i]:
                    placed |= 1 << (self.vals[i] - 1)
            for v in bits(self.full & ~placed):
                bit = 1 << (v - 1)
                where = [i for i in unit if self.cand[i] & bit]
                if len(where) == 1:
                    self.place(where[0], v)
                    return True
                if not where:
                    raise Contradiction(f"value {v} has no place in a unit")
        return False

    def naked_single(self) -> bool:
        for i, m in enumerate(self.cand):
            if not self.vals[i] and m and not m & (m - 1):
                self.place(i, m.bit_length())
                return True
        return False

    # ------------------------------------------------------------------
    # level 3: intersections and pairs
    # ------------------------------------------------------------------
    def locked_candidates(self) -> bool:
        g, n = self.geo, self.n
        # pointing: box -> line
        for box in g.boxes:
            for v in range(1, n + 1):
                bit = 1 << (v - 1)
                where = [i for i in box if self.cand[i] & bit]
                if len(where) < 2:
                    continue
                rows = {i // n for i in where}
                cols = {i % n for i in where}
                if len(rows) == 1:
                    line = g.rows[rows.pop()]
                elif len(cols) == 1:
                    line = g.cols[cols.pop()]
                else:
                    continue
                others = [i for i in line if i not in box]
                if self.eliminate(others, bit):
                    return True
        # claiming: line -> box
        for line in g.rows + g.cols:
            for v in range(1, n + 1):
                bit = 1 << (v - 1)
                where = [i for i in line if self.cand[i] & bit]
                if len(where) < 2:
                    continue
                bxs = {g.box_of(i // n, i % n) for i in where}
                if len(bxs) == 1:
                    box = g.boxes[bxs.pop()]
                    others = [i for i in box if i not in line]
                    if self.eliminate(others, bit):
                        return True
        return False

    def naked_subset(self, k: int) -> bool:
        for unit in self.geo.units:
            pool = [i for i in unit if not self.vals[i] and 2 <= popcount(self.cand[i]) <= k]
            if len(pool) < k:
                continue
            for combo in combinations(pool, k):
                mask = 0
                for i in combo:
                    mask |= self.cand[i]
                if popcount(mask) == k:
                    others = [i for i in unit if i not in combo and not self.vals[i]]
                    if self.eliminate(others, mask):
                        return True
        return False

    def hidden_subset(self, k: int) -> bool:
        for unit in self.geo.units:
            free = [i for i in unit if not self.vals[i]]
            if len(free) <= k:
                continue
            pos: Dict[int, int] = {}
            for v in range(1, self.n + 1):
                bit = 1 << (v - 1)
                where = 0
                for j, i in enumerate(free):
                    if self.cand[i] & bit:
                        where |= 1 << j
                if 2 <= popcount(where) <= k:
                    pos[v] = where
            if len(pos) < k:
                continue
            for combo in combinations(pos, k):
                where = 0
                for v in combo:
                    where |= pos[v]
                if popcount(where) == k:
                    keep = 0
                    for v in combo:
                        keep |= 1 << (v - 1)
                    changed = False
                    for j, i in enumerate(free):
                        if where >> j & 1 and self.cand[i] & ~keep:
                            self.cand[i] &= keep
                            changed = True
                    if changed:
                        return True
        return False

    # ------------------------------------------------------------------
    # level 4: fish and wings
    # ------------------------------------------------------------------
    def fish(self, k: int) -> bool:
        g, n = self.geo, self.n
        for v in range(1, n + 1):
            bit = 1 << (v - 1)
            for base, cover in ((g.rows, g.cols), (g.cols, g.rows)):
                lines = []
                for li, line in enumerate(base):
                    where = 0
                    for j, i in enumerate(line):
                        if self.cand[i] & bit:
                            where |= 1 << j
                    if 2 <= popcount(where) <= k:
                        lines.append((li, where))
                if len(lines) < k:
                    continue
                for combo in combinations(lines, k):
                    covermask = 0
                    for _, w in combo:
                        covermask |= w
                    if popcount(covermask) != k:
                        continue
                    used = {li for li, _ in combo}
                    targets = []
                    for j in bits(covermask):
                        for li, i in enumerate(cover[j - 1]):
                            if li not in used:
                                targets.append(i)
                    if self.eliminate(targets, bit):
                        return True
        return False

    def _bivalue_cells(self) -> List[int]:
        return [i for i, m in enumerate(self.cand) if not self.vals[i] and popcount(m) == 2]

    def xy_wing(self) -> bool:
        peers = self.geo.peers
        bival = self._bivalue_cells()
        bivset = set(bival)
        for pivot in bival:
            pm = self.cand[pivot]
            wings = [p for p in peers[pivot] if p in bivset and popcount(self.cand[p] & pm) == 1]
            for a, b in combinations(wings, 2):
                ma, mb = self.cand[a], self.cand[b]
                if ma == mb or (ma & pm) == (mb & pm):
                    continue
                z = ma & mb & ~pm
                if popcount(z) != 1:
                    continue
                common = set(peers[a]) & set(peers[b])
                common.discard(pivot)
                if self.eliminate(common, z):
                    return True
        return False

    def xyz_wing(self) -> bool:
        peers = self.geo.peers
        bival = set(self._bivalue_cells())
        for pivot, pm in enumerate(self.cand):
            if self.vals[pivot] or popcount(pm) != 3:
                continue
            wings = [p for p in peers[pivot] if p in bival and self.cand[p] & ~pm == 0]
            for a, b in combinations(wings, 2):
                ma, mb = self.cand[a], self.cand[b]
                if ma == mb or (ma | mb) != pm:
                    continue
                z = ma & mb
                common = set(peers[a]) & set(peers[b]) & set(peers[pivot])
                if self.eliminate(common, z):
                    return True
        return False

    # ------------------------------------------------------------------
    # driver
    # ------------------------------------------------------------------
    def step(self, max_level: int = MAX_LOGIC_LEVEL) -> Optional[str]:
        """Apply the easiest productive technique; return its name or None."""
        for name, fn in self.techniques:
            if TECHNIQUES[name].level > max_level:
                break
            if fn():
                self.counts[name] += 1
                return name
        return None

    def run(self, max_level: int = MAX_LOGIC_LEVEL) -> bool:
        """Apply techniques until solved or stuck. Returns True if solved."""
        while not self.solved():
            if self.step(max_level) is None:
                return False
        return True


def rate(puzzle: Grid, solution: Optional[Grid] = None,
         max_level: int = MAX_LOGIC_LEVEL) -> Rating:
    """Grade a (uniquely solvable) puzzle.

    If the logical techniques get stuck, the solver "guesses" the correct value
    of a cell with fewest candidates (the true value, taken from ``solution``,
    computed by SAT if not given) and continues; each guess counts as a level-5
    step.  ``max_level`` restricts the ladder (useful for "is it at most X").
    """
    hs = HumanSolver(puzzle)
    guesses = 0
    while not hs.run(max_level):
        if solution is None:
            from .sat import solve as sat_solve
            solution = sat_solve(puzzle)
            if solution is None:
                raise Contradiction("puzzle has no solution")
        free = [i for i in range(hs.geo.ncells) if not hs.vals[i]]
        i = min(free, key=lambda j: (popcount(hs.cand[j]), j))
        hs.place(i, solution.values[i])
        hs.counts["guess"] += 1
        guesses += 1
    counts = dict(hs.counts)
    if counts:
        hardest = max(counts, key=lambda t: (TECHNIQUES[t].level, TECHNIQUES[t].weight))
        level = TECHNIQUES[hardest].level
    else:  # already full
        hardest, level = "", 1
    score = sum(TECHNIQUES[t].weight * c for t, c in counts.items())
    return Rating(level=level, score=score, solved_logically=guesses == 0,
                  guesses=guesses, counts=counts, hardest=hardest,
                  steps=sum(counts.values()))


def solvable_within(puzzle: Grid, max_level: int) -> bool:
    """True if the puzzle is solved using only techniques of level <= max_level."""
    try:
        return HumanSolver(puzzle).run(max_level)
    except Contradiction:
        return False
