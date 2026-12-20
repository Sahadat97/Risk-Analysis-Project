"""Data quality log: every cleaning rule, with the number of rows it removed."""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

import pandas as pd


@dataclass
class LogEntry:
    dataset: str
    rule: str
    rows_before: int
    rows_removed: int
    note: str = ""


class DataQualityLog:
    def __init__(self) -> None:
        self.entries: list[LogEntry] = []

    def record(self, dataset: str, rule: str, rows_before: int, rows_removed: int, note: str = "") -> None:
        """Log a rule that did not change the frame (for example a flag or a count)."""
        self.entries.append(LogEntry(dataset, rule, int(rows_before), int(rows_removed), note))

    def filter(self, df: pd.DataFrame, keep: pd.Series, dataset: str, rule: str, note: str = "") -> pd.DataFrame:
        """Keep rows where `keep` is True, log how many were removed, return the filtered frame."""
        keep = keep.fillna(False).astype(bool)
        removed = int((~keep).sum())
        self.record(dataset, rule, len(df), removed, note)
        return df.loc[keep].copy()

    def to_frame(self) -> pd.DataFrame:
        cols = ["dataset", "rule", "rows_before", "rows_removed", "note"]
        if not self.entries:
            return pd.DataFrame(columns=cols)
        return pd.DataFrame([asdict(e) for e in self.entries])[cols]

    def save(self, directory: Path) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.to_frame().to_csv(directory / "dq_log.csv", index=False)
        with open(directory / "dq_log.json", "w", encoding="utf-8") as fh:
            json.dump([asdict(e) for e in self.entries], fh, indent=2)
