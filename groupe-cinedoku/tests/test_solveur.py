"""Daphnée's backtracking solver: correctness and agreement with the SAT layer."""
import pytest
from conftest import naive_count

from sudoku_gen import backtracking
from sudoku_gen.generator import generate
from sudoku_gen.grid import Geometry, Grid
from sudoku_gen.sat import certify, count_solutions as sat_count
from sudoku_gen.solveur import Geometrie, count_solutions, is_unique

EASY = "53..7....6..195....98....6.8...6...34..8.3..17...2...6.6....28....419..5....8..79"
SOL = "534678912672195348198342567859761423426853791713924856961537284287419635345286179"


def test_raw_api_on_known_puzzle():
    geo = Geometrie(3, 3)
    grid = [0 if ch == "." else int(ch) for ch in EASY]
    n, first, nodes = count_solutions(grid, geo)
    assert n == 1 and "".join(map(str, first)) == SOL and nodes >= 1
    assert is_unique(grid, geo)


def test_conflicting_clues():
    grid = [1, 1] + [0] * 79
    assert count_solutions(grid, Geometrie(3, 3)) == (0, None, 0)


def test_wrong_length():
    with pytest.raises(ValueError):
        count_solutions([0] * 80, Geometrie(3, 3))


@pytest.mark.parametrize("br,bc,expected", [(2, 2, 288)])
def test_empty_grid_count(br, bc, expected):
    n, _, _ = count_solutions([0] * (br * bc) ** 2, Geometrie(br, bc), limit=10_000)
    assert n == expected == naive_count(Grid.empty(Geometry(br * bc)), 10_000)


@pytest.mark.parametrize("n", [4, 6, 8])
def test_rectangular_boxes(n):
    r = backtracking.count_solutions(Grid.empty(Geometry(n)), 1)
    assert r.count == 1 and r.solution.is_valid_solution()


@pytest.mark.parametrize("level,seed", [("easy", 1), ("hard", 2), ("expert", 3),
                                        ("master", 4), ("master", 5)])
def test_agrees_with_sat_on_generated(level, seed):
    res = generate(level, seed=seed, certify=False)
    bt = backtracking.count_solutions(res.puzzle, 2)
    assert bt.count == 1 == sat_count(res.puzzle, 2)[0]
    assert bt.solution == res.solution
    # removing every clue of a box breaks uniqueness for both solvers
    p = res.puzzle.copy()
    for i in res.puzzle.geo.boxes[0] + res.puzzle.geo.boxes[4]:
        p.values[i] = 0
    assert (backtracking.count_solutions(p, 2).count == 2) == (sat_count(p, 2)[0] == 2)


def test_certificate_includes_backtracking():
    cert = certify(Grid.from_string(EASY))
    assert cert.ok and cert.backtrack_unique and cert.backtrack_nodes > 0
    bad = certify(Grid.from_string("." * 81))
    assert not bad.ok and bad.backtrack_unique is False


def test_large_grids_skip_backtracking():
    res = generate("easy", size=12, seed=1)
    assert res.certificate.ok and res.certificate.backtrack_unique is None
