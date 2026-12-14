"""Orchestrator: knows what depends on what, and turns a broker's request into a safe action.

The dependency graph is read from the workbook's own formulas, not hand-written, so it
stays right when the template changes. A change to one input marks exactly the cells,
metrics and slides downstream of it; only those are redone and shown as changed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import openpyxl
from openpyxl.utils.cell import range_boundaries

from tieout.llm import LLM, LLMError

REF = re.compile(r"(?:'([^']+)'|([A-Za-z0-9_]+))?!?\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?")
CELL_IN_FORMULA = re.compile(r"(?:'(?P<sheet>[^']+)'!)?\$?(?P<c1>[A-Z]{1,3})\$?(?P<r1>\d+)"
                             r"(?::\$?(?P<c2>[A-Z]{1,3})\$?(?P<r2>\d+))?")

# Inputs a broker may change, and where they live in the cell map.
INPUTS = {"asking_price": "asking_price", "ltv": "ltv", "rate": "rate",
          "amort_years": "amort_years"}


def dependency_graph(path: Path) -> dict[str, set[str]]:
    """cell -> cells it reads. Cells are 'Sheet!A1'."""
    wb = openpyxl.load_workbook(path)
    graph: dict[str, set[str]] = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    deps = set()
                    for m in CELL_IN_FORMULA.finditer(c.value[1:]):
                        sheet = m["sheet"] or ws.title
                        if m["c2"]:
                            lo_c, lo_r, hi_c, hi_r = range_boundaries(
                                f"{m['c1']}{m['r1']}:{m['c2']}{m['r2']}")
                            for r in range(lo_r, hi_r + 1):
                                for col in range(lo_c, hi_c + 1):
                                    deps.add(f"{sheet}!{openpyxl.utils.get_column_letter(col)}{r}")
                        else:
                            deps.add(f"{sheet}!{m['c1']}{m['r1']}")
                    graph[f"{ws.title}!{c.coordinate}"] = deps
    return graph


def downstream(graph: dict[str, set[str]], changed: set[str]) -> set[str]:
    rev: dict[str, set[str]] = {}
    for cell, deps in graph.items():
        for d in deps:
            rev.setdefault(d, set()).add(cell)
    seen, todo = set(changed), list(changed)
    while todo:
        for nxt in rev.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen - changed


def norm_ref(ref: str) -> str:
    sheet, cell = ref.rsplit("!", 1)
    return f"{sheet.strip(chr(39))}!{cell}"


def impact(graph: dict[str, set[str]], cells: dict[str, str], manifest: list[dict],
           metric: str) -> dict:
    """What changing one input touches: metrics and slides."""
    start = {norm_ref(cells[metric])}
    hit = downstream(graph, start) | start
    by_cell = {norm_ref(v): k for k, v in cells.items()}
    metrics = sorted({by_cell[c] for c in hit if c in by_cell})
    slides = sorted({m["slide"] for m in manifest if m["metric"] in metrics})
    return {"input": metric, "metrics": metrics, "slides": slides,
            "untouched_slides": sorted({m["slide"] for m in manifest} - set(slides))}


# ---------------------------------------------------------------- broker requests

TOOLS = {
    "set_input": "Change one input. args: {name: asking_price|ltv|rate|amort_years, value: number}",
    "explain": "Explain where a number on the deck comes from. args: {metric: name}",
    "rewrite_slide": "Reword a slide's text. args: {slide: highlights|property|comps, instruction: text}",
    "draft_emails": "Draft buyer emails for approval. args: {}",
    "none": "The request needs a person, or is not something these tools do. args: {reason: text}",
}
SYSTEM = ("You route a broker's request on one deal to exactly one tool. Reply as JSON "
          '{"tool": name, "args": {...}}. Tools:\n' + "\n".join(f"- {k}: {v}" for k, v in TOOLS.items())
          + "\nNever send email or approve anything; those are for a person.")

MONEY = re.compile(r"\$?\s*([\d.,]+)\s*(m|mm|million|k|thousand)?\b", re.I)


def parse_number(text: str) -> float | None:
    m = MONEY.search(text)
    if not m:
        return None
    v = float(m[1].replace(",", ""))
    unit = (m[2] or "").lower()
    if unit in ("m", "mm", "million"):
        v *= 1_000_000
    elif unit in ("k", "thousand"):
        v *= 1_000
    if "%" in text[m.end():m.end() + 2] or (v < 1 and "rate" in text.lower()):
        v = v / 100 if v >= 1 else v
    return v


def route_rules(text: str) -> dict | None:
    t = text.lower()
    if re.search(r"\b(ask|asking|price)\b", t) and re.search(r"\d", t):
        return {"tool": "set_input", "args": {"name": "asking_price", "value": parse_number(t)}}
    if re.search(r"\b(ltv|loan to value|leverage)\b", t) and re.search(r"\d", t):
        v = parse_number(t)
        return {"tool": "set_input", "args": {"name": "ltv", "value": v / 100 if v and v > 1 else v}}
    if re.search(r"\b(rate|interest)\b", t) and re.search(r"\d", t):
        v = parse_number(t)
        return {"tool": "set_input", "args": {"name": "rate", "value": v / 100 if v and v > 1 else v}}
    if re.search(r"\b(where|how|why)\b.*\b(come|from|calculated|computed)\b", t):
        for k in ("noi", "cap_rate", "price_per_unit", "dscr", "occupancy", "expense_ratio", "grm"):
            if k.replace("_", " ") in t or k in t:
                return {"tool": "explain", "args": {"metric": k}}
    if re.search(r"\b(email|outreach|buyers?)\b", t):
        return {"tool": "draft_emails", "args": {}}
    return None


def route(text: str, llm: LLM | None) -> dict:
    """Rules first; the model only for what rules cannot place. Result says which decided."""
    r = route_rules(text)
    if r:
        return {**r, "by": "rules"}
    if llm and llm.enabled:
        try:
            out = llm.chat_json("orchestrator", [{"role": "system", "content": SYSTEM},
                                                 {"role": "user", "content": text}])
            if out.get("tool") in TOOLS:
                if out["tool"] == "set_input" and out.get("args", {}).get("name") not in INPUTS:
                    return {"tool": "none", "args": {"reason": "that input cannot be changed here"},
                            "by": "model, refused"}
                return {"tool": out["tool"], "args": out.get("args", {}), "by": "model"}
        except LLMError:
            pass
    return {"tool": "none", "args": {"reason": "I could not match that to an action"}, "by": "rules"}


def explain(metric: str, cells: dict[str, str], path: Path) -> dict:
    """The formula behind a metric and the cells it reads, one level down."""
    wb = openpyxl.load_workbook(path)
    sheet, cell = norm_ref(cells[metric]).split("!")
    formula = wb[sheet][cell].value
    return {"metric": metric, "cell": f"{sheet}!{cell}", "formula": formula,
            "reads": json.dumps(sorted(dependency_graph(path).get(f"{sheet}!{cell}", set()))[:8])}
