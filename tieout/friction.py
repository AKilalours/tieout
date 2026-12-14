"""Friction detector: finds where users struggle or work around the product, from behavior.

Users rarely file bug reports. They regenerate the same slide again and again, type over a
number, take the workbook to Excel and bring it back, or reject draft after draft. Each
pattern below is one of those, tied to the agent responsible, so the weekly report says
which agent to fix next.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from tieout.llm import LLM, LLMError

SIGNALS = {
    "regenerate_loop": "regenerated the same thing 3+ times within 3 minutes",
    "number_override": "typed over a number the system produced",
    "excel_round_trip": "downloaded the workbook and uploaded an edited copy",
    "email_rejections": "rejected 3+ email drafts in one session",
    "heavy_rewrite": "rewrote 2+ blocks of generated text",
    "negative_feedback": "gave a thumbs down or a complaint",
    "abandoned": "opened a deal and left without downloading or approving anything",
}


def detect(events: list[dict]) -> list[dict]:
    """One finding per (session, signal), with the agent at fault and the evidence."""
    by_session: dict[str, list[dict]] = defaultdict(list)
    for e in sorted(events, key=lambda e: e["ts"]):
        by_session[e["session"]].append(e)
    out = []
    for sid, es in by_session.items():
        def add(sig, agent, evidence, sid=sid):
            out.append({"session": sid, "signal": sig, "agent": agent, "evidence": evidence})

        regen: dict[str, list[float]] = defaultdict(list)
        for e in es:
            if e["type"] == "regenerate":
                regen[e["target"]].append(e["ts"])
        for target, ts in regen.items():
            if any(ts[i + 2] - ts[i] <= 180 for i in range(len(ts) - 2)):
                add("regenerate_loop", next(e["agent"] for e in es if e["target"] == target),
                    f"{len(ts)} regenerations of {target}")
        overrides = [e for e in es if e["type"] == "override_number"]
        if overrides:
            add("number_override", overrides[0]["agent"] or "underwriter",
                f"{len(overrides)} numbers typed over: " + ", ".join(e["target"] for e in overrides[:3]))
        types = [e["type"] for e in es]
        if "download_xlsx" in types and "upload_edited_xlsx" in types[types.index("download_xlsx"):]:
            add("excel_round_trip", "underwriter", "workbook edited outside and re-uploaded")
        rej = [e for e in es if e["type"] == "reject_email"]
        if len(rej) >= 3:
            add("email_rejections", "outreach", f"{len(rej)} drafts rejected")
        edits = [e for e in es if e["type"] in ("edit_text", "edit_email")]
        if len(edits) >= 2:
            add("heavy_rewrite", Counter(e["agent"] for e in edits).most_common(1)[0][0],
                f"{len(edits)} blocks rewritten")
        neg = [e for e in es if e["type"] == "thumbs_down"
               or (e["type"] == "feedback" and _negative(e["text"]))]
        if neg:
            add("negative_feedback", neg[0]["agent"] or "unknown", neg[0]["text"][:120] or "thumbs down")
        finished = {"download_xlsx", "download_pptx", "approve_email", "done"}
        if "open_deal" in types and not finished & set(types):
            add("abandoned", "unknown", f"left after {len(es)} actions")
    return out


NEG = re.compile(r"\b(wrong|bad|slow|useless|broken|annoying|incorrect|messed up|not right|"
                 r"doesn'?t work|is off|are off|still off|fix (this|it)|again\b)", re.I)
PRAISE = re.compile(r"\b(love|great|thanks|thank you|saved|perfect|nice|awesome|helpful)\b", re.I)


def _negative(text: str) -> bool:
    """A complaint names a problem and is not praise. Whole words only."""
    return bool(NEG.search(text)) and not PRAISE.search(text)


def report(findings: list[dict], sessions: int) -> dict:
    by_agent = Counter(f["agent"] for f in findings)
    by_signal = Counter(f["signal"] for f in findings)
    hit = len({f["session"] for f in findings})
    return {"sessions": sessions, "sessions_with_friction": hit,
            "top_agents": by_agent.most_common(3), "signals": dict(by_signal)}


# ---------------------------------------------------------------- feedback themes

THEMES = {
    "numbers": ("number", "wrong", "price", "noi", "cap", "rent", "math", "total"),
    "wording": ("tone", "wording", "generic", "boring", "salesy", "copy", "text"),
    "layout_brand": ("logo", "color", "font", "layout", "template", "brand", "slide order"),
    "missing": ("missing", "add", "where is", "need", "include"),
    "speed": ("slow", "wait", "took", "loading"),
}
THEME_AGENT = {"numbers": "underwriter", "wording": "narrative", "layout_brand": "deck",
               "missing": "intake", "speed": "orchestrator"}


def theme(text: str, llm: LLM | None = None) -> dict:
    t = text.lower()
    scores = {k: sum(w in t for w in ws) for k, ws in THEMES.items()}
    best = max(scores, key=scores.get)
    if scores[best] > 0:
        return {"theme": best, "agent": THEME_AGENT[best], "by": "rules"}
    if llm and llm.enabled:
        try:
            out = llm.chat_json("feedback_theme", [
                {"role": "system", "content": "Classify user feedback about a deal-document product "
                 f"into one theme of {list(THEMES)} or 'other'. JSON: {{\"theme\": name}}"},
                {"role": "user", "content": text}])
            th = out.get("theme")
            if th in THEMES:
                return {"theme": th, "agent": THEME_AGENT[th], "by": "model"}
        except LLMError:
            pass
    return {"theme": "other", "agent": "unknown", "by": "rules"}
