"""Load a configured dataset and rename its columns to standard names."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .config import DatasetConfig


class DatasetMissing(FileNotFoundError):
    pass


class ColumnsMissing(KeyError):
    pass


def read_table(path: Path) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise DatasetMissing(f"File not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(path, low_memory=False)
        return df.loc[:, ~df.columns.astype(str).str.startswith("Unnamed:")]  # unnamed index column
    if suffix in (".parquet", ".pq"):
        return pd.read_parquet(path)
    raise ValueError(f"Unsupported file type: {suffix} ({path.name})")


def load_dataset(ds: DatasetConfig) -> pd.DataFrame:
    """Read the file and return a frame with standard column names (unmapped raw columns are kept)."""
    df = read_table(ds.path)
    missing = {std: raw for std, raw in ds.columns.items() if raw not in df.columns}
    if missing:
        raise ColumnsMissing(
            f"{ds.name}: columns not found in {ds.path.name}: {missing}. "
            f"Columns in file: {list(df.columns)}. Fix the mapping in the country config."
        )
    return df.rename(columns={raw: std for std, raw in ds.columns.items()})
