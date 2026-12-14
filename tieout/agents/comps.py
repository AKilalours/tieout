"""Comps agent: picks recorded sales most like the subject and explains why.

Sales come from data/public/sales.csv (NYC Department of Finance). Every comp keeps its
address and sale date, so a reader can look it up in the city's records.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import median

SALES = Path("data/public/sales.csv")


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
        why = ["same borough", f"{su} homes vs {units}"]
        score = 1 - abs(su - units) / units
        if syb and yb and abs(syb - yb) <= 15:
            why.append("built within 15 years")
            score += 0.3
        if s.get("zip_code") and str(s["zip_code"]).split(".")[0] == str(subject.get("zipcode")):
            why.append("same zip code")
            score += 0.5
        score += max(0, 1 - (as_of - d).days / 400) * 0.2
        out.append(Comp(s["address"].title(), s.get("neighborhood", "").title(), su, price,
                        d.isoformat(), round(price / su), syb, why, round(score, 3)))
    return sorted(out, key=lambda c: -c.score)[:k]


def summary(comps: list[Comp]) -> dict:
    if not comps:
        return {}
    ppu = [c.price_per_unit for c in comps]
    return {"count": len(comps), "median_price_per_unit": int(median(ppu)),
            "low_price_per_unit": min(ppu), "high_price_per_unit": max(ppu)}
