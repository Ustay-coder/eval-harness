#!/usr/bin/env bash
# The steps of the CI jobs. .github/workflows/evals.yml runs this same script.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export EVALHARNESS_APP=examples.deskpilot.app:APP

# Each job runs in a subshell, so the trap and PATH end with the job.
fresh_venv() {
  venv=$(mktemp -d)
  trap 'rm -rf "$venv"' EXIT
  python3.13 -m venv "$venv"
  PATH="$venv/bin:$PATH"
}

level-1() (
  fresh_venv
  pip install -e '.[claude,dev]'
  ruff check .
  mypy
  pytest -q
  evalharness replay
)

golden-gate() (
  fresh_venv
  pip install -e .
  evalharness run --agent sim-fixed --judge keyword
  evalharness gate
)

case "$*" in
  "" | level-1 | golden-gate) ;;
  *) echo "usage: scripts/ci.sh [level-1|golden-gate]" >&2; exit 2 ;;
esac
command -v python3.13 >/dev/null || { echo "ci.sh: python3.13 not found on PATH" >&2; exit 2; }

# No `||` or `if` around the jobs: bash would then ignore `set -e` inside them.
if [ $# -eq 0 ]; then
  level-1
  golden-gate
else
  "$1"
fi
