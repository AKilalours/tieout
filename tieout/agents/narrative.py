"""Narrative agent: writes the deck's words. It never writes a number.

The model gets the metric names and their current values (so it can judge what is
noteworthy), but must refer to any number by placeholder. Text that breaks the rule is
sent back once with the reason; if it still fails, the template stays.
"""

from __future__ import annotations

import json

from tieout.agents.guard import problems
from tieout.deck.fmt import FORMATS
from tieout.llm import LLM, LLMError

SYSTEM = """You write offering memorandum copy for a commercial real estate brokerage.
Rules:
- Never type a digit. Refer to every number with a placeholder {metric|format}, using only the
  metrics listed. Formats: usd, pct, pct2, mult, count, year.
- Say only what the values support. No superlatives you cannot back up.
- Plain, confident broker language. Short lines; each line under 14 words.
Reply as JSON: {"lines": ["...", "..."]}"""

SLIDE_BRIEFS = {
    "highlights": "Four investment highlights for this building.",
    "property": "Three lines describing the property itself.",
    "comps": "Two lines explaining how the asking price compares with recorded nearby sales.",
}


def write(slide: str, values: dict[str, float], context: dict, llm: LLM, tone: str = "") -> dict:
    allowed = {k for k, v in values.items() if v is not None}
    shown = {k: FORMATS["pct" if k in ("cap_rate", "occupancy", "expense_ratio", "debt_yield")
                        else "usd" if "price" in k or k in ("noi", "egi", "opex") else "count"](v)
             for k, v in values.items() if v is not None and k in context.get("metrics", allowed)}
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps({
                "slide": slide, "brief": SLIDE_BRIEFS[slide], "firm_tone": tone,
                "property": {k: context[k] for k in ("address", "borough") if k in context},
                "metrics_you_may_use": shown})}]
    try:
        out = llm.chat_json("narrative", msgs)
        lines = [str(x) for x in out.get("lines", [])][:5]
        errs = [p for line in lines for p in problems(line, allowed)]
        if errs:
            msgs += [{"role": "assistant", "content": json.dumps(out)},
                     {"role": "user", "content": "Fix these and resend: " + "; ".join(sorted(set(errs)))}]
            out = llm.chat_json("narrative", msgs)
            lines = [str(x) for x in out.get("lines", [])][:5]
            errs = [p for line in lines for p in problems(line, allowed)]
        if lines and not errs:
            return {"lines": lines, "by": "model", "retried": len(msgs) > 2}
        return {"lines": None, "by": "template", "reason": "; ".join(sorted(set(errs))) or "empty"}
    except LLMError as e:
        return {"lines": None, "by": "template", "reason": str(e)}
