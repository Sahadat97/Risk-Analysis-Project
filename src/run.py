"""One entry point per country:  python -m src.run --country DE

1. Loads and checks every configured dataset. If any check fails, no model runs.
2. Runs the modules that have a block under `modules:` in the country config, in a fixed order.
3. Writes <output_dir>/summary.md with the check status, each module's status and its findings.
"""
from __future__ import annotations

import argparse
import importlib
import sys
import traceback
from datetime import datetime
from pathlib import Path

from src.pipeline.config import ConfigError, CountryConfig, load_config
from src.pipeline.run import run as run_checks

# Order matters: later modules read what earlier ones write.
MODULES = {"residual_value": "Module 1: residual value", "service_risk": "Module 2: service and maintenance",
           "insurance": "Module 3: self-funded insurance", "powertrain": "Module 4: electric versus combustion"}


def findings_of(path: Path) -> str:
    """A module's opening note (what the data is and is not) followed by its '## Findings' section."""
    text = path.read_text(encoding="utf-8")
    start = text.find("## Findings")
    if start < 0:
        return ""
    intro = text[text.index("\n") + 1:start].strip() if text.startswith("# ") else text[:start].strip()
    body = text[text.index("\n", start) + 1:]
    end = body.find("\n## ")
    return "\n\n".join(x for x in (intro, (body if end < 0 else body[:end]).strip()) if x)


def write_summary(cfg: CountryConfig, checks_ok: bool, statuses: dict[str, str]) -> Path:
    lines = [f"# Risk summary: {cfg.country}", "", f"Run: {datetime.now():%Y-%m-%d %H:%M}", "",
             f"Data checks: {'passed' if checks_ok else 'FAILED, so no model was run'} (see `data_checks.md`).", ""]
    if statuses:
        lines += ["| Module | Status |", "| --- | --- |"] + [f"| {MODULES[k]} | {v} |" for k, v in statuses.items()] + [""]
    for name, status in statuses.items():
        results = cfg.output_dir / name / "results.md"
        if status == "done" and results.exists():     # never show results left over from an earlier run
            lines += [f"## {MODULES[name]}", "", findings_of(results), ""]
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.output_dir / "summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run(country: str, root: Path | None = None) -> int:
    cfg = load_config(country, root=root)
    unknown = sorted(set(cfg.modules) - set(MODULES))
    if unknown:
        raise ConfigError(f"{country}.yaml: unknown module(s) {unknown}; known: {list(MODULES)}")
    if run_checks(country, root=root, strict=True) != 0:
        print(f"Data checks failed, no model run. Summary: {write_summary(cfg, False, {})}")
        return 1
    statuses = {}
    for name in MODULES:
        if name not in cfg.modules:
            continue
        print(f"--- {MODULES[name]}")
        try:
            module = importlib.import_module(f"src.modules.{name}.run")
            statuses[name] = "done" if module.run(country, root=root) == 0 else "FAILED"
        except FileNotFoundError as exc:              # an input is missing: say which, keep going
            statuses[name] = f"not run: {exc}"
            print(statuses[name])
        except Exception as exc:                      # one broken module must not hide the others
            traceback.print_exc()
            statuses[name] = f"FAILED: {type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}"
    print(f"Summary: {write_summary(cfg, True, statuses)}")
    return 0 if all(v == "done" for v in statuses.values()) else 3


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check the data, then run every configured module for one country.")
    ap.add_argument("--country", required=True, help="Country code (needs config/<code>.yaml)")
    args = ap.parse_args(argv)
    try:
        return run(args.country.upper())
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
