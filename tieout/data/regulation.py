"""Is a building on the state's list of buildings with rent-stabilized units?

Source: NYS Homes and Community Renewal building registration file, published per borough by
the NYC Rent Guidelines Board (rentguidelinesboard.cityofnewyork.us/resources/rent-stabilized-
building-lists). The list names buildings with at least one stabilized unit; it does not say
which units. A building missing from it may still have regulated tenants, so the answer is one
of: "stabilized", "not on the list", or "unknown" when the list has not been downloaded.

    ./scripts/fetch_rent_stabilized.sh      # downloads the PDFs, then runs this module
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

LIST = Path("data/public/rent_stabilized.csv")
RAW = Path("data/public/raw")
BORO_CODE = {"Manhattan": "1", "Bronx": "2", "Brooklyn": "3", "Queens": "4", "Staten-Island": "5"}
# "10451 342 E 146TH ST    BRONX 60 MULTIPLE DWELLING A   2326 26": zip first, block and lot last.
ROW = re.compile(r"^(\d{5})\s+(.+?)\s+(\d{1,5})\s+(\d{1,4})\s*$")


def parse_lines(text: str, boro_code: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = ROW.match(line.strip())
        if m:
            out.append({"bbl": f"{boro_code}{int(m[3]):05d}{int(m[4]):04d}", "zip": m[1],
                        "line": re.sub(r"\s+", " ", m[2])[:80]})
    return out


def build(raw: Path = RAW, out: Path = LIST) -> int:
    import pdfplumber
    rows = []
    for name, code in BORO_CODE.items():
        for pdf in sorted(raw.glob(f"*DHCR*{name}*.pdf")):
            with pdfplumber.open(pdf) as doc:
                for page in doc.pages:
                    rows += parse_lines(page.extract_text() or "", code)
    seen, keep = set(), []
    for r in rows:
        if r["bbl"] not in seen:
            seen.add(r["bbl"])
            keep.append(r)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, ["bbl", "zip", "line"])
        w.writeheader()
        w.writerows(keep)
    return len(keep)


_cache: dict[str, set] = {}


def status(bbl: str | None, path: Path = LIST) -> str:
    if not bbl or not path.exists():
        return "unknown"
    key = str(path)
    if key not in _cache:
        with path.open() as f:
            _cache[key] = {r["bbl"] for r in csv.DictReader(f)}
    return "stabilized" if str(bbl) in _cache[key] else "not on the list"


if __name__ == "__main__":
    n = build()
    print(f"{n} buildings with stabilized units written to {LIST}")
    sys.exit(0 if n else 1)
