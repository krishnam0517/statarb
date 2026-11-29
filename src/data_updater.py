from __future__ import annotations

import os
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import pandas as pd


def _close_prices(
    downloaded: pd.DataFrame,
    tickers: list[str],
) -> pd.DataFrame:
    if downloaded.empty:
        return pd.DataFrame(index=downloaded.index)

    if isinstance(downloaded.columns, pd.MultiIndex):
        field_level = next(
            (
                level
                for level in range(downloaded.columns.nlevels)
                if "Close" in downloaded.columns.get_level_values(level)
            ),
            None,
        )
        field = "Close"
        if field_level is None:
            field_level = next(
                (
                    level
                    for level in range(downloaded.columns.nlevels)
                    if "Adj Close" in downloaded.columns.get_level_values(level)
                ),
                None,
            )
            field = "Adj Close"
        if field_level is None:
            raise ValueError("Downloaded market data has no Close or Adj Close prices.")
        prices = downloaded.xs(field, axis=1, level=field_level)
    elif "Close" in downloaded.columns:
        prices = downloaded["Close"]
    elif "Adj Close" in downloaded.columns:
        prices = downloaded["Adj Close"]
    elif set(map(str, downloaded.columns)).intersection(tickers):
        prices = downloaded
    else:
        raise ValueError("Downloaded market data has no recognizable close-price columns.")

    if isinstance(prices, pd.Series):
        if len(tickers) != 1:
            raise ValueError("Downloaded single-series data cannot be mapped to multiple tickers.")
        prices = prices.to_frame(name=tickers[0])

    if isinstance(prices.columns, pd.MultiIndex):
        ticker_level = next(
            (
                level
                for level in range(prices.columns.nlevels)
                if set(map(str, prices.columns.get_level_values(level))).intersection(tickers)
            ),
            None,
        )
        if ticker_level is None:
            raise ValueError("Downloaded close prices could not be matched to the existing tickers.")
        prices = prices.copy()
        prices.columns = [
            next(
                str(value)
                for value in labels
                if str(value) in tickers
            )
            for labels in prices.columns.to_list()
        ]
    else:
        prices = prices.copy()
        prices.columns = [str(column) for column in prices.columns]

    prices = prices.loc[:, ~pd.Index(prices.columns).duplicated(keep="last")]
    return prices


def _align_index_timezone(
    index: pd.DatetimeIndex,
    timezone: object,
) -> pd.DatetimeIndex:
    if timezone is None:
        if index.tz is not None:
            return index.tz_localize(None)
        return index
    if index.tz is None:
        return index.tz_localize(timezone)
    return index.tz_convert(timezone)


def _save_atomically(prices: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.stem}.",
            suffix=path.suffix,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
        prices.to_parquet(temporary_path)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def update_cleaned_prices(
    parquet_path: str | Path = "data/cleaned_prices.parquet",
    today: date | None = None,
    download_func: Callable[..., pd.DataFrame] | None = None,
) -> int:
    """Append newly available adjusted close prices without rewriting history."""
    path = Path(parquet_path)
    if not path.exists():
        raise FileNotFoundError(f"Cleaned prices not found at '{path}'.")

    original = pd.read_parquet(path)
    if original.empty or original.shape[1] == 0:
        raise ValueError(f"Cleaned prices at '{path}' contain no price history.")
    if not isinstance(original.index, pd.DatetimeIndex):
        original.index = pd.to_datetime(original.index, errors="raise")
    if original.index.hasnans:
        original = original.loc[~original.index.isna()]
    original_index_name = original.index.name
    original = original.sort_index()
    original = original.loc[~original.index.duplicated(keep="last")]
    if original.empty:
        raise ValueError(f"Cleaned prices at '{path}' contain no valid dates.")
    original.index.name = original_index_name

    target_day = today or datetime.today().date()
    today_index = pd.DatetimeIndex([pd.Timestamp(target_day)])
    today_index = _align_index_timezone(today_index, original.index.tz)
    today_timestamp = today_index[0].normalize()
    latest_timestamp = original.index[-1].normalize()
    start_timestamp = latest_timestamp + pd.Timedelta(days=1)

    if start_timestamp > today_timestamp:
        print(
            f"Market data is already current through "
            f"{latest_timestamp.strftime('%Y-%m-%d')}."
        )
        return 0

    if download_func is None:
        try:
            import yfinance as yf
        except ImportError as error:
            raise ImportError(
                "The incremental updater requires yfinance. Install it with "
                "'python -m pip install -r requirements.txt'."
            ) from error
        download_func = yf.download

    tickers = [str(ticker) for ticker in original.columns]
    downloaded = download_func(
        tickers=tickers,
        start=start_timestamp.strftime("%Y-%m-%d"),
        end=(today_timestamp + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
        group_by="ticker",
        auto_adjust=True,
        threads=True,
        progress=False,
    )
    if downloaded.empty:
        print(
            f"No new trading bars were returned for "
            f"{start_timestamp.strftime('%Y-%m-%d')} through "
            f"{today_timestamp.strftime('%Y-%m-%d')}."
        )
        return 0

    new_prices = _close_prices(downloaded, tickers)
    if not isinstance(new_prices.index, pd.DatetimeIndex):
        new_prices.index = pd.to_datetime(new_prices.index, errors="raise")
    new_prices.index = _align_index_timezone(new_prices.index, original.index.tz)
    new_prices.index = new_prices.index.normalize()
    new_prices.index.name = original.index.name
    new_prices = new_prices.reindex(columns=tickers)
    new_prices = new_prices.apply(pd.to_numeric, errors="coerce")
    new_prices = new_prices.where(new_prices > 0)
    new_prices = new_prices.loc[
        (new_prices.index >= start_timestamp)
        & (new_prices.index <= today_timestamp)
    ]
    new_prices = new_prices.dropna(how="all").sort_index()
    new_prices = new_prices.loc[~new_prices.index.duplicated(keep="last")]

    if new_prices.empty:
        print(
            f"No new trading bars were returned for "
            f"{start_timestamp.strftime('%Y-%m-%d')} through "
            f"{today_timestamp.strftime('%Y-%m-%d')}."
        )
        return 0

    updated = pd.concat([original, new_prices], axis=0)
    updated = updated.sort_index()
    updated = updated.loc[~updated.index.duplicated(keep="last")]
    updated = updated.reindex(columns=original.columns)
    updated.index = updated.index.astype(original.index.dtype)
    updated.index.name = original.index.name
    updated.columns = original.columns.copy()

    if not updated.index.is_monotonic_increasing or not updated.index.is_unique:
        raise RuntimeError("Updated market data is not strictly ordered and unique.")
    if updated.index.max() > today_timestamp:
        raise RuntimeError("Updated market data contains a date later than today.")

    _save_atomically(updated, path)
    print(
        f"Appended {len(new_prices)} trading bars; cleaned prices now run through "
        f"{updated.index[-1].strftime('%Y-%m-%d')} ({len(tickers)} tickers)."
    )
    return len(new_prices)


if __name__ == "__main__":
    update_cleaned_prices()
