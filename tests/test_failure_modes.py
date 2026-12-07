"""Failure modes: infeasible / ambiguous inputs, time limits, bad parameters, determinism."""
import pytest

from sudoku_gen import generate
from sudoku_gen.generator import Generator, GeneratorConfig
from sudoku_gen.grid import Grid
from sudoku_gen.human import Contradiction, rate
from sudoku_gen.sat import certify, solve


def test_infeasible_puzzle_is_not_certified():
    p = Grid.from_string("12345678." + "........9" + "." * 63)
    assert solve(p) is None
    cert = certify(p)
    assert not cert.ok and cert.solutions_found == 0


def test_ambiguous_puzzle_is_not_certified():
    cert = certify(Grid.from_string("." * 81))
    assert not cert.ok and cert.solutions_found == 2 and cert.backtrack_unique is False


def test_grader_reports_contradiction():
    with pytest.raises(Contradiction):
        rate(Grid.from_string("55" + "." * 79))


def test_tiny_time_limit_still_returns_a_certified_grid():
    # the time limit cuts the calibration search; the result may miss the
    # target level but is always unique and certified
    r = Generator(GeneratorConfig(difficulty="master", seed=0, time_limit=0.001)).generate_one()
    assert r.certificate.ok and r.attempts == 1


@pytest.mark.parametrize("kw", [dict(difficulty="nightmare"), dict(difficulty=9),
                                dict(symmetry="spiral")])
def test_bad_parameters_raise(kw):
    with pytest.raises(ValueError):
        Generator(GeneratorConfig(**kw))


@pytest.mark.parametrize("level", ["easy", "hard", "master"])
def test_same_seed_same_grid(level):
    a, b = generate(level, seed=123), generate(level, seed=123)
    assert a.puzzle == b.puzzle and a.rating.score == b.rating.score
