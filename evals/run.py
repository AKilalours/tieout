"""Score the pipeline on every deal pack:  python -m evals.run [deals_dir]

Writes evals/results/latest.json and latest.md. README numbers must match latest.json
(see evals/claims.py), so nothing is quoted that was not measured.
"""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from tieout.cre import rules as R
from tieout.pipeline import run_deal
from tieout.underwrite.workbook import ASSUMPTIONS

FIELDS = ["unit_count", "occupied_count", "vacant_count", "monthly_in_place_total",
          "monthly_market_total", "t12_egi", "t12_total_opex", "t12_noi", "asking_price",
          "closing_days", "stated_occupancy", "stated_avg_rent"]
EXPECTED_RULE = {"stale_month": "t12_not_consecutive", "missing_units": "unit_count_mismatch"}
# A planted error may also trip a second rule that follows from it. Those are not false alarms.
CONSEQUENCES = {"duplicate_unit": {"unit_count_mismatch"},
                "missing_units": {"email_occupancy_mismatch", "email_rent_mismatch"}}
OUT = Path("evals/results")


def _eq(got, want) -> bool:
    try:
        return Decimal(str(got)) == Decimal(str(want))
    except Exception:
        return str(got) == str(want)


def main(deals_dir: Path = Path("data/deals"), out_dir: Path = Path("out")) -> dict:
    index = json.loads((deals_dir / "index.json").read_text())
    per_layout = defaultdict(lambda: {"fields": 0, "correct": 0, "deals": 0})
    math_checks = math_ok = 0
    tie_out_clean = 0
    tp = fn = fa = follow_on = 0
    misses, alarms, timings = [], [], []
    deals_unreadable = 0
    silent = []
    for d in index:
        key = json.loads((deals_dir / d["deal_id"] / "answer_key.json").read_text())
        t0 = time.time()
        r = run_deal(deals_dir / d["deal_id"], out_dir / d["deal_id"])
        timings.append(time.time() - t0)
        f = {x.key: x.value for x in r["facts"]}
        lay = per_layout[d["layout"]]
        lay["deals"] += 1
        wrong_here = False
        for k in FIELDS:
            lay["fields"] += 1
            if _eq(f.get(k), key["documented"][k]):
                lay["correct"] += 1
            else:
                wrong_here = True
                misses.append({"deal": d["deal_id"], "layout": d["layout"], "field": k,
                               "got": str(f.get(k)), "want": key["documented"][k]})
        # Math: the spreadsheet engine's answers against the tested Python formulas.
        v = r["values"]
        noi, price, units = Decimal(str(f["t12_noi"])), Decimal(str(f["asking_price"])), f["unit_count"]
        loan = price * ASSUMPTIONS["ltv"]
        ads = R.annual_debt_service(loan, ASSUMPTIONS["rate"], ASSUMPTIONS["amort_years"])
        expect = {"noi": noi, "cap_rate": R.cap_rate(noi, price),
                  "price_per_unit": R.price_per_unit(price, units), "annual_debt_service": ads,
                  "dscr": R.dscr(noi, ads), "debt_yield": R.debt_yield(noi, loan)}
        for k, want in expect.items():
            math_checks += 1
            math_ok += abs(Decimal(str(v[k])) - want) <= max(Decimal("0.005"), abs(want) * Decimal("1e-9"))
        items = r["review"]["items"]
        # The number that matters most: a value read wrong with nothing on the review sheet.
        if wrong_here and not any(i["severity"] in ("warn", "block") for i in items):
            silent.append(d["deal_id"])
        tie_out_clean += not any(i["category"] == "tie_out" for i in items)
        found = {i["rule"] for i in items if i["category"] == "consistency"}
        planted = [e["type"] for e in key["planted_errors"]]
        allowed = set()
        for p in planted:
            rule = EXPECTED_RULE.get(p, p)
            allowed |= {rule} | CONSEQUENCES.get(p, set())
            if rule in found:
                tp += 1
            else:
                fn += 1
                misses.append({"deal": d["deal_id"], "planted": p, "not_found": rule})
        # A disagreement on a deal where intake already reported an unreadable line is the
        # correct consequence of that line, and the review sheet says so. Counted apart.
        unreadable = any(i["rule"] == "intake_unreadable" for i in items)
        deals_unreadable += unreadable
        for extra in found - allowed:
            if unreadable and extra in ("unit_count_mismatch", "email_occupancy_mismatch",
                                        "email_rent_mismatch"):
                follow_on += 1
                continue
            fa += 1
            alarms.append({"deal": d["deal_id"], "rule": extra})
    n = len(index)
    res = {
        "deals": n,
        "extraction_accuracy": {k: round(x["correct"] / x["fields"], 4) for k, x in per_layout.items()},
        "extraction_accuracy_all": round(sum(x["correct"] for x in per_layout.values())
                                         / sum(x["fields"] for x in per_layout.values()), 4),
        "math_checks": math_checks, "math_correct": math_ok,
        "decks_tie_out_clean": tie_out_clean,
        "planted_errors": tp + fn, "planted_caught": tp, "false_alarms": fa,
        "deals_flagged_unreadable": deals_unreadable, "follow_on_flags": follow_on,
        "silent_wrong_numbers": len(silent), "silent_detail": silent,
        "seconds_per_deal_median": round(sorted(timings)[n // 2], 2),
        "misses": misses, "false_alarm_detail": alarms,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "latest.json").write_text(json.dumps(res, indent=2))
    lines = [f"# Eval results ({n} deals)", "",
             f"- Extraction accuracy, all fields: **{res['extraction_accuracy_all']:.1%}**",
             f"- Workbook math matches the tested formulas: **{math_ok}/{math_checks}**",
             f"- Decks with every number traced: **{tie_out_clean}/{n}**",
             f"- Planted errors caught: **{tp}/{tp + fn}**, false alarms: **{fa}**",
             f"- Deals where intake reported an unreadable line: **{deals_unreadable}** "
             f"(+{follow_on} disagreements that follow from it)",
             f"- Deals with a wrong value and nothing flagged: **{len(silent)}**",
             f"- Median seconds per deal: **{res['seconds_per_deal_median']}**", "",
             "| Layout | Field accuracy |", "|---|---|"]
    lines += [f"| {k} | {x:.1%} |" for k, x in sorted(res["extraction_accuracy"].items())]
    if misses:
        lines += ["", "## Misses", "", "| Deal | What | Got | Expected |", "|---|---|---|---|"]
        for m in misses[:40]:
            what = m.get("field") or f"planted {m.get('planted')}"
            lines.append(f"| {m['deal']} | {what} | {m.get('got', '')} | "
                         f"{m.get('want', m.get('not_found', ''))} |")
    (OUT / "latest.md").write_text("\n".join(lines) + "\n")
    # The portfolio wall for the hosted app, which has no out/ folder to read.
    from tieout.app.view import global_view
    (OUT / "deals.json").write_text(json.dumps(global_view(deals_dir, out_dir)["deals"], indent=1) + "\n")
    print("\n".join(lines[:7]))
    return res


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/deals"))
