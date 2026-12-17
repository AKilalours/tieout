"""Everything the interactive page needs about one run, as plain JSON.

The page never computes a number. It shows what the pipeline produced: each slide number,
its workbook cell and formula, the facts that cell reads, and where each fact came from.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import openpyxl

from tieout.agents import orchestrator
from tieout.app.helpers import evidence
from tieout.cre.checks import MIN_DSCR
from tieout.data.firms import FIRMS
from tieout.deck.fmt import FORMATS
from tieout.underwrite.recalc import recalculated_workbook

PCT = {"cap_rate", "occupancy", "expense_ratio", "debt_yield", "ltv", "rate", "ask_vs_comps"}
MULT = {"dscr", "grm"}
COUNT = {"units", "occupied", "vacant", "amort_years", "units_pf"}
LABEL = {"noi": "Net operating income", "egi": "Effective gross income", "opex": "Operating expenses",
         "cap_rate": "Cap rate", "price_per_unit": "Price per home", "asking_price": "Asking price",
         "grm": "Gross rent multiplier", "dscr": "Debt service coverage", "debt_yield": "Debt yield",
         "occupancy": "Occupancy", "units": "Homes", "vacant": "Vacant homes", "occupied": "Occupied",
         "expense_ratio": "Expense ratio", "in_place_monthly": "In-place rent, monthly",
         "market_monthly": "Market rent, monthly", "annual_debt_service": "Annual debt service",
         "loan": "Loan amount", "gpr": "Gross potential rent", "comps_median_ppu": "Comps median per home",
         "ltv": "Loan to value", "rate": "Interest rate", "ask_vs_comps": "Ask vs comps"}
BORO = {"MN": "Manhattan", "BK": "Brooklyn", "QN": "Queens", "BX": "The Bronx", "SI": "Staten Island"}


def cell_order(ref: str) -> tuple:
    """'Sheet'!B9 before 'Sheet'!B10: sort by sheet, column, then row as a number."""
    sheet, cell = ref.rsplit("!", 1)
    m = re.match(r"([A-Z]+)(\d+)", cell)
    return (sheet, m[1], int(m[2])) if m else (sheet, cell, 0)


def fmt(k: str, v) -> str:
    if v is None:
        return "–"
    return FORMATS["pct" if k in PCT else "mult" if k in MULT else "count" if k in COUNT
                   else "year" if k == "year_built" else "usd"](v)


def build(r: dict, deal_dir: Path, out_dir: Path) -> dict:
    wb_path = out_dir / "underwriting.xlsx"
    wb = openpyxl.load_workbook(wb_path)
    calc = recalculated_workbook(wb_path)
    graph = orchestrator.dependency_graph(wb_path)
    by_cell = {orchestrator.norm_ref(v): k for k, v in r["cells"].items()}

    def cell_view(metric: str) -> dict:
        ref = orchestrator.norm_ref(r["cells"][metric])
        sheet, cell = ref.split("!")
        val = wb[sheet][cell].value
        reads = sorted(graph.get(ref, set()), key=cell_order)

        def value(c: str):
            s, a = c.rsplit("!", 1)
            v = calc[s.strip("'")][a].value
            return f"{v:,.0f}" if isinstance(v, (int, float)) and abs(v) >= 100 else v

        named = [{"cell": c, "metric": by_cell.get(c), "label": LABEL.get(by_cell.get(c, ""), ""),
                  "source": _cell_source(wb, c), "value": value(c)} for c in reads[:60]]
        return {"cell": ref, "formula": val if isinstance(val, str) and val.startswith("=") else None,
                "typed": None if isinstance(val, str) and str(val).startswith("=") else val,
                "reads": named, "more": max(0, len(reads) - 60)}

    facts = {x.key: x for x in r["facts"]}
    numbers = []
    for m in r["manifest"]:
        k = m["metric"]
        entry = {"slide": m["slide"], "where": m["where"], "metric": k, "label": LABEL.get(k, k.replace("_", " ")),
                 "text": m["text"]}
        if m["cell"] == "public_record":
            entry["cell"] = None
            entry["source"] = {"kind": "public_record", "text": "NYC building record (PLUTO)"}
        else:
            entry["cell"] = cell_view(k)
            entry["source"] = _deep_source(k, facts, deal_dir, r["comps"])
        numbers.append(entry)

    impacts = {k: orchestrator.impact(graph, r["cells"], r["manifest"], k)
               for k in ("asking_price", "ltv", "rate") if k in r["cells"]}
    v = r["values"]
    return {
        "deal": {"address": r["prop"]["address"], "borough": r["prop"]["borough"],
                 "units": r["prop"]["units"], "year_built": r["prop"].get("year_built"),
                 "firm": r["run"]["firm"], "firm_name": FIRMS[r["run"]["firm"]]["name"],
                 "borough_name": BORO.get(r["prop"]["borough"], r["prop"]["borough"])},
        "labels": {k: v for k, v in LABEL.items()},
        "headline": {k: fmt(k, v.get(k)) for k in ("asking_price", "noi", "cap_rate", "price_per_unit",
                                                    "occupancy", "dscr")},
        "status": r["review"]["status"],
        "steps": r["run"]["steps"],
        "llm": r["run"]["llm"],
        "numbers": numbers,
        "slides": sorted({n["slide"] for n in numbers}),
        "review": r["review"]["items"],
        "facts_count": len(r["facts"]),
        "cells_count": len(r["cells"]),
        "impacts": {k: {**x, "label": LABEL.get(k, k)} for k, x in impacts.items()},
        "comps": [{"address": c.address, "units": c.units, "ppu": fmt("price_per_unit", c.price_per_unit),
                   "date": c.sale_date, "why": c.why} for c in r["comps"]],
        "emails": [{**{k: e[k] for k in ("buyer", "company", "subject", "body", "status", "by")},
                    "template": e.get("template"), "hold_reason": e.get("hold_reason")}
                   for e in r["emails"]],
        "values": {k: float(x) for k, x in v.items() if isinstance(x, (int, float))},
        "floor": float(MIN_DSCR),
        "docs": _docs(r, deal_dir),
        "narrative": r["run"]["narrative"],
    }


def _docs(r: dict, deal_dir: Path) -> dict:
    """A glimpse of each document as it arrived, for the opening scene."""
    facts = r["facts"]
    units = [x for x in facts if x.key.startswith("unit_") and x.key.endswith("_in_place_rent")][:4]
    rr = units[0].citation if units else None
    ask = next((x for x in facts if x.key == "asking_price"), None)
    layout = r["report"]["rent_roll_method"].split(":")[-1].replace("_", " ")
    return {
        "rent_roll": {"file": rr.file if rr else "", "how": layout,
                      "rows": [f"{x.key[5:-14].upper()}  ${int(x.value):,}" for x in units]},
        "t12": {"file": next((x.citation.file for x in facts if x.key.startswith("t12_")
                              and x.citation.kind != "computed"), ""),
                "months": len(r["report"]["t12_months"])},
        "email": {"quote": ask.citation.quote if ask else ""},
        "facts": len(facts),
    }


def _cell_source(wb, ref: str) -> str:
    sheet, cell = ref.split("!")
    ws = wb[sheet]
    row = ws[cell].row
    label = ws.cell(row, 1).value
    src = ws.cell(row, 3).value if ws.max_column >= 3 else None
    return f"{label}" + (f" · {src}" if src and not str(src).startswith("=") and sheet != "Pro Forma" else "")


METRIC_FACTS = {"noi": ["t12_noi", "t12_egi", "t12_total_opex"], "egi": ["t12_egi"],
                "opex": ["t12_total_opex"], "gpr": ["t12_gross_potential_rent"],
                "asking_price": ["asking_price"], "units": ["unit_count"], "occupied": ["occupied_count"],
                "vacant": ["vacant_count"], "occupancy": ["occupied_count", "unit_count"],
                "in_place_monthly": ["monthly_in_place_total"], "market_monthly": ["monthly_market_total"]}
DERIVED = {"cap_rate": ["noi", "asking_price"], "price_per_unit": ["asking_price", "units"],
           "grm": ["asking_price", "gpr"], "expense_ratio": ["opex", "egi"], "dscr": ["noi", "asking_price"],
           "debt_yield": ["noi", "asking_price"], "annual_debt_service": ["asking_price"],
           "loan": ["asking_price"]}


def _deep_source(metric: str, facts: dict, deal_dir: Path, comps: list | tuple = ()) -> dict:
    """Follow a metric down to the documents: which facts, and where each was read."""
    keys = []
    for m in DERIVED.get(metric, [metric]):
        keys += METRIC_FACTS.get(m, [])
    if metric.startswith("cap_"):
        return {"kind": "assumption", "text": "Underwriting assumption: a cap rate the analyst sets "
                                              "to value the building, not read from a document"}
    if metric.startswith("value_at"):
        keys = METRIC_FACTS["noi"]
    m = re.match(r"comp_(\d+)_", metric)
    if m and int(m[1]) <= len(comps):
        c = comps[int(m[1]) - 1]
        return {"kind": "public_record",
                "text": f"NYC Dept. of Finance rolling sales: {c.address}, {c.neighborhood}, sold "
                        f"{c.sale_date} for ${c.sale_price:,} ({c.units} homes). Picked because: "
                        + ", ".join(c.why)}
    if metric.startswith("comp") or metric == "ask_vs_comps":
        return {"kind": "public_record", "text": "NYC Dept. of Finance rolling sales: the median of "
                + ", ".join(f"{c.address} ({c.sale_date})" for c in comps)}
    rows = []
    for k in dict.fromkeys(keys):
        f = facts.get(k)
        if not f:
            continue
        c = f.citation.model_dump()
        if c["kind"] == "computed":
            for sub in c["inputs"][:60]:
                if sub in facts:
                    rows.append({"fact": sub, "by": facts[sub].extracted_by.split(":")[0],
                                 "where": evidence(deal_dir, facts[sub].citation.model_dump())})
            if len(c["inputs"]) > 60:
                rows.append({"fact": f"+{len(c['inputs']) - 60} more", "by": "", "where": c["formula"]})
        else:
            rows.append({"fact": k, "by": f.extracted_by.split(":")[0], "where": evidence(deal_dir, c)})
    return {"kind": "documents", "rows": rows}


def dump(data: dict) -> str:
    return json.dumps(data, default=str)


TEMPLATE = Path(__file__).parent / "web" / "view.html"


def page(data, view: str = "all", glob: dict | None = None) -> str:
    """The interactive page with run data inlined. view: comma list of scene ids, or all."""
    html = TEMPLATE.read_text()
    safe = lambda x: dump(x).replace("</", "<\\/")  # noqa: E731
    return (html.replace("/*DATA*/null", safe(data)).replace("/*GLOBAL*/null", safe(glob))
            .replace('(/*VIEW*/"all")', json.dumps(view)))


def global_view(deals_dir: Path = Path("data/deals"), out_dir: Path = Path("out")) -> dict:
    """Portfolio-wide proof: every deal's status, each planted error and whether it was caught."""
    from evals.run import CONSEQUENCES, EXPECTED_RULE  # noqa: F401

    res = Path("evals/results")
    evals = json.loads((res / "latest.json").read_text()) if (res / "latest.json").exists() else None
    deals = []
    index = deals_dir / "index.json"
    for d in json.loads(index.read_text()) if index.exists() else []:
        sheet = out_dir / d["deal_id"] / "review_sheet.json"
        if not sheet.exists():
            continue
        rv = json.loads(sheet.read_text())
        rules = {i["rule"] for i in rv["items"]}
        caught = all(EXPECTED_RULE.get(p, p) in rules for p in d["planted_errors"])
        deals.append({"address": d["address"], "layout": d["layout"].replace("_", " "),
                      "status": rv["status"], "planted": d["planted_errors"], "caught": caught})
    if not deals and (res / "deals.json").exists():
        # The hosted app has no out/ folder: use the portfolio the last eval run saved.
        deals = json.loads((res / "deals.json").read_text())
    models = []
    for name, version in (("models_v1", "prompt v1"), ("models", "prompt v2")):
        p = res / f"{name}.json"
        if p.exists():
            for r in json.loads(p.read_text())["rows"]:
                if r.get("first_try_valid") is not None:
                    models.append({"model": r["model_id"], "version": version, "valid": r["first_try_valid"]})
    return {"evals": evals if evals and "deals" in evals else None, "deals": deals,
            "models": models or None}
