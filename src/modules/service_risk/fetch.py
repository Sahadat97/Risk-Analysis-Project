"""Download NHTSA's bulk complaint and recall files (public, no key). Files are kept unchanged and never edited.

    python -m src.modules.service_risk.fetch

The bulk files hold every record. The per-vehicle API was not used because NHTSA files one car under different model
names in different years (328I and 3 SERIES, C300 and C-CLASS), so calls by name silently miss records.
About 400 MB in total; an existing file is not downloaded again (delete it to refresh).
"""
from __future__ import annotations

import shutil
import sys
import urllib.request
from pathlib import Path

from src.pipeline.config import PROJECT_ROOT

CMPL_ZIP, RCL_ZIP = "FLAT_CMPL.zip", "FLAT_RCL_POST_2010.zip"
URLS = {CMPL_ZIP: f"https://static.nhtsa.gov/odi/ffdd/cmpl/{CMPL_ZIP}", RCL_ZIP: f"https://static.nhtsa.gov/odi/ffdd/rcl/{RCL_ZIP}"}


def bulk_dir(root: Path) -> Path:
    return root / "data" / "raw" / "nhtsa" / "bulk"


def download(out: Path, opener=urllib.request.urlopen) -> list[str]:
    """Download missing files. A partial download is never left under the final name. Returns the names downloaded."""
    out.mkdir(parents=True, exist_ok=True)
    done = []
    for name, url in URLS.items():
        target = out / name
        if target.exists():
            continue
        part = out / (name + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "fleetrisk-lab-portfolio-project"})
        with opener(req, timeout=60) as resp, open(part, "wb") as fh:
            shutil.copyfileobj(resp, fh, 1 << 20)
        part.rename(target)
        done.append(name)
    return done


def main() -> int:
    out = bulk_dir(PROJECT_ROOT)
    done = download(out)
    print(f"Downloaded {done or 'nothing (files already present)'} in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
