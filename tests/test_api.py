import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from sudoku_gen.api import app  # noqa: E402
from sudoku_gen.grid import Grid  # noqa: E402
from sudoku_gen.sat import has_unique_solution  # noqa: E402

client = TestClient(app)
EASY = "53..7....6..195....98....6.8...6...34..8.3..17...2...6.6....28....419..5....8..79"


def test_health_and_options():
    assert client.get("/health").json()["status"] == "ok"
    opts = client.get("/options").json()
    assert [d["name"] for d in opts["difficulties"]] == \
        ["easy", "medium", "hard", "expert", "master"]


def test_generate_get():
    r = client.get("/generate", params={"difficulty": "hard", "symmetry": "rotational",
                                        "count": 2, "seed": 3})
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == 2
    for p in data["puzzles"]:
        assert p["matched"] and p["certificate"]["ok"]
        assert p["difficulty"]["name"] == "hard"
        assert len(p["puzzle_rows"]) == 9 and len(p["solution"]) == 81
        assert has_unique_solution(Grid.from_string(p["puzzle"]))


def test_generate_post_seeded_is_reproducible():
    body = {"difficulty": "4", "seed": 7, "include_rows": False}
    a = client.post("/generate", json=body).json()["puzzles"][0]
    b = client.post("/generate", json=body).json()["puzzles"][0]
    assert a["puzzle"] == b["puzzle"] and "puzzle_rows" not in a
    assert a["difficulty"]["level"] == 4


def test_generate_other_size_without_solution():
    r = client.post("/generate", json={"size": 6, "difficulty": "easy",
                                       "include_solution": False}).json()
    p = r["puzzles"][0]
    assert p["size"] == 6 and p["box"] == [2, 3] and "solution" not in p


@pytest.mark.parametrize("params", [
    {"difficulty": "nightmare"}, {"size": 7}, {"size": 64}, {"count": 1000},
    {"box": "2x2", "size": 9}, {"symmetry": "spiral"}, {"time_limit": 999},
])
def test_generate_rejects_bad_parameters(params):
    assert client.get("/generate", params=params).status_code == 422


def test_strict_unreachable():
    r = client.post("/generate", json={"size": 4, "difficulty": "master",
                                       "max_attempts": 3, "strict": True})
    assert r.status_code == 422


def test_verify_and_rate():
    v = client.post("/verify", json={"puzzle": EASY}).json()
    assert v["ok"] and v["solution"].startswith("534678912")
    assert not client.post("/verify", json={"puzzle": "." * 81}).json()["unique"]
    r = client.post("/rate", json={"puzzle": EASY}).json()
    assert r["name"] == "easy"
    assert client.post("/rate", json={"puzzle": "." * 81}).status_code == 422
    assert client.post("/rate", json={"puzzle": "x" * 81}).status_code == 422


def test_api_prefix_used_by_front():
    # the Angular service calls GET /api/generate?difficulty=...&count=1
    r = client.get("/api/generate", params={"difficulty": "master", "count": 1, "seed": 1})
    assert r.status_code == 200
    p = r.json()["puzzles"][0]
    assert p["difficulty"]["name"] == "master"
    assert len(p["puzzle_rows"]) == 9 and len(p["solution_rows"][0]) == 9
    assert client.get("/api/health").json()["status"] == "ok"


def test_cors_for_angular_dev_server():
    r = client.get("/health", headers={"Origin": "http://localhost:4200"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:4200"
