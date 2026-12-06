"""HTTP API (FastAPI) around the certified generator.

Run:
    uvicorn sudoku_gen.api:app --reload            # or: python -m sudoku_gen serve

Endpoints:
    GET  /health
    GET  /options                    levels, symmetries, sizes, limits
    GET  /generate?difficulty=hard&symmetry=rotational&count=3
    POST /generate                   same parameters as a JSON body
    POST /verify   {"puzzle": "..."} SAT uniqueness check
    POST /rate     {"puzzle": "..."} human-technique grade

Every endpoint is also served under the ``/api`` prefix (``/api/generate`` ...),
which is what the Angular front calls. If the front has been built
(``cd front && npm run build``), its files are served at ``/`` so one process
runs the whole app.

Interactive docs are served at /docs (Swagger UI) and /redoc.
"""

from __future__ import annotations

from typing import List, Literal, Optional

import os

from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .generator import (PROFILES, SYMMETRIES, Generator, GeneratorConfig,
                        parse_difficulty)
from .grid import DIFFICULTY_NAMES, Geometry, Grid
from .human import rate as human_rate
from .sat import certify

# Guard rails: generation is CPU-bound, keep a single request bounded.
MAX_COUNT = 20
MAX_SIZE = 16
MAX_TIME_LIMIT = 30.0
DEFAULT_TIME_LIMIT = 10.0
MAX_ATTEMPTS = 500

Difficulty = Literal["easy", "medium", "hard", "expert", "master",
                     "1", "2", "3", "4", "5"]
Symmetry = Literal["none", "rotational", "rot90", "horizontal", "vertical",
                   "diagonal", "antidiagonal", "dihedral"]


class GenerateRequest(BaseModel):
    difficulty: Difficulty = "medium"
    size: int = Field(9, ge=4, le=MAX_SIZE, description="grid size n")
    box: Optional[str] = Field(None, pattern=r"^\d+x\d+$",
                               description="box shape ROWSxCOLS, e.g. 2x3")
    symmetry: Symmetry = "none"
    count: int = Field(1, ge=1, le=MAX_COUNT)
    seed: Optional[int] = Field(None, description="for reproducible output")
    strategy: Literal["balanced", "random"] = "balanced"
    min_clues: Optional[int] = Field(None, ge=0)
    max_clues: Optional[int] = Field(None, ge=0)
    max_attempts: int = Field(200, ge=1, le=MAX_ATTEMPTS)
    time_limit: float = Field(DEFAULT_TIME_LIMIT, gt=0, le=MAX_TIME_LIMIT,
                              description="seconds per puzzle")
    strict: bool = Field(False, description="422 if the level is not reached")
    include_solution: bool = True
    include_rows: bool = Field(True, description="also return the grids as 2-D arrays")


class PuzzleRequest(BaseModel):
    puzzle: str = Field(..., min_length=16,
                        description="row-major string, '.' or '0' for blanks")


class Certificate(BaseModel):
    ok: bool
    unique: bool
    solutions_found: int
    backtrack_unique: Optional[bool] = None
    backtrack_nodes: int = 0
    proof_lines: int = 0
    method: str = ("SAT: UNSAT(P AND NOT S) via blocking clause; "
                   "confirmed by backtracking (Daphnée's solver) for n <= 9")


class RatingOut(BaseModel):
    level: int
    name: str
    score: float
    solved_logically: bool
    guesses: int
    hardest: str
    steps: int
    counts: dict


class PuzzleOut(BaseModel):
    puzzle: str
    solution: Optional[str] = None
    puzzle_rows: Optional[List[List[int]]] = None
    solution_rows: Optional[List[List[int]]] = None
    size: int
    box: List[int]
    clues: int
    target: str
    matched: bool
    difficulty: RatingOut
    symmetry: str
    seed: Optional[int]
    attempts: int
    elapsed: float
    certificate: Optional[Certificate]


class GenerateResponse(BaseModel):
    count: int
    puzzles: List[PuzzleOut]


app = FastAPI(
    title="Certified Sudoku generator",
    version=__version__,
    description="Generates Sudoku grids whose uniqueness is proved by SAT at "
                "every removal step, calibrated on 5 difficulty levels.",
)
# The Angular dev server (ng serve, port 4200) may call the API directly.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200", "http://127.0.0.1:4200"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
router = APIRouter()


def _geometry(size: int, box: Optional[str]) -> Geometry:
    br = bc = 0
    if box:
        br, bc = (int(x) for x in box.split("x"))
    return Geometry(size, br, bc)


def _parse_puzzle(text: str) -> Grid:
    try:
        return Grid.from_string(text)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


def _generate(req: GenerateRequest) -> GenerateResponse:
    try:
        geo = _geometry(req.size, req.box)
        cfg = GeneratorConfig(
            size=geo.n, box_rows=geo.box_rows, box_cols=geo.box_cols,
            difficulty=parse_difficulty(req.difficulty), symmetry=req.symmetry,
            seed=req.seed, strategy=req.strategy, min_clues=req.min_clues,
            max_clues=req.max_clues, max_attempts=req.max_attempts,
            time_limit=req.time_limit, certify=True,
        )
        gen = Generator(cfg)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    out: List[PuzzleOut] = []
    for _ in range(req.count):
        res = gen.generate_one()
        if req.strict and not res.matched:
            raise HTTPException(
                status_code=422,
                detail=f"target {res.difficulty!r} not reached (got "
                       f"{res.rating.name!r}); small grids cannot reach every level")
        c = res.certificate
        out.append(PuzzleOut(
            puzzle=res.puzzle.to_string(),
            solution=res.solution.to_string() if req.include_solution else None,
            puzzle_rows=res.puzzle.to_rows() if req.include_rows else None,
            solution_rows=(res.solution.to_rows()
                           if req.include_rows and req.include_solution else None),
            size=geo.n, box=[geo.box_rows, geo.box_cols],
            clues=res.puzzle.num_clues, target=res.difficulty, matched=res.matched,
            difficulty=RatingOut(**res.rating.as_dict()),
            symmetry=res.symmetry, seed=req.seed, attempts=res.attempts,
            elapsed=round(res.elapsed, 4),
            certificate=Certificate(**c.as_dict()) if c else None,
        ))
    return GenerateResponse(count=len(out), puzzles=out)


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/options")
def options() -> dict:
    return {
        "difficulties": [
            {"level": p.level, "name": name, "max_technique_level": p.cap,
             "min_clue_ratio": p.min_clue_ratio}
            for name, p in PROFILES.items()
        ],
        "symmetries": list(SYMMETRIES),
        "sizes": "any composite n in 4..16 (box ROWSxCOLS with ROWS*COLS = n)",
        "limits": {"max_count": MAX_COUNT, "max_size": MAX_SIZE,
                   "max_time_limit": MAX_TIME_LIMIT, "max_attempts": MAX_ATTEMPTS},
    }


# Sync handlers: FastAPI runs them in its thread pool, so a long generation
# does not block the event loop.
@router.get("/generate", response_model=GenerateResponse, response_model_exclude_none=True)
def generate_get(
    difficulty: Difficulty = "medium",
    size: int = Query(9, ge=4, le=MAX_SIZE),
    box: Optional[str] = Query(None, pattern=r"^\d+x\d+$"),
    symmetry: Symmetry = "none",
    count: int = Query(1, ge=1, le=MAX_COUNT),
    seed: Optional[int] = None,
    strategy: Literal["balanced", "random"] = "balanced",
    min_clues: Optional[int] = Query(None, ge=0),
    max_clues: Optional[int] = Query(None, ge=0),
    max_attempts: int = Query(200, ge=1, le=MAX_ATTEMPTS),
    time_limit: float = Query(DEFAULT_TIME_LIMIT, gt=0, le=MAX_TIME_LIMIT),
    strict: bool = False,
    include_solution: bool = True,
    include_rows: bool = True,
) -> GenerateResponse:
    return _generate(GenerateRequest(**{k: v for k, v in locals().items()}))


@router.post("/generate", response_model=GenerateResponse, response_model_exclude_none=True)
def generate_post(req: GenerateRequest) -> GenerateResponse:
    return _generate(req)


@router.post("/verify")
def verify(req: PuzzleRequest) -> dict:
    p = _parse_puzzle(req.puzzle)
    if p.geo.n > MAX_SIZE:
        raise HTTPException(status_code=422, detail=f"size above {MAX_SIZE}")
    cert = certify(p)
    return {"puzzle": p.to_string(), **cert.as_dict(),
            "solution": cert.solution.to_string() if cert.solution else None}


@router.post("/rate")
def rate(req: PuzzleRequest) -> dict:
    p = _parse_puzzle(req.puzzle)
    if p.geo.n > MAX_SIZE:
        raise HTTPException(status_code=422, detail=f"size above {MAX_SIZE}")
    cert = certify(p)
    if not cert.unique:
        raise HTTPException(status_code=422,
                            detail=f"not a valid puzzle: {cert.solutions_found} "
                                   "solution(s) found (need exactly 1)")
    r = human_rate(p, cert.solution)
    return {"puzzle": p.to_string(), "clues": p.num_clues, **r.as_dict()}


assert set(DIFFICULTY_NAMES) <= set(Difficulty.__args__)  # keep Literal in sync

app.include_router(router)
app.include_router(router, prefix="/api")

# Serve the built Angular front (front/dist/sudoku/browser) at "/", if present.
FRONT_DIST = os.environ.get(
    "SUDOKU_FRONT_DIST",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "front", "dist", "sudoku", "browser"))
if os.path.isdir(FRONT_DIST):
    app.mount("/", StaticFiles(directory=FRONT_DIST, html=True), name="front")
