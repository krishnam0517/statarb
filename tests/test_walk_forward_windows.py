import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.walk_forward import WalkForwardOptimizer


class WalkForwardWindowTests(unittest.TestCase):
    def test_windows_include_the_latest_partial_test_period(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "prices.parquet"
            index = pd.date_range("2024-01-01", periods=11, freq="D")
            pd.DataFrame(
                {"AAA": range(1, 12), "BBB": range(2, 13)},
                index=index,
            ).to_parquet(path)
            optimizer = WalkForwardOptimizer(
                parquet_path=str(path),
                train_window_days=4,
                test_window_days=3,
            )

            windows = optimizer._walk_forward_windows()

            self.assertEqual([len(test) for _, test in windows], [3, 3, 1])
            self.assertEqual(windows[-1][1].index[-1], index[-1])
            self.assertEqual(windows[-1][0].index[-1], index[-2])


if __name__ == "__main__":
    unittest.main()
