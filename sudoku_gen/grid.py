"""Grid model: geometry (sizes / boxes / units) and a mutable grid of values.

A grid of size ``n`` uses rectangular boxes of ``box_rows x box_cols`` with
``box_rows * box_cols == n`` (9 -> 3x3, 6 -> 2x3, 12 -> 3x4, 16 -> 4x4 ...).
Empty cells are stored as ``0``; values are ``1..n``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cached_property
from typing import Iterable, Iterator, List, Optional, Sequence, Tuple

# Five levels, mirroring what most Sudoku sites offer.
DIFFICULTY_NAMES = ("easy", "medium", "hard", "expert", "master")

# Symbols used for text I/O: 1-9 then A-Z (so 16x16 is 1-9A-G).
SYMBOLS = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
EMPTY_CHARS = ".0_-*"

Cell = Tuple[int, int]


def default_box_shape(n: int) -> Tuple[int, int]:
    """Most square-ish factorisation n = box_rows * box_cols, box_rows <= box_cols."""
    best = 1
    for r in range(1, int(math.isqrt(n)) + 1):
        if n % r == 0:
            best = r
    return best, n // best


@dataclass(frozen=True)
class Geometry:
    """Static structure of an n x n Sudoku: cells, units (rows/cols/boxes), peers."""

    n: int = 9
    box_rows: int = 0
    box_cols: int = 0

    def __post_init__(self) -> None:
        if self.n < 4 or self.n > len(SYMBOLS):
            raise ValueError(f"grid size must be in 4..{len(SYMBOLS)}, got {self.n}")
        br, bc = self.box_rows, self.box_cols
        if not br and not bc:
            br, bc = default_box_shape(self.n)
        elif not bc:
            bc = self.n // br
        elif not br:
            br = self.n // bc
        if br * bc != self.n:
            raise ValueError(f"box {br}x{bc} does not tile a {self.n}x{self.n} grid")
        if br == 1 or bc == 1:
            raise ValueError(
                f"size {self.n} only factors as 1x{self.n}: boxes would duplicate rows; "
                "pick a composite size (4, 6, 8, 9, 10, 12, 16, ...)"
            )
        object.__setattr__(self, "box_rows", br)
        object.__setattr__(self, "box_cols", bc)

    # ---- indexing -------------------------------------------------------
    @property
    def ncells(self) -> int:
        return self.n * self.n

    def box_of(self, r: int, c: int) -> int:
        return (r // self.box_rows) * (self.n // self.box_cols) + c // self.box_cols

    @cached_property
    def cells(self) -> List[Cell]:
        return [(r, c) for r in range(self.n) for c in range(self.n)]

    @cached_property
    def rows(self) -> List[List[int]]:
        """Units as lists of flat cell indices (r * n + c)."""
        n = self.n
        return [[r * n + c for c in range(n)] for r in range(n)]

    @cached_property
    def cols(self) -> List[List[int]]:
        n = self.n
        return [[r * n + c for r in range(n)] for c in range(n)]

    @cached_property
    def boxes(self) -> List[List[int]]:
        n = self.n
        out: List[List[int]] = [[] for _ in range(n)]
        for r in range(n):
            for c in range(n):
                out[self.box_of(r, c)].append(r * n + c)
        return out

    @cached_property
    def units(self) -> List[List[int]]:
        """All 3n units: rows, then columns, then boxes."""
        return self.rows + self.cols + self.boxes

    @cached_property
    def units_of(self) -> List[Tuple[int, int, int]]:
        """For each flat cell: (row unit idx, col unit idx, box unit idx) into ``units``."""
        n = self.n
        return [(i // n, n + i % n, 2 * n + self.box_of(i // n, i % n)) for i in range(n * n)]

    @cached_property
    def peers(self) -> List[Tuple[int, ...]]:
        out = []
        for i in range(self.ncells):
            s = set()
            for u in self.units_of[i]:
                s.update(self.units[u])
            s.discard(i)
            out.append(tuple(sorted(s)))
        return out


@dataclass
class Grid:
    """A (possibly partial) assignment. ``values`` is a flat list of length n*n."""

    geo: Geometry
    values: List[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.values:
            self.values = [0] * self.geo.ncells
        if len(self.values) != self.geo.ncells:
            raise ValueError("wrong number of cells")

    # ---- construction / IO ---------------------------------------------
    @classmethod
    def empty(cls, geo: Geometry) -> "Grid":
        return cls(geo)

    @classmethod
    def from_rows(cls, rows: Sequence[Sequence[int]], geo: Optional[Geometry] = None) -> "Grid":
        geo = geo or Geometry(len(rows))
        return cls(geo, [int(v) for row in rows for v in row])

    @classmethod
    def from_string(cls, text: str, geo: Optional[Geometry] = None) -> "Grid":
        chars = [ch for ch in text if not ch.isspace() and ch not in "|+"]
        if geo is None:
            n = math.isqrt(len(chars))
            if n * n != len(chars):
                raise ValueError(f"{len(chars)} symbols is not a square grid")
            geo = Geometry(n)
        vals = []
        for ch in chars:
            if ch in EMPTY_CHARS:
                vals.append(0)
            else:
                v = SYMBOLS.find(ch.upper()) + 1
                if not 1 <= v <= geo.n:
                    raise ValueError(f"symbol {ch!r} out of range for size {geo.n}")
                vals.append(v)
        return cls(geo, vals)

    def to_string(self) -> str:
        return "".join(SYMBOLS[v - 1] if v else "." for v in self.values)

    def to_rows(self) -> List[List[int]]:
        n = self.geo.n
        return [self.values[r * n:(r + 1) * n] for r in range(n)]

    def pretty(self) -> str:
        g = self.geo
        n, br, bc = g.n, g.box_rows, g.box_cols
        sep = "+".join(["-" * (2 * bc + 1)] * (n // bc))
        lines = []
        for r in range(n):
            if r and r % br == 0:
                lines.append(sep)
            parts = []
            for c0 in range(0, n, bc):
                chunk = self.values[r * n + c0:r * n + c0 + bc]
                parts.append(" " + " ".join(SYMBOLS[v - 1] if v else "." for v in chunk) + " ")
            lines.append("|".join(parts))
        return "\n".join(lines)

    __str__ = pretty

    # ---- accessors -------------------------------------------------------
    def copy(self) -> "Grid":
        return Grid(self.geo, list(self.values))

    def __getitem__(self, rc: Cell) -> int:
        return self.values[rc[0] * self.geo.n + rc[1]]

    def __setitem__(self, rc: Cell, v: int) -> None:
        self.values[rc[0] * self.geo.n + rc[1]] = v

    def clues(self) -> Iterator[Tuple[int, int, int]]:
        n = self.geo.n
        for i, v in enumerate(self.values):
            if v:
                yield i // n, i % n, v

    @property
    def num_clues(self) -> int:
        return sum(1 for v in self.values if v)

    def is_complete(self) -> bool:
        return all(self.values)

    # ---- validation --------------------------------------------------------
    def is_consistent(self) -> bool:
        """No value repeated in any unit (empty cells ignored)."""
        for unit in self.geo.units:
            seen = [self.values[i] for i in unit if self.values[i]]
            if len(seen) != len(set(seen)):
                return False
        return all(0 <= v <= self.geo.n for v in self.values)

    def is_valid_solution(self) -> bool:
        return self.is_complete() and self.is_consistent()

    def agrees_with(self, other: "Grid") -> bool:
        """Every clue of self equals the corresponding value of other."""
        return all(a == 0 or a == b for a, b in zip(self.values, other.values))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Grid) and self.geo == other.geo and self.values == other.values

    def __hash__(self) -> int:  # pragma: no cover - grids are mutable, hash by content
        return hash((self.geo.n, tuple(self.values)))


def parse_many(lines: Iterable[str], geo: Optional[Geometry] = None) -> List[Grid]:
    return [Grid.from_string(l, geo) for l in lines if l.strip() and not l.startswith("#")]
