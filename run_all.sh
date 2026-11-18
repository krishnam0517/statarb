#!/bin/bash
set -e

echo "=========================================================="
echo "       STAT-ARB REPRODUCIBILITY PIPELINE STARTING         "
echo "=========================================================="

# 1. Run Unit Tests (Lookahead & Invariant checks)
echo -n "[1/4] Running unit tests..."
python tests/test_no_lookahead.py > /dev/null 2>&1
python tests/test_portfolio_invariant.py > /dev/null 2>&1
echo " [PASSED]"

# 2. Run Master Validation Suite (Walk-forward, DSR, PBO, Stress tests)
echo "[2/4] Executing master validation suite (Walk-Forward & DSR)..."
python run_final_validation.py

# 3. Run Multi-Pair Portfolio Backtest
echo "[3/4] Running multi-pair portfolio execution backtest..."
python run_portfolio_backtest.py > /dev/null 2>&1
echo "Multi-pair portfolio simulation completed."

# 4. Generate Interactive HTML Tear Sheet
echo "[4/4] Generating HTML tear sheet..."
python generate_html_report.py

echo "=========================================================="
echo "       PIPELINE COMPLETE! ALL RESULTS REPRODUCED.         "
echo "       Output: statarb_tear_sheet.html                    "
echo "=========================================================="
EOF

# Make script executable
chmod +x run_all.sh