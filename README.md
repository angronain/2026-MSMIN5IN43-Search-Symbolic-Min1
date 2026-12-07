# B3: certified Sudoku generator

This generator builds Sudoku puzzles that have exactly one solution. It proves uniqueness with SAT at every removal step and grades difficulty on 5 levels (**easy, medium, hard, expert, master**). A reference human-technique solver measures each grade.

```
python -m sudoku_gen generate -d expert -s rotational --seed 42
```
```
# Puzzle 1/1  level=expert (4/5)  score=120  clues=28  hardest=xy_wing  symmetry=rotational
 . . 1 | 2 . 9 | 4 . .
 . . . | 3 . . | . 1 5
 7 . . | . . 1 | 9 . .
-------+-------+-------
 . 6 3 | . 1 . | . . .
 4 . . | . . . | . . 3
 . . . | . 5 . | 6 4 .
-------+-------+-------
 . . 7 | 1 . . | . . 8
 1 8 . | . . 7 | . . .
 . . 9 | 4 . 8 | 7 . .
# uniqueness: proved (UNSAT of P AND NOT S); ...
```

## Quick start

You need Python 3.10+ and Node.js 20+. Then, from the repository root:

```bash
./run.sh
```

The first run installs everything (Python virtual environment, npm packages), builds the front and opens http://localhost:8000, where the page and the API both run. Later runs skip whatever is already installed. Ctrl-C stops it.

| Command | What it does |
|---|---|
| `./run.sh` | install what's missing, build the front, start the app on :8000 |
| `./run.sh dev` | backend on :8000 and Angular dev server with live reload on :4200; Ctrl-C stops both |
| `./run.sh api` | API only, and opens its docs at :8000/docs |
| `./run.sh test` | run the test suite |
| `./run.sh bench` | run the 100-grid benchmark |
| `./run.sh setup` | install and build without starting anything |

Options: `PORT=8080 ./run.sh` to change the port, `NO_BROWSER=1` to skip opening the browser.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # python-sat, matplotlib, pytest, fastapi, uvicorn
```

## Usage

```bash
# one puzzle per difficulty level (name or number 1-5)
python -m sudoku_gen generate -d easy
python -m sudoku_gen generate -d 4 -n 10 -f line -o expert.txt

# other sizes / box shapes / symmetries
python -m sudoku_gen generate --size 6 -d hard              # 2x3 boxes
python -m sudoku_gen generate --size 16 -d medium -f json   # 4x4 boxes, symbols 1-9A-G
python -m sudoku_gen generate --size 12 --box 3x4 -s diagonal

# export the uniqueness proof (DIMACS + DRAT, checkable with drat-trim)
python -m sudoku_gen generate -d master --proof-dir proofs/

# grade or verify existing puzzles
python -m sudoku_gen rate   "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."
python -m sudoku_gen verify --file puzzles.txt

# the 100-grid test bench (CSV + JSON + figures in benchmark_results/)
python -m sudoku_gen benchmark -n 100
```

From Python:

```python
from sudoku_gen import generate, Generator, GeneratorConfig

res = generate("hard", size=9, symmetry="rotational", seed=1)
print(res.puzzle.pretty(), res.rating.as_dict(), res.certificate.ok)

gen = Generator(GeneratorConfig(difficulty="expert", min_clues=24, keep_log=True))
batch = gen.generate(5)
```

### Generation parameters

| Option | Default | Meaning |
|---|---|---|
| `-d/--difficulty` | `medium` | `easy`, `medium`, `hard`, `expert`, `master` (or `1`–`5`) |
| `--size` | `9` | grid size *n* (any composite: 4, 6, 8, 9, 10, 12, 16, …) |
| `--box` | most square | box shape `RxC` with `R*C = n` (e.g. `2x3`, `3x4`) |
| `-s/--symmetry` | `none` | `rotational` (180°), `rot90`, `horizontal`, `vertical`, `diagonal`, `antidiagonal`, `dihedral` |
| `-n/--count` | `1` | number of puzzles |
| `--seed` | random | makes the output reproducible |
| `--strategy` | `balanced` | removal order: `balanced` (guided: removes first from the most crowded units) or `random` |
| `--min-clues` / `--max-clues` | per level | bounds on the number of givens |
| `--max-attempts` | `200` | full grids tried before returning the closest match |
| `--time-limit` | none | seconds per puzzle |
| `--strict` | off | exit with code 2 if the target level is not reached |
| `--no-certify` | off | skip the final independent re-check |
| `--proof-dir` | none | write `puzzle_k.cnf` + `puzzle_k.drat` |
| `-f/--format` | `text` | `text`, `json`, `line` (one 81-char string per puzzle) |
| `--show-solution`, `--show-log` | off | print the solution / every removal step and its verdict |

## HTTP API

The generator is also served over HTTP with FastAPI ([sudoku_gen/api.py](sudoku_gen/api.py)):

```bash
python -m sudoku_gen serve --port 8000        # or: uvicorn sudoku_gen.api:app --reload
```

Interactive docs are at `http://localhost:8000/docs`.

| Method & path | Purpose |
|---|---|
| `GET /health` | liveness check |
| `GET /options` | difficulty levels, symmetries, size rules, request limits |
| `GET /generate?…` | generate grids; the parameters go in the query string |
| `POST /generate` | the same, with the parameters in a JSON body |
| `POST /verify` `{"puzzle": "…"}` | SAT uniqueness check; returns the solution if it is unique |
| `POST /rate` `{"puzzle": "…"}` | human-technique grade (422 if the puzzle is not unique) |

`/generate` parameters: `difficulty` (`easy`…`master` or `1`–`5`), `size`, `box` (`2x3`), `symmetry`, `count` (≤ 20), `seed`, `strategy`, `min_clues`, `max_clues`, `max_attempts` (≤ 500), `time_limit` (seconds per puzzle, default 10, max 30), `strict`, `include_solution`, `include_rows`.

```bash
curl "localhost:8000/generate?difficulty=expert&symmetry=rotational&count=2"
curl -X POST localhost:8000/generate -H 'content-type: application/json' \
     -d '{"difficulty": "hard", "size": 6, "include_solution": false}'
```

Each grid comes back as a string (`puzzle`, `solution`; `.` marks an empty cell) and, unless `include_rows=false`, as 2-D arrays (`puzzle_rows`, `solution_rows`; `0` marks an empty cell). The response also carries the measured `difficulty` (level, score, techniques used), the `certificate` (uniqueness proof result), `clues`, `matched` and `elapsed`. Invalid parameters return 422, and so does `strict=true` when the target level cannot be reached.

## Web front (Angular)

Pauline's Angular page is in [front/](front). It lets you choose a level, loads a grid from the API (`GET /api/generate?difficulty=…&count=1`), checks each number you type against its row, column and box, and can show the solution.

The API serves every endpoint both at `/…` and at `/api/…`. Two ways to run the app:

```bash
# one process: FastAPI serves the built front at http://localhost:8000
cd front && npm ci && npm run build && cd ..
.venv/bin/python -m sudoku_gen serve --port 8000
```

```bash
# development: ng serve forwards /api to the backend (front/proxy.conf.json)
.venv/bin/python -m sudoku_gen serve --port 8000     # terminal 1
cd front && npm start                                 # terminal 2, http://localhost:4200
```

The page's levels map to the API like this: Facile → `easy`, Moyen → `medium`, Difficile → `hard`, Expert → `expert`, Très difficile → `master`.

## How it works

```
 full grid synthesis ──► guided removal (orbit by orbit) ──► grading ──► certification
   SAT + random phases     each step: 1 incremental SAT call     human solver    fresh solver
   + validity-preserving   UNSAT(P ∧ ¬S) ⇒ unique ⇒ keep          level + score   (+ DRAT proof)
   shuffles                cap: hardest technique ≤ target
```

### 1. SAT encoding ([sudoku_gen/sat.py](sudoku_gen/sat.py))

Boolean variable `x(r,c,v)` means "cell (r,c) holds v". The encoding is the *extended* one (Simonis 2005), with *exactly one* constraints for every cell and for every (unit, value) pair. The redundant half of these constraints lets unit propagation alone solve most easy grids. Clues are passed as **assumptions**, so one incremental solver (CaDiCaL 1.9.5) serves all queries.

### 2. Uniqueness through a blocking clause

Let **S** be the full grid that the puzzle is carved from. Puzzle **P** has a unique solution iff `CNF(P) ∧ ¬S` is **UNSAT**, where `¬S = ⋁ ¬x(r,c,S[r][c])` is the blocking clause of S.

- `UniquenessOracle` loads `base CNF + ¬S` once. Each tentative removal then costs one `solve(assumptions=clues(P))`. UNSAT proves the step is unique. SAT returns a second solution as a counter-example, and the removal is rejected.
- `count_solutions` handles the general case where no solution is known. It solves, adds the blocking clause of the model, and repeats until UNSAT or the limit is reached. If it stops below the limit, the enumeration was exhaustive.
- `certify` re-checks the final puzzle with a fresh solver. Glucose 4 can also emit a **DRAT refutation** of `P ∧ ¬S` that `drat-trim` can check on its own.
- `certify` then asks a second, independent solver for confirmation: Daphnée's backtracking solver ([sudoku_gen/solveur.py](sudoku_gen/solveur.py), wrapped by [sudoku_gen/backtracking.py](sudoku_gen/backtracking.py)). It must also find exactly one solution, and the same one. A certificate is `ok` only when SAT and backtracking agree. Plain backtracking gets too slow on large sparse grids, so this check runs for sizes ≤ 9 only; above that, `backtrack_unique` is `null` and SAT alone is the proof.

### 3. Generation: full grid, then guided removal ([sudoku_gen/generator.py](sudoku_gen/generator.py))

- **Full grid.** SAT fills an empty grid with randomized decision phases and a random first row. Validity-preserving transformations then shuffle it: digit relabeling, row and column permutations inside bands and stacks, band and stack permutations, and transposition when boxes are square.
- **Removal by symmetry orbits.** Cells are grouped into orbits of the chosen symmetry, and a whole orbit is removed at a time, so the pattern stays symmetric. The `balanced` strategy removes first from the units that hold the most clues (with random jitter), which keeps givens evenly spread.
- **A proof at every step.** A removal is kept only if (a) the oracle returns UNSAT and (b) the human solver can still solve the puzzle without any technique above the target level. Rejected orbits are never retried: removing clues can only add solutions, so a removal that broke uniqueness once would break it again.
- **Calibration loop.** When the result is easier than the target, a local search puts 1–2 orbits back and digs elsewhere, keeping the hardest result. If that fails, a new full grid is tried.

### 4. Difficulty grading ([sudoku_gen/human.py](sudoku_gen/human.py))

The reference solver works on candidate bitmasks. At each step it applies the **easiest** technique that makes progress, as Sudoku Explainer and HoDoKu do. The level is the hardest technique needed. The score is a weighted count of every technique application and gives finer grading within a level.

| Level | Required technique (hardest) | Profile (9×9) |
|---|---|---|
| 1 easy | hidden single | ≥ 36 clues, cap = hidden singles only |
| 2 medium | naked single | ≥ 28 clues |
| 3 hard | locked candidates, naked/hidden pair | no floor, cap = level 3 |
| 4 expert | naked/hidden triple & quad, X-wing, swordfish, XY-wing, XYZ-wing | cap = level 4 |
| 5 master | none of the above suffices: trial and error needed (guesses counted) | no cap |

Clue floors scale with the grid (`ratio × n²`).

## Test bench: 100 grids ([benchmark_results/](benchmark_results))

`python -m sudoku_gen benchmark -n 100` generates 20 puzzles per level (9×9, seed 2026). In addition to the human grade, it measures each puzzle with two solvers that know nothing about techniques. Daphnée's MRV backtracking solver gives the "temps de résolution" measure: nodes and time to solve, plus nodes to solve *and* prove uniqueness. A fresh SAT solve is also timed.

| Level | Clues (mean) | Median score | Backtracking nodes (solve) | Backtracking time | Backtracking nodes (solve + prove) | Median generation time | Hardest techniques seen |
|---|---|---|---|---|---|---|---|
| easy | 36 | 45 | 46 | 0.10 ms | 46 | 0.03 s | hidden single |
| medium | 28 | 55 | 84 | 0.33 ms | 161 | 0.06 s | naked single |
| hard | 23.6 | 78 | 422 | 1.2 ms | 807 | 0.08 s | locked candidates, pairs |
| expert | 23.3 | 131 | 369 | 1.0 ms | 800 | 0.23 s | hidden triple, swordfish, XY/XYZ-wing |
| master | 23.7 | 156 | 474 | 1.6 ms | 972 | 0.05 s | trial and error |

- **100 / 100** puzzles certified unique three times: by the incremental oracle during generation, by the fresh SAT re-check, and by Daphnée's backtracking solver.
- **100 / 100** puzzles land on their target level (see the confusion matrix).
- The human score and the backtracking effort agree: **Spearman ρ ≈ 0.73**. Hard, expert and master are close in backtracking nodes, though. Brute force barely notices X-wings, which is why the technique-based grader is the one that separates those levels.
- Wall time for all 100 puzzles: about 13 s.

![distribution](benchmark_results/difficulty_distribution.png)
![effort](benchmark_results/solver_effort_vs_score.png)

## Tests

```bash
.venv/bin/python -m pytest -q
```

The 84 tests cover:

- SAT solution counts compared against Daphnée's backtracking solver (including the 288 solutions of the empty 4×4 grid), and her solver compared against a tiny naive backtracker.
- SAT and backtracking agreeing on generated puzzles of every level, both for unique puzzles and for puzzles with clues removed.
- Replaying the removal log: every accepted step is unique, and every rejected step really has ≥ 2 solutions, according to both SAT and backtracking.
- Each level hitting its target.
- Symmetry of the output.
- Soundness of the human solver: no wrong placement, and no true candidate ever removed.
- Unit tests for X-wing, XY-wing and naked pairs.
- The CLI, the benchmark and the HTTP API.

## Limitations

- On 4×4 grids only *easy* can be reached, because the grid is too small for harder techniques. The generator returns the closest puzzle with a warning, or exit code 2 with `--strict`.
- On 9×9, SAT solving time is about 4 ms for every puzzle and does not separate the levels; it is dominated by loading the encoding. Backtracking nodes and the human score are the measures that discriminate.
- The thresholds (clue floors, technique ladder) were tuned on 9×9. Larger grids work (16×16 takes a few seconds per puzzle) but have not been calibrated against an external rating.

## References

- H. Simonis, *Sudoku as a Constraint Problem*, CP Workshop on Modeling and Reformulating CSPs, 2005.
- I. Lynce, J. Ouaknine, *Sudoku as a SAT Problem*, AIMATH 2006.
- CoursIA notebooks: Z3-18-Sudoku-Modes, App-20-SudokuBenchmark.
