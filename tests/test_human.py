import pytest

from sudoku_gen.grid import Geometry, Grid
from sudoku_gen.human import HumanSolver, rate, solvable_within
from sudoku_gen.sat import solve

EASY = ("53..7....6..195....98....6.8...6...34..8.3..17...2...6"
        ".6....28....419..5....8..79")
# Arto Inkala's "world's hardest sudoku" (needs trial and error)
INKALA = ("8..........36......7..9.2...5...7.......457.....1...3..."
          "1....68..85...1..9....4..")


@pytest.mark.parametrize("p", [EASY, INKALA])
def test_rating_reaches_true_solution(p):
    puzzle = Grid.from_string(p)
    sol = solve(puzzle)
    hs = HumanSolver(puzzle)
    hs.run()
    # every value placed by logic must agree with the true (unique) solution
    assert all(v == 0 or v == s for v, s in zip(hs.vals, sol.values))
    # every remaining candidate set must still contain the true value
    assert all(hs.vals[i] or hs.cand[i] >> (sol.values[i] - 1) & 1 for i in range(81))


def test_easy_puzzle_is_level_1_or_2():
    r = rate(Grid.from_string(EASY))
    assert r.level <= 2 and r.solved_logically


def test_inkala_needs_guessing():
    r = rate(Grid.from_string(INKALA))
    assert r.level == 5 and r.guesses >= 1 and not r.solved_logically


def _blank():
    return HumanSolver(Grid.empty(Geometry(9)))


def test_x_wing_elimination():
    hs = _blank()
    bit = 1
    # value 1 only possible at columns 2 and 6 in rows 0 and 4
    for r in (0, 4):
        for c in range(9):
            if c not in (2, 6):
                hs.cand[r * 9 + c] &= ~bit
    assert not hs.locked_candidates()
    assert hs.fish(2)
    for r in range(9):
        for c in (2, 6):
            assert bool(hs.cand[r * 9 + c] & bit) == (r in (0, 4))


def test_xy_wing_elimination():
    hs = _blank()
    m = lambda *vs: sum(1 << (v - 1) for v in vs)  # noqa: E731
    hs.cand[0] = m(1, 2)          # pivot  r0c0 {1,2}
    hs.cand[5] = m(1, 3)          # wing   r0c5 {1,3}
    hs.cand[2 * 9 + 1] = m(2, 3)  # wing   r2c1 {2,3}  (same box as pivot)
    assert hs.xy_wing()
    # r2c5 sees both wings -> 3 removed; r0c1 sees both wings too
    assert not hs.cand[2 * 9 + 5] & m(3)
    assert not hs.cand[1] & m(3)
    assert hs.cand[0] == m(1, 2)


def test_naked_pair_elimination():
    hs = _blank()
    m = lambda *vs: sum(1 << (v - 1) for v in vs)  # noqa: E731
    hs.cand[0] = hs.cand[1] = m(4, 7)
    assert hs.naked_subset(2)
    assert all(not hs.cand[c] & m(4, 7) for c in range(2, 9))


def test_levels_monotone():
    p = Grid.from_string(INKALA)
    assert not solvable_within(p, 4)
