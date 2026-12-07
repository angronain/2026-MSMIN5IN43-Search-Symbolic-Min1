from conftest import brute_force_count

from sudoku_gen.grid import Geometry, Grid
from sudoku_gen.sat import (UniquenessOracle, base_cnf, certify, count_solutions,
                            solve)

# Classic unique puzzle (Wikipedia "Sudoku" article example).
PUZZLE = ("53..7....6..195....98....6.8...6...34..8.3..17...2...6"
          ".6....28....419..5....8..79")
SOLUTION = ("534678912672195348198342567859761423426853791713924856"
            "961537284287419635345286179")


def test_base_cnf_size():
    geo = Geometry(9)
    # 4 * 81 "exactly one" groups of 9 literals: 1 + 36 clauses each
    assert len(base_cnf(geo)) == 4 * 81 * 37


def test_solve_known_puzzle():
    sol = solve(Grid.from_string(PUZZLE))
    assert sol is not None and sol.to_string() == SOLUTION
    assert sol.is_valid_solution()


def test_unsat_puzzle():
    bad = Grid.from_string("11" + "." * 79)
    assert solve(bad) is None
    assert count_solutions(bad)[0] == 0


def test_unique_count_matches_bruteforce():
    p = Grid.from_string(PUZZLE)
    assert count_solutions(p, limit=5)[0] == 1 == brute_force_count(p, 5)


def test_multiple_solutions_detected():
    # empty 4x4 has 288 solutions
    p = Grid.empty(Geometry(4))
    n, sols = count_solutions(p, limit=300)
    assert n == 288 == brute_force_count(p, 300)
    assert len({s.to_string() for s in sols}) == 288


def test_oracle_blocking_clause():
    sol = Grid.from_string(SOLUTION)
    with UniquenessOracle(sol) as oracle:
        assert oracle.is_unique(Grid.from_string(PUZZLE))
        # an almost-empty grid is not unique; the counter-example differs from S
        sparse = Grid.from_string(SOLUTION[:9] + "." * 72)
        assert not oracle.is_unique(sparse)
        ce = oracle.last_counterexample
        assert ce.is_valid_solution() and ce != sol and sparse.agrees_with(ce)


def test_certificate_with_drat_proof():
    cert = certify(Grid.from_string(PUZZLE), Grid.from_string(SOLUTION), with_proof=True)
    assert cert.ok and cert.proof_lines > 0


def test_other_sizes():
    for n in (4, 6, 8, 12):
        sol = solve(Grid.empty(Geometry(n)))
        assert sol is not None and sol.is_valid_solution()
