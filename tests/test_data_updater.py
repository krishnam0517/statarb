import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from src.data_updater import update_cleaned_prices


class DataUpdaterTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary_directory.name) / "cleaned_prices.parquet"
        index = pd.date_range("2024-01-01", periods=2, freq="D").as_unit("ms")
        index.name = "Date"
        pd.DataFrame(
            {"AAA": [10.0, 11.0], "BBB": [20.0, 21.0]},
            index=index,
        ).to_parquet(self.path)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_appends_only_new_dates_and_preserves_existing_schema(self):
        index = pd.to_datetime(
            ["2024-01-04", "2024-01-03", "2024-01-04"]
        ).as_unit("ms")
        columns = pd.MultiIndex.from_tuples(
            [("BBB", "Close"), ("AAA", "Close")]
        )
        downloaded = pd.DataFrame(
            [[23.0, 13.0], [22.0, 12.0], [24.0, 14.0]],
            index=index,
            columns=columns,
        )
        calls = []

        def fake_download(**kwargs):
            calls.append(kwargs)
            return downloaded

        added = update_cleaned_prices(
            self.path,
            today=date(2024, 1, 5),
            download_func=fake_download,
        )

        result = pd.read_parquet(self.path)
        self.assertEqual(added, 2)
        self.assertEqual(calls[0]["tickers"], ["AAA", "BBB"])
        self.assertEqual(calls[0]["start"], "2024-01-03")
        self.assertEqual(calls[0]["end"], "2024-01-06")
        self.assertEqual(list(result.columns), ["AAA", "BBB"])
        self.assertEqual(result.index.name, "Date")
        self.assertEqual(result.index.dtype, pd.DatetimeIndex(
            pd.date_range("2024-01-01", periods=1, freq="D").as_unit("ms")
        ).dtype)
        self.assertTrue(result.index.is_monotonic_increasing)
        self.assertTrue(result.index.is_unique)
        self.assertEqual(
            result.loc[pd.Timestamp("2024-01-04")].to_dict(),
            {"AAA": 14.0, "BBB": 24.0},
        )
        self.assertEqual(
            result.loc[pd.Timestamp("2024-01-02")].to_dict(),
            {"AAA": 11.0, "BBB": 21.0},
        )

    def test_does_not_fetch_when_dataset_is_current(self):
        calls = []

        def unexpected_download(**kwargs):
            calls.append(kwargs)
            raise AssertionError("current data must not trigger a download")

        self.assertEqual(
            update_cleaned_prices(
                self.path,
                today=date(2024, 1, 2),
                download_func=unexpected_download,
            ),
            0,
        )
        self.assertEqual(calls, [])

    def test_empty_download_leaves_dataset_unchanged(self):
        before = pd.read_parquet(self.path)
        self.assertEqual(
            update_cleaned_prices(
                self.path,
                today=date(2024, 1, 5),
                download_func=lambda **kwargs: pd.DataFrame(),
            ),
            0,
        )
        pd.testing.assert_frame_equal(pd.read_parquet(self.path), before)


if __name__ == "__main__":
    unittest.main()
