import json

from sudoku_gen.baseline import generate_baseline, random_full_grid_bt, run_comparison
from sudoku_gen.grid import Geometry
from sudoku_gen.verifier import verify
import random


def test_full_grid_bt_valid():
    for n in (4, 6, 9):
        assert random_full_grid_bt(Geometry(n), random.Random(n)).is_valid_solution()


def test_baseline_unique_and_clue_target():
    b = generate_baseline("medium", seed=3)
    assert verify(b.puzzle.to_string(), b.solution.to_string())["ok"]
    assert b.puzzle.num_clues >= 34 and b.checks > 0


def test_baseline_is_reproducible():
    a, b = generate_baseline("hard", seed=9), generate_baseline("hard", seed=9)
    assert a.puzzle == b.puzzle


def test_comparison_small(tmp_path):
    s = run_comparison(per_level=1, out_dir=str(tmp_path), verbose=False)
    for m in ("baseline", "sat_random", "ours"):
        assert s["methods"][m]["verified_unique"] == 5
    assert s["methods"]["ours"]["on_target"] == 5
    for f in ("comparison.csv", "comparison.json", "comparison.png"):
        assert (tmp_path / f).exists()
    assert json.loads((tmp_path / "comparison.json").read_text())["per_level"] == 1
