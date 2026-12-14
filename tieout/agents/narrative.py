"""Narrative agent: writes the deck's words. It never writes a number.

The model gets the metric names and their current values (so it can judge what is
noteworthy), but must refer to any number by placeholder. Text that breaks the rule is
sent back once with the reason; if it still fails, the template stays.
"""

from __future__ import annotations

import json

from tieout.agents.guard import problems
from tieout.agents.tokens import in_words, tokens
from tieout.llm import LLM, LLMError

PROMPT_VERSION = "v2"
SYSTEM = """(prompt v2) You write offering memorandum copy for a commercial real estate brokerage.
You never write a number. To mention one, copy a token from "tokens" exactly, braces included.
Never write digits or number words (no "ten", "half", "percent").
Use "how it looks" to decide what to emphasise. Say nothing it does not support.
Plain, confident broker language. Each line under 14 words.
Example. tokens: {"homes": "{units|count}", "cap rate": "{cap_rate|pct}"}; how it looks:
{"occupancy": "full", "age": "prewar"}. Reply:
{"lines": ["Prewar walk-up with {units|count} homes", "Fully occupied today",
 "Offered at a {cap_rate|pct} cap rate"]}
Reply with JSON only: {"lines": ["...", "..."]}"""

SLIDE_BRIEFS = {
    "highlights": "Four investment highlights for this building.",
    "property": "Three lines describing the property itself.",
    "comps": "Two lines explaining how the asking price compares with recorded nearby sales.",
}


def write(slide: str, values: dict[str, float], context: dict, llm: LLM, tone: str = "") -> dict:
    allowed = {k for k, v in values.items() if v is not None}
    toks = tokens(values)
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps({
                "slide": slide, "brief": SLIDE_BRIEFS[slide], "firm_tone": tone,
                "property": {k: context[k] for k in ("address", "borough") if k in context},
                "tokens": toks, "how it looks": in_words(values)})}]
    try:
        out = llm.chat_json("narrative", msgs)
        lines = [str(x) for x in out.get("lines", [])][:5]
        lits = [context.get("address", "")]
        errs = [p for line in lines for p in problems(line, allowed, lits)]
        if errs:
            msgs += [{"role": "assistant", "content": json.dumps(out)},
                     {"role": "user", "content": "Fix these and resend: " + "; ".join(sorted(set(errs)))
                      + ". The only tokens you may use are: " + ", ".join(toks.values())}]
            out = llm.chat_json("narrative", msgs)
            lines = [str(x) for x in out.get("lines", [])][:5]
            errs = [p for line in lines for p in problems(line, allowed, lits)]
        if lines and not errs:
            return {"lines": lines, "by": "model", "retried": len(msgs) > 2}
        return {"lines": None, "by": "template", "reason": "; ".join(sorted(set(errs))) or "empty"}
    except LLMError as e:
        return {"lines": None, "by": "template", "reason": str(e)}
