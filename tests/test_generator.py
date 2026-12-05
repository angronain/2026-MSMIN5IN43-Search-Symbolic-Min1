import random

import pytest
from conftest import brute_force_count

from sudoku_gen.generator import (SYMMETRIES, Generator, GeneratorConfig, generate,
                                  is_symmetric, random_full_grid, symmetry_orbits)
from sudoku_gen.grid import DIFFICULTY_NAMES, Geometry, Grid
from sudoku_gen.human import HumanSolver
from sudoku_gen.sat import count_solutions


@pytest.mark.parametrize("n", [4, 6, 8, 9, 12])
def test_full_grid_valid(n):
    g = random_full_grid(Geometry(n), random.Random(n))
    assert g.is_valid_solution()


def test_full_grid_seeded_and_diverse():
    geo = Geometry(9)
    a = random_full_grid(geo, random.Random(1))
    b = random_full_grid(geo, random.Random(1))
    c = random_full_grid(geo, random.Random(2))
    assert a == b and a != c


@pytest.mark.parametrize("sym", SYMMETRIES)
def test_orbits_partition(sym):
    geo = Geometry(9)
    orbs = symmetry_orbits(geo, sym)
    flat = sorted(i for o in orbs for i in o)
    assert flat == list(range(81))


@pytest.mark.parametrize("sym", ["rotational", "diagonal", "rot90", "horizontal"])
def test_generated_puzzle_is_symmetric(sym):
    r = generate("hard", symmetry=sym, seed=3)
    assert is_symmetric(r.puzzle, sym)
    assert r.certificate.ok


@pytest.mark.parametrize("level", DIFFICULTY_NAMES)
def test_each_level_hits_target(level):
    r = generate(level, seed=11)
    assert r.matched, (level, r.rating.as_dict())
    assert r.certificate.ok and r.certificate.unique
    assert r.puzzle.agrees_with(r.solution)
    # independent check without SAT
    assert brute_force_count(r.puzzle) == 1


def test_clue_counts_decrease_with_difficulty():
    easy = generate("easy", seed=5).puzzle.num_clues
    hard = generate("hard", seed=5).puzzle.num_clues
    assert easy > hard


def test_every_step_is_proved():
    gen = Generator(GeneratorConfig(difficulty="expert", seed=4, keep_log=True))
    r = gen.generate_one()
    assert r.log, "log should be kept"
    reasons = {s.reason for s in r.log}
    assert "ok" in reasons and "not-unique" in reasons
    # Replay the accepted removals: each intermediate puzzle must be unique,
    # each "not-unique" rejection must really have >= 2 solutions.
    cur = r.solution.copy()
    for step in r.log:
        trial = cur.copy()
        for i in step.cells:
            trial.values[i] = 0
        if step.reason == "not-unique":
            assert count_solutions(trial, 2)[0] == 2 == brute_force_count(trial)
        if step.accepted:
            assert count_solutions(trial, 2)[0] == 1 == brute_force_count(trial)
            cur = trial
        if cur == r.puzzle:
            break


@pytest.mark.parametrize("seed", range(5))
def test_human_solver_is_sound_on_generated(seed):
    r = generate("master", seed=seed, certify=False)
    hs = HumanSolver(r.puzzle)
    hs.run()
    sol = r.solution.values
    assert all(v == 0 or v == s for v, s in zip(hs.vals, sol))
    assert all(hs.vals[i] or hs.cand[i] >> (sol[i] - 1) & 1 for i in range(81))


def test_other_sizes_and_drat_proof():
    r = generate("hard", size=6, seed=2, proof=True)
    assert r.puzzle.geo.n == 6 and r.certificate.ok and r.certificate.proof_lines > 0


def test_min_max_clue_parameters():
    r = generate("hard", seed=8, min_clues=30)
    assert r.puzzle.num_clues >= 30


def test_bad_parameters():
    with pytest.raises(ValueError):
        generate("impossible")
    with pytest.raises(ValueError):
        generate("easy", symmetry="spiral")
    with pytest.raises(ValueError):
        Geometry(7)
