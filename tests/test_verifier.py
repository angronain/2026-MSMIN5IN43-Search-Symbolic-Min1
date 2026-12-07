"""The independent verifier accepts good grids and rejects every kind of bad one."""
import pytest

from sudoku_gen import generate
from sudoku_gen.verifier import main, verify

EASY = "53..7....6..195....98....6.8...6...34..8.3..17...2...6.6....28....419..5....8..79"
SOL = "534678912672195348198342567859761423426853791713924856961537284287419635345286179"


def test_accepts_known_puzzle_and_solution():
    rep = verify(EASY, SOL)
    assert rep["ok"] and rep["unique"] and rep["clues"] == 30


@pytest.mark.parametrize("level", ["easy", "expert", "master"])
def test_accepts_generated(level):
    g = generate(level, seed=21)
    assert verify(g.puzzle.to_string(), g.solution.to_string())["ok"]


def test_accepts_other_sizes():
    g = generate("hard", size=6, seed=3)
    assert verify(g.puzzle.to_string(), g.solution.to_string())["box"] == [2, 3]


def test_rejects_several_solutions():
    rep = verify("." * 81)
    assert not rep["ok"] and rep["solutions_found"] == 2


def test_rejects_no_solution():
    # consistent clues, but row 0 needs a 9 at (0,8), which column 8 already has
    bad = "12345678." + "........9" + "." * 63
    rep = verify(bad)
    assert not rep["ok"] and rep["solutions_found"] == 0


def test_rejects_conflicting_clues():
    rep = verify("55" + "." * 79)
    assert not rep["ok"] and not rep["clues_consistent"]


def test_rejects_wrong_solution():
    wrong = SOL[:-2] + SOL[-1] + SOL[-2]      # swap two cells
    rep = verify(EASY, wrong)
    assert not rep["ok"] and not rep["solution_valid"]


def test_rejects_solution_that_changes_a_clue():
    other = SOL.translate(str.maketrans("12", "21"))   # valid grid, other digits
    rep = verify(EASY, other)
    assert not rep["ok"] and not rep["solution_keeps_clues"]


@pytest.mark.parametrize("s", ["123", "5x" + "." * 79, "A" + "." * 80])
def test_rejects_malformed_input(s):
    assert not verify(s)["ok"]


def test_cli_on_csv(tmp_path, capsys):
    f = tmp_path / "r.csv"
    f.write_text(f"puzzle,solution\n{EASY},{SOL}\n")
    assert main(["--csv", str(f)]) == 0
    f.write_text(f"puzzle,solution\n{'.' * 81},{SOL}\n")
    assert main(["--csv", str(f)]) == 1


def test_verifier_does_not_import_the_generator():
    import ast
    import pathlib
    src = pathlib.Path(__file__).parents[1] / "sudoku_gen" / "verifier.py"
    for node in ast.walk(ast.parse(src.read_text())):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and not (node.module or "").startswith("sudoku_gen")
