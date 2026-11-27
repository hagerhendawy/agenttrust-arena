#!/usr/bin/env sh
# Pipeline smoke test with the mock agent (numbers are NOT research results).
set -e
python -m pytest -q tests
python -m agenttrust.cli run --agent mock-naive --out results_demo
python -m agenttrust.cli report --results results_demo/results.csv --out results_demo/card.md
echo "Open results_demo/card.md"
