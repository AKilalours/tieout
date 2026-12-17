"""Friction detector: finds where users struggle or work around the product, from behavior.

Users rarely file bug reports. They regenerate the same slide again and again, type over a
number, take the workbook to Excel and bring it back, or reject draft after draft. Each
pattern below is one of those, tied to the agent responsible, so the weekly report says
which agent to fix next.
"""

from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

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


# ---------------------------------------------------------------- weekly report from real sessions

def weekly(events: list[dict], now: float | None = None, days: int | None = 7) -> dict:
    """The report for app sessions that started in the last `days` days (all sessions if None).

    Only events the app wrote are counted (see events.is_app_session); anything else, such as
    simulated sessions, is dropped and counted as ignored, so the two can never mix. A session is
    kept whole, so one that started inside the window is not cut in half.
    """
    from tieout.events import is_app_session

    now = time.time() if now is None else now
    real = [e for e in events if is_app_session(e)]
    seen, unique = set(), []
    for e in real:  # the same event read twice (local file and private store) counts once
        key = (e["session"], e["ts"], e["type"], e["target"])
        if key not in seen:
            seen.add(key)
            unique.append(e)
    start: dict[str, float] = {}
    for e in unique:
        start[e["session"]] = min(start.get(e["session"], e["ts"]), e["ts"])
    since = now - days * 86400 if days is not None else None
    keep = {s for s, t in start.items() if since is None or t >= since}
    window = [e for e in unique if e["session"] in keep]
    findings = detect(window)
    out = report(findings, len(keep))
    out.update({"events": len(window), "ignored_not_app": len(events) - len(real),
                "since": since, "days": days, "findings": findings,
                "feedback_themes": dict(Counter(theme(e["text"])["theme"] for e in window
                                                if e["type"] == "feedback" and e["text"]))})
    return out


def render(rep: dict, source: str) -> str:
    when = "all time"
    if rep["since"] is not None:
        day = datetime.fromtimestamp(rep["since"], timezone.utc)
        when = f"last {rep['days']} days (since {day:%Y-%m-%d} UTC)"
    lines = ["Friction report: real app sessions only. Simulated results are in evals/results/friction.json.",
             f"Source: {source}", f"Window: {when}"]
    if rep["ignored_not_app"]:
        lines.append(f"Ignored {rep['ignored_not_app']} events that the app did not write.")
    if not rep["sessions"]:
        lines.append("No real sessions in this window. Nothing to report.")
        return "\n".join(lines)
    lines += [f"Sessions: {rep['sessions']}   with friction: {rep['sessions_with_friction']}   "
              f"events: {rep['events']}", ""]
    if not rep["findings"]:
        lines.append("No friction signals found.")
        return "\n".join(lines)
    lines.append("Signals:")
    for sig, n in sorted(rep["signals"].items(), key=lambda x: -x[1]):
        lines.append(f"  {sig:<18} {n:>3}  {SIGNALS[sig]}")
    lines += ["", "Agents to fix first:"] + [f"  {a:<14} {n:>3}" for a, n in rep["top_agents"]]
    if rep["feedback_themes"]:
        lines += ["", "Feedback themes:"] + [f"  {t:<14} {n:>3}" for t, n in rep["feedback_themes"].items()]
    lines += ["", "Evidence:"] + [f"  {f['session']}  {f['signal']:<18} {f['agent']:<12} {f['evidence']}"
                                  for f in rep["findings"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    from pathlib import Path

    from tieout.events import GitHubStore, log_path, read

    ap = argparse.ArgumentParser(prog="python -m tieout.friction",
                                 description="Weekly friction report from real app sessions only.")
    ap.add_argument("--from", dest="src", type=Path,
                    help="a .jsonl file or a folder of them (for example a clone of the events repo)")
    ap.add_argument("--days", type=int, default=7,
                    help="sessions that started in the last N days (default 7)")
    ap.add_argument("--all", action="store_true", help="every stored session")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    a = ap.parse_args(argv)
    days = None if a.all else a.days
    store = None if a.src else GitHubStore.from_env(background=False)
    if store is not None:
        since_day = "" if days is None else \
            f"{datetime.fromtimestamp(time.time() - days * 86400 - 86400, timezone.utc):%Y-%m-%d}"
        try:
            events, source = store.read_all(since_day), f"private repository {store.repo}"
        except Exception as err:
            print(f"Could not read the private events repository: {err}")
            return 1
    else:
        src = a.src or log_path()
        events, source = read(src), str(src)
    rep = weekly(events, days=days)
    print(json.dumps(rep, indent=2) if a.json else render(rep, source))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
