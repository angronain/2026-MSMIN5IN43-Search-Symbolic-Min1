"""Command-line interface.

    python -m sudoku_gen generate -d hard -s rotational -n 3
    python -m sudoku_gen generate --size 6 -d expert --format json
    python -m sudoku_gen rate "53..7....6..195....98....6.8...6...34..8.3..1..."
    python -m sudoku_gen verify "<puzzle>" --proof proof.drat
    python -m sudoku_gen benchmark -n 100 --out benchmark_results
    python -m sudoku_gen serve --port 8000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

from .generator import SYMMETRIES, Generator, GeneratorConfig
from .grid import DIFFICULTY_NAMES, Geometry, Grid
from .human import rate
from .sat import certify, write_dimacs


def _box(spec: Optional[str]):
    if not spec:
        return 0, 0
    try:
        r, c = spec.lower().split("x")
        return int(r), int(c)
    except ValueError:
        raise argparse.ArgumentTypeError("box must look like 3x3 or 2x3")


def _read_puzzles(args) -> List[str]:
    items = list(args.puzzle or [])
    if args.file:
        with open(args.file) as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    items.append(line.split()[-1])
    if not items and not sys.stdin.isatty():
        items = [l.strip() for l in sys.stdin if l.strip()]
    if not items:
        raise SystemExit("no puzzle given")
    return items


def cmd_generate(args) -> int:
    br, bc = _box(args.box)
    cfg = GeneratorConfig(
        size=args.size, box_rows=br, box_cols=bc, difficulty=args.difficulty,
        symmetry=args.symmetry, seed=args.seed, strategy=args.strategy,
        min_clues=args.min_clues, max_clues=args.max_clues,
        max_attempts=args.max_attempts, time_limit=args.time_limit,
        certify=not args.no_certify, proof=bool(args.proof_dir),
        keep_log=args.show_log,
    )
    gen = Generator(cfg)
    out = open(args.output, "w") if args.output else sys.stdout
    results = []
    status = 0
    for k in range(args.count):
        res = gen.generate_one()
        results.append(res)
        if not res.matched:
            status = 2
            print(f"warning: puzzle {k + 1} rated {res.rating.name!r}, target "
                  f"{res.difficulty!r} not reached in {res.attempts} attempts "
                  f"(small grids cannot reach every level)", file=sys.stderr)
            if args.strict:
                return 2
        if args.proof_dir and res.certificate is not None:
            os.makedirs(args.proof_dir, exist_ok=True)
            base = os.path.join(args.proof_dir, f"puzzle_{k + 1}")
            write_dimacs(res.puzzle, res.solution, base + ".cnf")
            with open(base + ".drat", "w") as fh:
                fh.write("\n".join(res.certificate.proof) + "\n")
        if args.format == "line":
            print(res.puzzle.to_string(), file=out)
        elif args.format == "text":
            r = res.rating
            print(f"# Puzzle {k + 1}/{args.count}  level={r.name} ({r.level}/5)  "
                  f"score={r.score:.0f}  clues={res.puzzle.num_clues}  "
                  f"hardest={r.hardest or '-'}  symmetry={res.symmetry}", file=out)
            print(res.puzzle.pretty(), file=out)
            if args.show_solution:
                print("# solution", file=out)
                print(res.solution.pretty(), file=out)
            cert = res.certificate
            print(f"# {res.puzzle.to_string()}", file=out)
            bt = (f", backtracking confirms ({cert.backtrack_nodes} nodes)"
                  if cert and cert.backtrack_unique else "")
            print(f"# uniqueness: {'proved (UNSAT of P AND NOT S)' + bt if cert and cert.ok else 'not certified'}"
                  f"; {res.removals_accepted}/{res.removals_tried} removals kept (all attempts), "
                  f"{int(res.sat['calls'])} SAT calls, {res.attempts} attempt(s), "
                  f"{res.elapsed:.2f}s", file=out)
            if args.show_log:
                for s in res.log:
                    print(f"#   remove {s.cells} -> {s.clues_after} clues: {s.reason}", file=out)
            print(file=out)
    if args.format == "json":
        payload = [r.as_dict() for r in results]
        json.dump(payload if args.count > 1 else payload[0], out, indent=2)
        print(file=out)
    if out is not sys.stdout:
        out.close()
    return status


def cmd_rate(args) -> int:
    for s in _read_puzzles(args):
        p = Grid.from_string(s)
        cert = certify(p)
        if not cert.unique:
            print(json.dumps({"puzzle": s, "error": f"{cert.solutions_found} solution(s) found; "
                              "not a valid puzzle"}))
            continue
        r = rate(p, cert.solution)
        print(json.dumps({"puzzle": s, "clues": p.num_clues, **r.as_dict()}))
    return 0


def cmd_verify(args) -> int:
    status = 0
    for s in _read_puzzles(args):
        p = Grid.from_string(s)
        cert = certify(p, with_proof=bool(args.proof))
        if args.proof and cert.solution is not None:
            write_dimacs(p, cert.solution, args.proof + ".cnf")
            with open(args.proof, "w") as fh:
                fh.write("\n".join(cert.proof) + "\n")
        print(json.dumps({"puzzle": s, **cert.as_dict(),
                          "solution": cert.solution.to_string() if cert.solution else None}))
        status |= 0 if cert.ok else 1
    return status


def cmd_benchmark(args) -> int:
    from .bench import run_benchmark
    summary = run_benchmark(n=args.n, size=args.size, symmetry=args.symmetry,
                            seed=args.seed, out_dir=args.out, plot=not args.no_plot,
                            verbose=not args.quiet)
    print(json.dumps(summary, indent=2))
    return 0 if summary["certified"] == summary["n"] else 1


def cmd_compare(args) -> int:
    from .baseline import run_comparison
    summary = run_comparison(per_level=args.per_level, size=args.size, seed=args.seed,
                             out_dir=args.out, plot=not args.no_plot,
                             verbose=not args.quiet)
    print(json.dumps(summary, indent=2))
    return 0


def cmd_serve(args) -> int:
    import uvicorn
    uvicorn.run("sudoku_gen.api:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sudoku_gen", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="generate certified puzzles")
    g.add_argument("-d", "--difficulty", default="medium",
                   help=f"one of {', '.join(DIFFICULTY_NAMES)} or 1-5 (default medium)")
    g.add_argument("--size", type=int, default=9, help="grid size n (default 9)")
    g.add_argument("--box", help="box shape ROWSxCOLS (default: most square)")
    g.add_argument("-s", "--symmetry", default="none", choices=SYMMETRIES)
    g.add_argument("-n", "--count", type=int, default=1)
    g.add_argument("--seed", type=int, help="random seed for reproducibility")
    g.add_argument("--strategy", choices=["balanced", "random"], default="balanced",
                   help="removal order: guided by unit load (balanced) or random")
    g.add_argument("--min-clues", type=int, help="never go below this many clues")
    g.add_argument("--max-clues", type=int, help="reject puzzles with more clues")
    g.add_argument("--max-attempts", type=int, default=200)
    g.add_argument("--time-limit", type=float, help="seconds per puzzle")
    g.add_argument("--strict", action="store_true", help="fail if the level is not reached")
    g.add_argument("--no-certify", action="store_true", help="skip the final re-check")
    g.add_argument("--proof-dir", help="write DIMACS + DRAT uniqueness proofs here")
    g.add_argument("-f", "--format", choices=["text", "json", "line"], default="text")
    g.add_argument("-o", "--output", help="write to file instead of stdout")
    g.add_argument("--show-solution", action="store_true")
    g.add_argument("--show-log", action="store_true", help="print every removal step")
    g.set_defaults(func=cmd_generate)

    for name, fn, hlp in (("rate", cmd_rate, "grade puzzles with the human solver"),
                          ("verify", cmd_verify, "prove uniqueness of puzzles")):
        r = sub.add_parser(name, help=hlp)
        r.add_argument("puzzle", nargs="*", help="puzzle string(s), '.' or 0 for blanks")
        r.add_argument("--file", help="file with one puzzle per line (last column)")
        if name == "verify":
            r.add_argument("--proof", help="write a DRAT proof to this path (+ .cnf)")
        r.set_defaults(func=fn)

    b = sub.add_parser("benchmark", help="generate N puzzles and plot statistics")
    b.add_argument("-n", type=int, default=100)
    b.add_argument("--size", type=int, default=9)
    b.add_argument("-s", "--symmetry", default="none", choices=SYMMETRIES)
    b.add_argument("--seed", type=int, default=2026)
    b.add_argument("--out", default="benchmark_results")
    b.add_argument("--no-plot", action="store_true")
    b.add_argument("-q", "--quiet", action="store_true")
    b.set_defaults(func=cmd_benchmark)

    c = sub.add_parser("compare", help="compare against a simple baseline generator")
    c.add_argument("--per-level", type=int, default=20)
    c.add_argument("--size", type=int, default=9)
    c.add_argument("--seed", type=int, default=2026)
    c.add_argument("--out", default="benchmark_results")
    c.add_argument("--no-plot", action="store_true")
    c.add_argument("-q", "--quiet", action="store_true")
    c.set_defaults(func=cmd_compare)

    sv = sub.add_parser("serve", help="run the HTTP API (FastAPI + uvicorn)")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--reload", action="store_true")
    sv.set_defaults(func=cmd_serve)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
