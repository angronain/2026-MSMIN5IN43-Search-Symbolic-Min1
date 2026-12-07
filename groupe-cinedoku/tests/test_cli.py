import json

from sudoku_gen.cli import main
from sudoku_gen.grid import Grid
from sudoku_gen.sat import has_unique_solution


def test_generate_json(capsys):
    assert main(["generate", "-d", "hard", "--seed", "1", "-f", "json", "-s", "diagonal"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["matched"] and data["certificate"]["ok"] and data["symmetry"] == "diagonal"
    assert has_unique_solution(Grid.from_string(data["puzzle"]))


def test_generate_many_lines(capsys):
    assert main(["generate", "-d", "2", "-n", "3", "--seed", "4", "-f", "line"]) == 0
    lines = capsys.readouterr().out.split()
    assert len(lines) == 3 and all(len(l) == 81 for l in lines)


def test_generate_proofs(tmp_path, capsys):
    assert main(["generate", "-d", "easy", "--seed", "2", "--proof-dir", str(tmp_path)]) == 0
    assert (tmp_path / "puzzle_1.drat").stat().st_size > 0
    assert (tmp_path / "puzzle_1.cnf").read_text().startswith("p cnf 729")


def test_strict_unreachable_level(capsys):
    assert main(["generate", "--size", "4", "-d", "master", "--max-attempts", "3",
                 "--strict", "-f", "line"]) == 2


def test_rate_and_verify(capsys):
    p = "53..7....6..195....98....6.8...6...34..8.3..17...2...6.6....28....419..5....8..79"
    assert main(["verify", p]) == 0
    assert main(["rate", p]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert json.loads(out[0])["unique"] and json.loads(out[1])["name"] == "easy"
    assert main(["verify", "." * 81]) == 1


def test_bad_difficulty(capsys):
    assert main(["generate", "-d", "nightmare"]) == 1
