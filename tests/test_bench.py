import json

from sudoku_gen.bench import backtrack_nodes, run_benchmark
from sudoku_gen.grid import Grid


def test_backtrack_nodes_counts():
    p = Grid.from_string("53..7....6..195....98....6.8...6...34..8.3..17...2...6"
                         ".6....28....419..5....8..79")
    assert backtrack_nodes(p) >= 1


def test_small_benchmark(tmp_path):
    s = run_benchmark(n=5, seed=1, out_dir=str(tmp_path), verbose=False)
    assert s["certified"] == 5 and s["matched_target"] == 5
    for f in ("results.csv", "summary.json", "puzzles.txt",
              "difficulty_distribution.png", "solver_effort_vs_score.png"):
        assert (tmp_path / f).exists()
    assert json.loads((tmp_path / "summary.json").read_text())["n"] == 5
