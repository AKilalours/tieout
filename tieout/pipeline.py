"""Run one deal end to end:  python -m tieout.pipeline data/deals/deal_01 out/deal_01"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from tieout.checker import tieout as chk
from tieout.data.firms import FIRMS
from tieout.deck import writer
from tieout.intake.agent import run as intake
from tieout.underwrite.recalc import recalculated_values
from tieout.underwrite.workbook import build as underwrite


def firm_for(deal_dir: Path) -> str:
    meta = deal_dir / "firm.txt"
    return meta.read_text().strip() if meta.exists() else list(FIRMS)[0]


def run_deal(deal_dir: Path, out: Path, firm: str | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    firm = firm or firm_for(deal_dir)
    prop = json.loads((deal_dir / "property.json").read_text())
    facts, report = intake(deal_dir)
    (out / "ledger.json").write_text(json.dumps([x.model_dump(mode="json") for x in facts], indent=2))
    wb = out / "underwriting.xlsx"
    cells = underwrite(facts, firm, prop["address"], wb)
    values = recalculated_values(wb, cells)
    values.update({k: prop[k] for k in ("year_built", "res_area_sqft", "floors")})
    deck = out / "offering_memo.pptx"
    manifest = writer.write(values, cells, prop, firm, deck)
    items = (chk.check_deck(deck, values, manifest, exclude=[prop["address"]])
             + chk.check_documents(facts, prop, report) + chk.check_market(values))
    sheet = chk.review_sheet(items)
    chk.save(sheet, out / "review_sheet.json")
    return {"facts": facts, "report": report, "cells": cells, "values": values,
            "manifest": manifest, "review": sheet}


if __name__ == "__main__":
    r = run_deal(Path(sys.argv[1]), Path(sys.argv[2]))
    print(r["review"]["status"], len(r["review"]["items"]), "items")
