"""Build every deal pack:  python -m tieout.data.build

Reads data/public/buildings.csv (real buildings), writes data/deals/<deal_id>/ with the
documents and an answer_key.json. Deterministic: same inputs, same files.
"""

from __future__ import annotations

import csv
import json
import random
from decimal import Decimal
from pathlib import Path

from tieout.data.deal import Building, Deal, build_deal
from tieout.data.errors import ERROR_TYPES, Rendering, plant
from tieout.data.firms import FIRMS
from tieout.data.render import email, rent_roll, t12

LAYOUTS = {1: "clean", 2: "renamed_columns", 3: "merged_headers_subtotals",
           4: "extra_tabs_offset", 5: "text_pdf", 6: "scanned_pdf"}
SEED = 20261214


def load_buildings(path: Path) -> list[Building]:
    with path.open() as f:
        return [Building(bbl=r["bbl"], borough=r["borough"], address=r["address"].title(),
                         zipcode=r["zipcode"], bldgclass=r["bldgclass"], units=int(r["unitsres"]),
                         res_area_sqft=int(r["resarea"]), year_built=int(r["yearbuilt"]),
                         floors=int(r["numfloors"])) for r in csv.DictReader(f)]


def documented_facts(deal: Deal, r: Rendering) -> dict:
    occ = [u for u in r.units if u.occupied]
    t = r.t12
    line = {k: int(sum(v)) for k, v in {**t.income, **t.expenses}.items()}
    egi = sum(int(sum(v)) for v in t.income.values())
    opex = sum(int(sum(v)) for v in t.expenses.values())
    return {
        "unit_count": len(r.units),
        "occupied_count": len(occ),
        "vacant_count": len(r.units) - len(occ),
        "monthly_in_place_total": int(sum(u.in_place_rent for u in r.units)),
        "monthly_market_total": int(sum(u.market_rent for u in r.units)),
        "t12_lines": line,
        "t12_months": [m.isoformat() for m in t.months],
        "t12_egi": egi,
        "t12_total_opex": opex,
        "t12_noi": egi - opex,
        "asking_price": int(deal.asking_price),
        "closing_days": deal.closing_days,
        # What the email says, rounded to a whole percent exactly as written.
        "stated_occupancy": str((r.email_occupancy * 100).quantize(Decimal("1")) / 100),
        "stated_avg_rent": int(r.email_avg_rent),
    }


def build_all(buildings: list[Building], out_root: Path, n_errors: int | None = None) -> list[dict]:
    rng = random.Random(SEED)
    n = len(buildings)
    n_errors = round(n * 0.2) if n_errors is None else n_errors
    error_slots = dict(zip(rng.sample(range(n), n_errors),
                           (ERROR_TYPES * n)[:n_errors], strict=True))
    index = []
    for i, b in enumerate(buildings):
        deal_id = f"deal_{i + 1:02d}"
        firm = list(FIRMS)[i % len(FIRMS)]
        layout = i % 6 + 1
        deal = build_deal(b, deal_id, firm, seed=SEED + i)
        kind = error_slots.get(i)
        if kind == "email_occupancy_mismatch" and all(u.occupied for u in deal.units):
            kind = "email_rent_mismatch"
        r = plant(deal, kind, random.Random(SEED * 3 + i)) if kind else Rendering(deal)
        out = out_root / deal_id
        out.mkdir(parents=True, exist_ok=True)
        where = {"rent_roll": rent_roll(deal, r, layout, out), "t12": t12(deal, r, layout, out),
                 "email": email(deal, r, out, FIRMS[firm]["name"])}
        key = {
            "deal_id": deal_id, "firm": firm, "layout": LAYOUTS[layout],
            "as_of": deal.as_of.isoformat(),
            "building_record": {"source": "NYC PLUTO", "bbl": b.bbl, "address": b.address,
                                "borough": b.borough, "units": b.units, "year_built": b.year_built,
                                "res_area_sqft": b.res_area_sqft, "floors": b.floors},
            "documented": documented_facts(deal, r),
            "where": where,
            "planted_errors": r.errors,
        }
        (out / "answer_key.json").write_text(json.dumps(key, indent=2))
        (out / "firm.txt").write_text(firm)
        # What a broker would pull from city records. Public data, not part of the answer key.
        (out / "property.json").write_text(json.dumps(key["building_record"], indent=2))
        index.append({"deal_id": deal_id, "address": b.address, "borough": b.borough,
                      "units": b.units, "layout": LAYOUTS[layout], "firm": firm,
                      "planted_errors": [e["type"] for e in r.errors]})
    (out_root / "index.json").write_text(json.dumps(index, indent=2))
    return index


def main() -> None:
    idx = build_all(load_buildings(Path("data/public/buildings.csv")), Path("data/deals"))
    print(f"built {len(idx)} deals, {sum(bool(d['planted_errors']) for d in idx)} with planted errors")


if __name__ == "__main__":
    main()
