"""Comps agent: picks recorded sales most like the subject and explains why.

Sales come from data/public/sales.csv (NYC Department of Finance). Every comp keeps its
address and sale date, so a reader can look it up in the city's records.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import median

SALES = Path("data/public/sales.csv")
# A sale far below what buildings in the borough trade for is usually not a market sale
# (family transfer, partial interest, portfolio allocation). Testers saw such prices drag the
# comps median down to a level no broker would quote, so these are left out.
MIN_SHARE_OF_BOROUGH_MEDIAN = 0.4
# Far above, likewise: usually a sale recorded against one lot that covered several.
MAX_MULTIPLE_OF_BOROUGH_MEDIAN = 3.0


def clean_address(raw: str) -> str:
    """'1201 OCEAN PARKWAY, 56' -> '1201 Ocean Parkway'; '529 EAST 22ND STREET' -> '...22nd...'."""
    a = raw.split(",")[0].strip().title()
    return re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m[1] + m[2].lower(), a)


def sold_label(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%b %Y")


@dataclass
class Comp:
    address: str
    neighborhood: str
    units: int
    sale_price: int
    sale_date: str
    price_per_unit: int
    year_built: int | None
    why: list[str]
    score: float


def load_sales(path: Path = SALES) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as f:
        return list(csv.DictReader(f))


def pick(subject: dict, sales: list[dict], as_of: date, k: int = 6) -> list[Comp]:
    units, boro = int(subject["units"]), subject["borough"]
    yb = int(subject.get("year_built") or 0)
    hood = (subject.get("neighborhood") or "").upper()
    if not hood:  # the city's sales name the neighborhood; borrow it from sales in the same zip
        zips = [s.get("neighborhood", "").upper() for s in sales
                if str(s.get("zip_code", "")).split(".")[0] == str(subject.get("zipcode"))]
        hood = max(set(zips), key=zips.count) if zips else ""
    ppus = [float(s["price_per_unit"]) for s in sales
            if s["borough"] == boro and s.get("price_per_unit") not in (None, "")]
    floor = median(ppus) * MIN_SHARE_OF_BOROUGH_MEDIAN if ppus else 0
    ceiling = median(ppus) * MAX_MULTIPLE_OF_BOROUGH_MEDIAN if ppus else float("inf")
    # The same price on the same day on more than one lot is a portfolio sale: no single
    # building's price can be read from it.
    seen: dict[tuple, int] = {}
    for s in sales:
        key = (s["sale_price"], str(s["sale_date"])[:10])
        seen[key] = seen.get(key, 0) + 1
    out = []
    for s in sales:
        if s["borough"] != boro:
            continue
        try:
            su = int(float(s["residential_units"]))
            price = int(float(s["sale_price"]))
            d = date.fromisoformat(str(s["sale_date"])[:10])
            syb = int(float(s["year_built"])) if s.get("year_built") not in (None, "", "0") else None
        except (ValueError, TypeError):
            continue
        if not (units * 0.5 <= su <= units * 1.5) or (as_of - d).days > 400 or d > as_of:
            continue
        if su and not (floor <= price / su <= ceiling):
            continue
        if seen[(s["sale_price"], str(s["sale_date"])[:10])] > 1:
            continue
        why = ["same borough", f"{su} homes vs {units}"]
        score = 1 - abs(su - units) / units
        if syb and yb and abs(syb - yb) <= 15:
            why.append("built within 15 years")
            score += 0.3
        if hood and s.get("neighborhood", "").upper() == hood:
            why.append("same neighborhood")
            score += 0.6
        if s.get("zip_code") and str(s["zip_code"]).split(".")[0] == str(subject.get("zipcode")):
            why.append("same zip code")
            score += 0.5
        score += max(0, 1 - (as_of - d).days / 400) * 0.2
        out.append(Comp(clean_address(s["address"]), s.get("neighborhood", "").title(), su, price,
                        d.isoformat(), round(price / su), syb, why, round(score, 3)))
    return sorted(out, key=lambda c: -c.score)[:k]


def summary(comps: list[Comp]) -> dict:
    if not comps:
        return {}
    ppu = [c.price_per_unit for c in comps]
    return {"count": len(comps), "median_price_per_unit": int(median(ppu)),
            "low_price_per_unit": min(ppu), "high_price_per_unit": max(ppu)}
