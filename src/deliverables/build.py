"""python -m src.deliverables.build --country DE   (after python -m src.run --country DE)"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.pipeline.config import ConfigError

from . import deck, powerbi, report, workbook
from .data import load


def run(country: str, root: Path | None = None) -> int:
    outputs = load(country, root=root)
    for name, module in (("Workbook", workbook), ("Report", report), ("Slides", deck), ("Power BI pack", powerbi)):
        print(f"{name}: {module.build(outputs)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the report, workbook, slides and Power BI tables.")
    ap.add_argument("--country", required=True)
    args = ap.parse_args(argv)
    try:
        return run(args.country.upper())
    except (ConfigError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
