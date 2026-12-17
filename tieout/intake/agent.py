"""Intake agent: deal folder in, cited facts in the Deal Ledger out.

Rules handle every layout we have seen. A model is consulted only for what the rules
could not place (unknown column names, unmapped statement lines); every fact records
which of the two decided it, so the eval can report the split honestly.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from tieout.intake import email_read, rent_roll, t12
from tieout.intake.vocab import INCOME_LINES
from tieout.ledger import Citation, Fact


def _cite(where: dict) -> Citation:
    if where["kind"] == "xlsx":
        cell = where.get("cell") or f"A{where['row']}"
        return Citation(kind="xlsx", file=where["file"], sheet=where["sheet"], cell=cell)
    return Citation(kind="pdf", file=where["file"], page=where["page"],
                    quote=where.get("ocr_line") or where.get("row_label"))


def run(deal_dir: Path) -> tuple[list[Fact], dict]:
    facts: list[Fact] = []
    rr_path = next(p for p in deal_dir.iterdir() if p.stem == "rent_roll")
    t12_path = next(p for p in deal_dir.iterdir() if p.stem == "t12")
    rr = rent_roll.read(rr_path)
    st = t12.read(t12_path)
    _, mail = email_read.read(deal_dir / "thread.eml")

    def add(key, value, unit, cite, by, conf=1.0):
        facts.append(Fact(key=key, value=value, unit=unit, citation=cite, extracted_by=by,
                          confidence=conf))

    def computed(formula, inputs):
        return Citation(kind="computed", file="ledger", formula=formula, inputs=inputs)

    # Unit rows: one fact per unit keeps a citation to the exact row.
    for u in rr.units:
        conf = 0.8 if u.where.get("repaired") else 1.0
        add(f"unit_{u.unit.lower()}_in_place_rent", u.in_place_rent, "usd", _cite(u.where),
            rr.method, conf)
        if u.market_rent is not None:
            add(f"unit_{u.unit.lower()}_market_rent", u.market_rent, "usd", _cite(u.where),
                rr.method, conf)
    occupied = [u for u in rr.units if u.occupied]
    ids = [f"unit_{u.unit.lower()}_in_place_rent" for u in rr.units]
    add("unit_count", len(rr.units), "count", computed("count(rent roll rows)", ids), rr.method)
    add("occupied_count", len(occupied), "count", computed("count(status = occupied)", ids), rr.method)
    add("vacant_count", len(rr.units) - len(occupied), "count",
        computed("unit_count - occupied_count", ["unit_count", "occupied_count"]), rr.method)
    add("monthly_in_place_total", sum((u.in_place_rent for u in rr.units), Decimal(0)), "usd",
        computed("sum(in-place rent)", ids), rr.method)
    known = [u.market_rent for u in rr.units if u.market_rent is not None]
    add("monthly_market_total", sum(known, Decimal(0)), "usd", computed("sum(market rent)", ids),
        rr.method, 1.0 if len(known) == len(rr.units) else 0.5)

    keys = {}
    for name, total in st.lines.items():
        k = "t12_" + name.lower().replace(" and ", "_").replace(" ", "_")
        keys[name] = k
        add(k, total, "usd_per_year", _cite(st.where[name]), st.method)
    inc = [keys[n] for n in INCOME_LINES if n in keys]
    exp = [keys[n] for n in st.lines if n not in INCOME_LINES]
    egi = sum((st.lines[n] for n in INCOME_LINES if n in st.lines), Decimal(0))
    opex = sum((st.lines[n] for n in st.lines if n not in INCOME_LINES), Decimal(0))
    add("t12_egi", egi, "usd_per_year", computed("sum(income lines)", inc), st.method)
    add("t12_total_opex", opex, "usd_per_year", computed("sum(expense lines)", exp), st.method)
    add("t12_noi", egi - opex, "usd_per_year",
        computed("t12_egi - t12_total_opex", ["t12_egi", "t12_total_opex"]), st.method)

    for ef in mail:
        unit = {"asking_price": "usd", "closing_days": "count", "stated_avg_rent": "usd",
                "stated_occupancy": "ratio"}[ef.key]
        add(ef.key, ef.value, unit,
            Citation(kind="email", file="thread.eml", quote=ef.quote), "rules:email_pattern")

    report = {"rent_roll_method": rr.method, "rent_roll_notes": rr.notes, "t12_method": st.method,
              "t12_months": [m.isoformat() for m in st.months], "t12_unmapped": st.unmapped,
              "t12_reported_totals": {k: str(v) for k, v in st.reported.items()}}
    return facts, report
