"""The checker. It trusts no agent: it reopens the outputs and checks them against sources.

Findings carry a category so results can be scored apart:
  tie_out      a number in the deck that no source supports, or that is out of date
  consistency  documents that disagree with each other or with the public record
  review       intake could not read something and a person must look
  market       a metric outside the usual range; worth a look, not an error
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from pptx import Presentation
from pydantic import BaseModel

from tieout.cre.checks import check_cap_rate, check_dscr, check_expense_ratio
from tieout.deck.fmt import FORMATS
from tieout.ledger import Fact

RENT = "_in_place_rent"
NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?(?:%|x)?")


class Item(BaseModel):
    category: str
    severity: str  # info | warn | block
    rule: str
    message: str
    evidence: dict = {}


def deck_numbers(path: Path, exclude: list[str]) -> list[dict]:
    out = []
    for n, slide in enumerate(Presentation(path).slides, 1):
        texts = []
        for sh in slide.shapes:
            if sh.has_text_frame:
                texts += [p.text for p in sh.text_frame.paragraphs]
            if sh.has_table:
                texts += [c.text for r in sh.table.rows for c in r.cells]
        for t in texts:
            for ex in exclude:
                t = t.replace(ex, "")
            out += [{"slide": n, "text": m[0], "context": t[:80]} for m in NUMBER.finditer(t)]
    return out


def check_deck(deck: Path, values: dict[str, float], manifest: list[dict],
               exclude: list[str]) -> list[Item]:
    allowed: dict[str, list[str]] = {}
    for k, v in values.items():
        if v is None:
            continue
        for fname, f in FORMATS.items():
            allowed.setdefault(f(v), []).append(f"{k}|{fname}")
    items = []
    for n, slide in enumerate(Presentation(deck).slides, 1):
        for sh in slide.shapes:
            txt = sh.text_frame.text if sh.has_text_frame else " ".join(
                c.text for r in sh.table.rows for c in r.cells) if sh.has_table else ""
            if "{" in txt and "|" in txt:
                items.append(Item(category="tie_out", severity="block", rule="unfilled_placeholder",
                                  message=f"slide {n}: template text left on the slide",
                                  evidence={"slide": n, "text": txt[:80]}))
    for num in deck_numbers(deck, exclude):
        if num["text"] not in allowed:
            items.append(Item(category="tie_out", severity="block", rule="untraced_number",
                              message=f"slide {num['slide']}: {num['text']} matches no workbook "
                                      "cell or public record", evidence=num))
    for m in manifest:
        now = FORMATS[_kind(m)](values[m["metric"]])
        if now != m["text"]:
            items.append(Item(category="tie_out", severity="block", rule="stale_number",
                              message=f"slide {m['slide']}: shows {m['text']} for {m['metric']}, "
                                      f"the workbook now says {now}", evidence=m))
    return items


def _kind(m: dict) -> str:
    return m["format"]


def check_documents(facts: list[Fact], prop: dict, intake: dict) -> list[Item]:
    f = {x.key: x.value for x in facts}
    items: list[Item] = []
    unit_keys = Counter(x.key for x in facts if x.key.startswith("unit_") and x.key.endswith(RENT))
    dups = sorted(k[5:-len(RENT)].upper() for k, c in unit_keys.items() if c > 1)
    if dups:
        items.append(Item(category="consistency", severity="block", rule="duplicate_unit",
                          message=f"unit {', '.join(dups)} appears more than once in the rent roll"))
    if prop.get("units") and f["unit_count"] != prop["units"]:
        items.append(Item(category="consistency", severity="block", rule="unit_count_mismatch",
                          message=f"rent roll lists {f['unit_count']} homes; city building record "
                                  f"says {prop['units']}"))
    months = [date.fromisoformat(m) for m in intake["t12_months"]]
    expected = [(months[-1].year * 12 + months[-1].month - 12 + i) for i in range(1, 13)]
    if [m.year * 12 + m.month for m in months] != expected:
        items.append(Item(category="consistency", severity="block", rule="t12_not_consecutive",
                          message="operating statement does not cover 12 consecutive months: "
                                  + ", ".join(m.strftime("%b %Y") for m in months[:2]) + " ..."))
    occ = Decimal(f["occupied_count"]) / Decimal(f["unit_count"])
    if "stated_occupancy" in f and abs(Decimal(f["stated_occupancy"]) - occ) > Decimal("0.01"):
        items.append(Item(category="consistency", severity="warn", rule="email_occupancy_mismatch",
                          message=f"email states {Decimal(f['stated_occupancy']):.0%} occupied; rent roll "
                                  f"shows {occ:.0%}"))
    if "stated_avg_rent" in f and f["occupied_count"]:
        avg = Decimal(f["monthly_in_place_total"]) / Decimal(f["occupied_count"])
        if abs(Decimal(f["stated_avg_rent"]) / avg - 1) > Decimal("0.03"):
            items.append(Item(category="consistency", severity="warn", rule="email_rent_mismatch",
                              message=f"email states average rent ${f['stated_avg_rent']:,}; rent "
                                      f"roll averages ${avg:,.0f}"))
    for note in intake.get("rent_roll_notes", []):
        if "review" in note or "MISMATCH" in note:
            items.append(Item(category="review", severity="warn", rule="intake_unreadable",
                              message=note))
    # One entry per document row: a repaired row's market rent shares the row's repair.
    if prop.get("regulation") == "stabilized":
        items.append(Item(category="review", severity="warn", rule="rent_stabilized",
                          message="the state lists this building as having rent-stabilized units, and the "
                                  "rent roll does not say which; ask the seller for the registration "
                                  "before pricing any rent upside"))
    low = [x for x in facts if x.confidence < 1 and not x.key.endswith("_market_rent")]
    if low:
        named = list(dict.fromkeys(_where(x) for x in low))  # a duplicated row is named once
        items.append(Item(category="review", severity="warn", rule="low_confidence_reads",
                          message=f"{len(low)} values were repaired or partly read; spot-check "
                                  + "; ".join(named[:6]) + (" and more" if len(named) > 6 else ""),
                          evidence={"keys": [x.key for x in low], "where": named}))
    return items


def _where(x: Fact) -> str:
    """A human pointer to a fact: what it is and where in which document."""
    c = x.citation
    what = (f"unit {x.key[5:-len(RENT)].upper()} rent" if x.key.endswith(RENT)
            else x.key.replace("_", " "))
    at = c.file + (f" p.{c.page}" if c.page else "") + (f" {c.sheet}!{c.cell}" if c.cell else "")
    return f"{what} ({at})"


def check_typed(workbook: Path, cells: dict[str, str], manifest: list[dict],
                facts: list[Fact]) -> list[Item]:
    """A number on a slide may sit in a typed cell only if a document states it as is.

    Totals, counts and ratios must be formulas, so the trace can show what they add up.
    Recorded sales (public record) and labelled assumptions are allowed inputs.
    """
    from openpyxl import load_workbook
    wb = load_workbook(workbook)
    documented = {Decimal(str(x.value)) for x in facts if x.citation.kind != "computed"}
    items = []
    for m in manifest:
        k = m["metric"]
        ref = cells.get(k)
        if not ref or k.startswith(("comp_", "cap_")):
            continue
        sheet, addr = ref.rsplit("!", 1)
        v = wb[sheet.strip("'")][addr].value
        if isinstance(v, str) and v.startswith("="):
            continue
        if isinstance(v, (int, float)) and Decimal(str(v)) in documented:
            continue
        items.append(Item(category="tie_out", severity="block", rule="typed_number",
                          message=f"slide {m['slide']}: {m['text']} ({k}) is typed into {ref}, "
                                  "not a formula and not a documented value",
                          evidence={"metric": k, "cell": ref, "value": v}))
    return items


def check_market(values: dict[str, float]) -> list[Item]:
    found = (check_cap_rate(Decimal(str(values["cap_rate"])))
             + check_expense_ratio(Decimal(str(values["expense_ratio"])))
             + check_dscr(Decimal(str(values["dscr"]))))
    return [Item(category="market", severity=x.severity, rule=x.rule, message=x.message) for x in found]


def review_sheet(items: list[Item]) -> dict:
    status = ("blocked" if any(i.severity == "block" for i in items)
              else "needs review" if any(i.severity == "warn" for i in items) else "ready")
    return {"status": status, "items": [i.model_dump() for i in items]}


def save(sheet: dict, path: Path) -> None:
    path.write_text(json.dumps(sheet, indent=2, default=str))
