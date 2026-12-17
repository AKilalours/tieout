"""Run one deal end to end:  python -m tieout.pipeline data/deals/deal_01 out/deal_01

Each step is timed and recorded (which agent, how long, rules or model), which is what the
app animates and what the trace view shows.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import date
from pathlib import Path

from tieout.agents import comps as comps_agent
from tieout.agents import crm, narrative, outreach
from tieout.checker import tieout as chk
from tieout.data import regulation
from tieout.data.firms import FIRMS
from tieout.deck import writer
from tieout.intake.agent import run as intake
from tieout.llm import LLM
from tieout.underwrite.recalc import recalculated_values
from tieout.underwrite.workbook import build as underwrite

BORO = {"MN": "Manhattan", "BK": "Brooklyn", "QN": "Queens", "BX": "The Bronx", "SI": "Staten Island"}


def firm_for(deal_dir: Path) -> str:
    meta = deal_dir / "firm.txt"
    return meta.read_text().strip() if meta.exists() else list(FIRMS)[0]


class Steps:
    def __init__(self):
        self.items: list[dict] = []

    def run(self, agent: str, fn, summary=lambda r: ""):
        t0 = time.time()
        r = fn()
        self.items.append({"agent": agent, "seconds": round(time.time() - t0, 3),
                           "summary": summary(r)})
        return r


def run_deal(deal_dir: Path, out: Path, firm: str | None = None, llm: LLM | None = None,
             overrides: dict | None = None, sales: list[dict] | None = None,
             with_emails: bool = True, narrative_cache: dict | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    llm = llm or LLM(mode="off")
    firm = firm or firm_for(deal_dir)
    steps = Steps()
    prop = json.loads((deal_dir / "property.json").read_text())
    prop["regulation"] = regulation.status(prop.get("bbl"))
    as_of = date(2026, 11, 30)

    facts, report = steps.run("intake", lambda: intake(deal_dir),
                              lambda r: f"{len(r[0])} facts with sources")
    (out / "ledger.json").write_text(json.dumps([x.model_dump(mode="json") for x in facts], indent=2))
    f = {x.key: x.value for x in facts}

    sales = comps_agent.load_sales() if sales is None else sales
    comps = steps.run("comps", lambda: comps_agent.pick(prop, sales, as_of),
                      lambda r: f"{len(r)} recorded sales picked" if r else "no sales data loaded")

    wb = out / "underwriting.xlsx"
    cells = steps.run("underwriter", lambda: underwrite(facts, firm, prop["address"], wb, comps, overrides),
                      lambda r: f"{len(r)} cells, all live formulas")
    values = steps.run("recalculate", lambda: recalculated_values(wb, cells),
                       lambda r: "spreadsheet engine recalculated the workbook")
    values.update({k: prop[k] for k in ("year_built", "res_area_sqft", "floors")})

    ctx = {"address": prop["address"], "borough": BORO.get(prop["borough"], prop["borough"])}
    narr = dict(narrative_cache or {})
    if llm.enabled and not narr:
        for slide in ("highlights", "comps") if comps else ("highlights",):
            res = steps.run(f"narrative:{slide}", lambda s=slide: narrative.write(s, values, ctx, llm),
                            lambda r: f"written by {r['by']}"
                            + ("" if r["by"] == "model" else " (no model answer)"))
            narr[slide] = res["lines"]
    deck = out / "offering_memo.pptx"
    manifest = steps.run("deck", lambda: writer.write(values, cells, prop, firm, deck, comps=comps,
                                                      narrative=narr),
                         lambda r: f"{len(r)} numbers placed, each from a cell")

    emails = []
    if with_emails:
        deal = {"borough": prop["borough"], "borough_name": ctx["borough"], "units": f["unit_count"],
                "asking_price": values["asking_price"], "address": prop["address"]}
        people = crm.match(deal, crm.buyers(firm))[:8]
        emails = steps.run("outreach", lambda: [outreach.draft(b, deal, values, FIRMS[firm]["name"], llm)
                                                for b in people],
                           lambda r: f"{len(r)} drafts awaiting approval")
        (out / "emails.json").write_text(json.dumps(emails, indent=2))

    exclude = ([prop["address"]] + [c.address for c in comps]
               + [f"sold {comps_agent.sold_label(c.sale_date)}" for c in comps])
    items = steps.run("checker", lambda: chk.check_deck(deck, values, manifest, exclude=exclude)
                      + chk.check_typed(wb, cells, manifest, facts)
                      + chk.check_documents(facts, prop, report) + chk.check_market(values),
                      lambda r: f"{len(r)} findings")
    sheet = chk.review_sheet(items)
    chk.save(sheet, out / "review_sheet.json")
    if sheet["status"] == "blocked":
        writer.stamp_blocked(deck)
    if sheet["status"] == "blocked" and emails:
        # A blocked deal must not reach a buyer: drafts are held until the checker passes.
        emails = [outreach.hold(e, "deal is blocked by the checker") for e in emails]
        (out / "emails.json").write_text(json.dumps(emails, indent=2))
    run = {"deal": deal_dir.name, "firm": firm, "steps": steps.items, "llm": llm.usage(),
           "status": sheet["status"], "narrative": narr}
    (out / "run.json").write_text(json.dumps(run, indent=2, default=str))
    (out / "values.json").write_text(json.dumps(values, indent=2, default=str))
    return {"facts": facts, "report": report, "cells": cells, "values": values, "comps": comps,
            "manifest": manifest, "review": sheet, "emails": emails, "run": run, "prop": prop}


if __name__ == "__main__":
    r = run_deal(Path(sys.argv[1]), Path(sys.argv[2]), llm=LLM())
    print(r["review"]["status"], len(r["review"]["items"]), "items")
