#!/bin/bash
set -euo pipefail

PYTHON="${PYTHON:-python3}"
UPDATE_DATA=false
RUN_TESTS=true

for argument in "$@"; do
    case "$argument" in
        --update-data)
            UPDATE_DATA=true
            ;;
        --skip-tests)
            RUN_TESTS=false
            ;;
        --help)
            echo "Usage: bash run_all.sh [--update-data] [--skip-tests]"
            exit 0
            ;;
        *)
            echo "Unknown option: $argument" >&2
            echo "Usage: bash run_all.sh [--update-data] [--skip-tests]" >&2
            exit 2
            ;;
    esac
done

echo "=========================================================="
echo "       STAT-ARB REPRODUCIBILITY PIPELINE STARTING         "
echo "=========================================================="

if [ "$UPDATE_DATA" = true ]; then
    echo "[1/5] Incrementally updating cleaned market data..."
    "$PYTHON" src/data_updater.py
fi

if [ "$RUN_TESTS" = true ]; then
    echo "Running lookahead and portfolio invariant tests..."
    "$PYTHON" tests/test_no_lookahead.py
    "$PYTHON" tests/test_portfolio_invariant.py
    echo "Tests passed."
fi

echo "Executing master validation suite (walk-forward, DSR, PBO, stress tests)..."
"$PYTHON" run_final_validation.py

echo "Running multi-pair portfolio execution backtest..."
"$PYTHON" run_portfolio_backtest.py
echo "Multi-pair portfolio simulation completed."

echo "Generating dashboard data and HTML tear sheet..."
"$PYTHON" generate_html_report.py

echo "=========================================================="
echo "       PIPELINE COMPLETE! ALL RESULTS REPRODUCED.         "
echo "       Outputs: dashboard_data.json, index.html,           "
echo "                statarb_tear_sheet.html                  "
echo "=========================================================="