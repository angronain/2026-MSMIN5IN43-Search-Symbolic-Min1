#!/usr/bin/env bash
# One-command launcher for the CineDoku Sudoku project.
#
#   ./run.sh            install what's missing, build the front, start the app
#                       on http://localhost:8000 (front + API in one process)
#   ./run.sh dev        backend on :8000 + Angular dev server on :4200 (live reload)
#   ./run.sh api        backend/API only on :8000 (docs at /docs)
#   ./run.sh test       run the Python test suite
#   ./run.sh bench      run the 100-grid benchmark (results in benchmark_results/)
#   ./run.sh compare    compare with a simple baseline generator (20 grids per level)
#   ./run.sh verify     re-check the benchmark grids with the independent verifier
#   ./run.sh setup      only install dependencies and build the front
#
# Options (environment variables): PORT=8000  FRONT_PORT=4200  NO_BROWSER=1
set -euo pipefail

cd "$(dirname "$0")"
ROOT="$(pwd)"
VENV="$ROOT/.venv"
PY="$VENV/bin/python"
PORT="${PORT:-8000}"
FRONT_PORT="${FRONT_PORT:-4200}"
MODE="${1:-start}"

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

need() { command -v "$1" >/dev/null 2>&1 || fail "$1 is not installed. $2"; }

setup_python() {
  if [ ! -x "$PY" ]; then
    need python3 "Install Python 3.10+ from https://www.python.org/downloads/"
    say "Creating Python virtual environment in .venv"
    python3 -m venv "$VENV"
  fi
  # Reinstall only when requirements.txt changed since the last install.
  local stamp="$VENV/.requirements.stamp"
  if [ ! -f "$stamp" ] || [ requirements.txt -nt "$stamp" ]; then
    say "Installing Python dependencies"
    PIP_USER=0 "$PY" -m pip install --quiet --disable-pip-version-check -r requirements.txt
    touch "$stamp"
  fi
}

setup_front() {
  need npm "Install Node.js 20+ from https://nodejs.org/"
  if [ ! -d front/node_modules ] || [ front/package-lock.json -nt front/node_modules ]; then
    say "Installing front dependencies (npm ci)"
    (cd front && npm ci --no-audit --no-fund --loglevel=error)
  fi
}

build_front() {
  setup_front
  say "Building the Angular front"
  (cd front && npx ng build --configuration production >/dev/null)
}

open_browser() {
  [ -n "${NO_BROWSER:-}" ] && return 0
  local url="$1"
  (
    # wait until the server answers, then open the page
    for _ in $(seq 1 60); do
      curl -s -o /dev/null "$url" && break
      sleep 0.5
    done
    if command -v open >/dev/null 2>&1; then open "$url"
    elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$url" >/dev/null 2>&1
    fi
  ) &
}

port_free() {
  ! (command -v lsof >/dev/null 2>&1 && lsof -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1)
}

check_port() {
  port_free "$1" || fail "port $1 is already in use. Stop the other program or run with PORT=<other port>."
}

case "$MODE" in
  start)
    setup_python
    build_front
    check_port "$PORT"
    say "Starting the app on http://localhost:$PORT  (API docs: /docs, Ctrl-C to stop)"
    open_browser "http://localhost:$PORT"
    exec "$PY" -m sudoku_gen serve --host 127.0.0.1 --port "$PORT"
    ;;

  dev)
    setup_python
    setup_front
    [ "$PORT" = "8000" ] || fail "dev mode uses port 8000 (front/proxy.conf.json points there)"
    check_port "$PORT"
    check_port "$FRONT_PORT"
    say "Backend on http://localhost:$PORT, front with live reload on http://localhost:$FRONT_PORT"
    say "Ctrl-C stops both"
    "$PY" -m sudoku_gen serve --host 127.0.0.1 --port "$PORT" --reload &
    BACK_PID=$!
    (cd front && exec ./node_modules/.bin/ng serve --port "$FRONT_PORT") &
    FRONT_PID=$!
    stop_all() {
      trap - INT TERM EXIT
      kill "$BACK_PID" "$FRONT_PID" 2>/dev/null || true
      wait 2>/dev/null || true
      say "Stopped"
      exit 0
    }
    trap stop_all INT TERM EXIT
    open_browser "http://localhost:$FRONT_PORT"
    # if either server dies, stop the other one too
    while kill -0 "$BACK_PID" 2>/dev/null && kill -0 "$FRONT_PID" 2>/dev/null; do
      sleep 1
    done
    stop_all
    ;;

  api)
    setup_python
    check_port "$PORT"
    say "API on http://localhost:$PORT  (docs: http://localhost:$PORT/docs)"
    open_browser "http://localhost:$PORT/docs"
    exec "$PY" -m sudoku_gen serve --host 127.0.0.1 --port "$PORT"
    ;;

  test)
    setup_python
    exec "$PY" -m pytest -q
    ;;

  bench)
    setup_python
    exec "$PY" -m sudoku_gen benchmark -n "${N:-100}" --out benchmark_results
    ;;

  compare)
    setup_python
    exec "$PY" -m sudoku_gen compare --per-level "${N:-20}" --out benchmark_results
    ;;

  verify)
    setup_python
    exec "$PY" -m sudoku_gen.verifier --csv benchmark_results/results.csv
    ;;

  setup)
    setup_python
    build_front
    say "Everything is installed. Run ./run.sh to start."
    ;;

  -h|--help|help)
    awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"
    ;;

  *)
    fail "unknown command '$MODE'. Try: ./run.sh help"
    ;;
esac
