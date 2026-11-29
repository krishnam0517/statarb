import os
import sys
import unittest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from generate_html_report import build_report_html


class ReportRenderingTests(unittest.TestCase):
    def test_build_report_embeds_real_series_and_escapes_generated_text(self):
        points = [
            {"date": "2024-01-02", "equity": 100_000.0},
            {"date": "2024-01-03", "equity": 101_250.0},
        ]
        metrics = {
            "start_equity": 100_000.0,
            "final_equity": 101_250.0,
            "total_return": 1.25,
            "cagr": 2.5,
            "sharpe": 1.1,
            "sortino": 1.4,
            "max_drawdown": -0.5,
        }

        report = build_report_html(points, metrics, "<script>alert(1)</script>")

        self.assertIn('"date": "2024-01-03", "equity": 101250.0', report)
        self.assertIn("+1.25%", report)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", report)
        self.assertIn('data-mode="drawdown"', report)
        self.assertIn('id="selected-pairs-body"', report)
        self.assertIn('id="trade-log-body"', report)
        self.assertIn('id="spread-chart"', report)
        self.assertIn('id="ticker-a-selector"', report)
        self.assertIn('id="ticker-b-selector"', report)
        self.assertIn('fetch("/dashboard_data.json"', report)
        self.assertIn("Cost stress test", report)
        self.assertIn("Probability of Backtest Overfitting", report)
        self.assertIn('id="hedge-comparison-body"', report)
        self.assertIn('id="methodology-stages"', report)
        self.assertIn('id="trade-pair-filter"', report)
        self.assertIn('data-diagnostic-mode="rolling-return"', report)
        self.assertIn('id="crisis-value"', report)
        self.assertNotIn("KO", report)
        self.assertNotIn("synthetic", report.lower())

    def test_build_report_formats_losses_and_flat_results_clearly(self):
        points = [
            {"date": "2024-01-02", "equity": 1_000.0},
            {"date": "2024-01-03", "equity": 900.0},
        ]
        metrics = {
            "start_equity": 1_000.0,
            "final_equity": 900.0,
            "total_return": -10.0,
            "cagr": -10.0,
            "sharpe": -1.0,
            "sortino": -1.0,
            "max_drawdown": -10.0,
        }

        losing_report = build_report_html(points, metrics, "2024-01-04")
        self.assertIn("-$100.00", losing_report)
        self.assertNotIn("$-100.00", losing_report)

        points[-1]["equity"] = 1_000.0
        metrics.update(final_equity=1_000.0, total_return=0.0, cagr=0.0, max_drawdown=0.0)
        flat_report = build_report_html(points, metrics, "2024-01-04")
        self.assertIn('id="total-return">0.00%</div>', flat_report)
        self.assertIn('id="summary-net-pnl">$0.00</td>', flat_report)
        self.assertNotIn("+0.00%", flat_report)
        self.assertIn("No trades this period", flat_report)
        self.assertIn("No entry signals passed the out-of-sample filters", flat_report)


if __name__ == "__main__":
    unittest.main()
