"""Tester reports in, a ranked fix list out: what testers said, tied to the agent that owns it.

Analogy: a restaurant reading its comment cards every Monday. Each card is filed under the station that
made the dish (grill, pastry), cards about the same dish are stacked, and a stack that also matches what the
kitchen saw (plates sent back) goes to the top of Monday's list.

* ``parse_issue`` reads the GitHub report form (.github/ISSUE_TEMPLATE/user-test-report.yml).
* ``scrub`` removes contact details, the one edit TESTING.md promises.
* ``triage`` splits a report into complaints and files each under a task area (trace, move, catch, buyers,
  proof) and a theme from ``tieout.friction.theme``, which names the agent that owns it.
* ``rank`` stacks complaints from many reports and puts first what most testers raised, what scored trust
  lowest, and what the friction detector also saw in real sessions.
* ``publish`` writes the README's "Tested by real users" block exactly as written, as each tester chose
  (name and role, role only, or not at all).

The GitHub workflow .github/workflows/tester-report.yml labels each new report and thanks the tester; it never
echoes their text back. ``python -m tieout.feedback weekly`` reads all reports with ``gh`` and writes
docs/feedback.md and the README block.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

from tieout.friction import theme

FIELDS = {
    "Your role": "role", "Years working in commercial real estate (0 is fine)": "years",
    "Tasks completed": "tasks", "Your answers to the tasks": "answers",
    "How useful would this be in your work? (1 = not at all, 5 = I would use it)": "useful",
    "How much do you trust the numbers it shows? (1 = not at all, 5 = fully)": "trust",
    "What worked well?": "worked", "What was confusing, wrong, or missing?": "broke",
    "Minutes spent": "minutes", "How may this report be credited in the README?": "credit",
    'Name to show (if you chose "Name and role")': "name",
}
AREAS = {"1": "trace", "2": "move", "3": "catch", "4": "buyers", "5": "proof"}
AREA_WORDS = {
    "trace": ("trace", "cell", "source row", "slide", "click"),
    "move": ("move it", "slider", "asking price", "price step", "moved"),
    "catch": ("catch", "needs a look", "blocked", "flag"),
    "buyers": ("buyer", "email", "draft", "send"),
    "proof": ("proof", "measured", "score", "result"),
}
NOTHING = re.compile(r"^\s*(none|n/?a|nothing|no issues?|all good|-+)\s*[.!]?\s*$", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{8,}\d)(?!\w)")
PROFILE = re.compile(r"https?://(?:www\.)?(?:linkedin\.com|wa\.me|t\.me|calendly\.com)/\S*", re.I)
CREDIT = {"Name and role", "Role only", "Do not publish"}


def parse_issue(body: str) -> dict:
    """The form's markdown: '### <label>' then the answer. Unknown headings are kept under their label."""
    out: dict = {}
    for block in re.split(r"^### ", body or "", flags=re.M)[1:]:
        label, _, value = block.partition("\n")
        value = value.strip()
        if value == "_No response_":
            value = ""
        key = FIELDS.get(label.strip(), label.strip())
        if key == "tasks":
            value = sorted(m for m in re.findall(r"- \[[xX]\] (\d)\.", value))
        out[key] = value
    for k in ("useful", "trust"):
        out[k] = int(out[k]) if str(out.get(k, "")).isdigit() else None
    if out.get("credit") not in CREDIT:
        out["credit"] = "Do not publish"            # anything unclear is not published
    return out


def scrub(text: str) -> str:
    """Remove contact details only: email addresses, phone numbers, profile and booking links."""
    text = EMAIL.sub("[contact removed]", text)
    text = PROFILE.sub("[contact removed]", text)
    return PHONE.sub(lambda m: "[contact removed]" if sum(c.isdigit() for c in m[0]) >= 9 else m[0], text)


def _area(line: str) -> str:
    m = re.match(r"\s*(?:task\s*)?([1-5])\s*[.):-]", line, re.I)
    if m:
        return AREAS[m[1]]
    low = line.lower()
    hits = [a for a, ws in AREA_WORDS.items() if any(w in low for w in ws)]
    return hits[0] if hits else "general"


def triage(report: dict) -> list[dict]:
    """One entry per complaint: the line, its task area, its theme and the agent that owns it."""
    out = []
    lines = [ln.strip(" -*\t") for ln in str(report.get("broke", "")).splitlines()]
    lines += [ln.strip(" -*\t") for ln in str(report.get("answers", "")).splitlines()
              if re.search(r"\b(no|not|wrong|confus|missing|unclear|would change|off)\b", ln, re.I)]
    for ln in lines:
        if not ln or NOTHING.match(ln):
            continue
        t = theme(ln)
        if "[contact removed]" in scrub(ln) and t["theme"] == "other":
            continue                                # a line that only shares contact details
        out.append({"line": scrub(ln), "area": _area(ln), "theme": t["theme"], "agent": t["agent"],
                    "low_trust": (report.get("trust") or 5) <= 2})
    return out


def labels(items: list[dict]) -> list[str]:
    names = {f"area:{i['area']}" for i in items} | {f"theme:{i['theme']}" for i in items}
    return ["user-test"] + sorted(names)


def thank_you(items: list[dict]) -> str:
    """The comment on a new report. It never repeats the tester's words."""
    areas = sorted({i["area"] for i in items})
    head = "Thank you for testing TieOut."
    if not items:
        return head + " Nothing to fix was raised; your report will appear in the README as you chose."
    return (f"{head} I filed {len(items)} point(s) under: {', '.join(areas)}. They go into the weekly fix "
            "list, ranked with every other report, and the README will show your report as you chose.")


def rank(reports: list[dict], friction_findings: list[dict] | None = None) -> list[dict]:
    """Stack complaints by (area, theme) across reports. Order: testers raising it, testers who rated trust
    1 or 2, then whether real sessions showed friction on the same agent."""
    friction_agents = {f.get("agent") for f in friction_findings or []}
    stacks: dict[tuple, dict] = defaultdict(lambda: {"reporters": set(), "low_trust": set(), "lines": []})
    for n, r in enumerate(reports):
        for i in triage(r):
            s = stacks[(i["area"], i["theme"], i["agent"])]
            s["reporters"].add(n)
            if i["low_trust"]:
                s["low_trust"].add(n)
            s["lines"].append(i["line"])
    out = [{"area": a, "theme": t, "agent": g, "testers": len(s["reporters"]),
            "low_trust": len(s["low_trust"]), "seen_in_sessions": g in friction_agents,
            "examples": s["lines"][:3]}
           for (a, t, g), s in stacks.items()]
    return sorted(out, key=lambda x: (-x["testers"], -x["low_trust"], not x["seen_in_sessions"], x["area"]))


START, END = "<!-- tester-reports:start -->", "<!-- tester-reports:end -->"


def publish(reports: list[dict]) -> str:
    """The README block: each report as written (contact details removed), credited as the tester chose."""
    shown = [r for r in reports if r.get("credit") in ("Name and role", "Role only")]
    if not shown:
        return f"{START}\nReports appear here exactly as written. None yet.\n{END}"
    rows = []
    for r in shown:
        who = scrub(str(r.get("role", "")).strip()) or "Tester"
        if r["credit"] == "Name and role" and str(r.get("name", "")).strip():
            who = f"{scrub(str(r['name']).strip())}, {who}"
        text = (f"**Worked:** {str(r.get('worked', '')).strip()}\n"
                f"**Confusing, wrong or missing:** {str(r.get('broke', '')).strip()}")
        quote = "\n".join(f"> {scrub(ln)}".rstrip() for ln in text.splitlines())
        rows.append(f"**{who}**: useful {r.get('useful')}/5, trust {r.get('trust')}/5\n{quote}")
    return f"{START}\n{len(shown)} report(s), exactly as written.\n\n" + "\n\n".join(rows) + f"\n{END}"


def update_readme(readme: str, block: str) -> str:
    if START in readme:
        return re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, readme, flags=re.S)
    return readme.replace("Reports appear here exactly as written. None yet.", block, 1)


def fix_list_markdown(ranked: list[dict]) -> str:
    lines = ["# What testers raised, ranked", "",
             "| # | Area | Theme | Agent to fix | Testers | Trust 1-2 | Also seen in sessions |",
             "|---|---|---|---|---|---|---|"]
    for n, s in enumerate(ranked, 1):
        seen = "yes" if s["seen_in_sessions"] else "no"
        lines.append(f"| {n} | {s['area']} | {s['theme']} | {s['agent']} | {s['testers']} | "
                     f"{s['low_trust']} | {seen} |")
    if not ranked:
        lines.append("| | no reports yet | | | | | |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "action":                         # inside the workflow: body comes from the environment only
        items = triage(parse_issue(os.environ.get("BODY", "")))
        Path(os.environ.get("OUT", "triage.json")).write_text(
            json.dumps({"labels": labels(items), "comment": thank_you(items)}))
        return 0
    if cmd == "weekly":                         # on your machine: python -m tieout.feedback weekly
        import subprocess

        cmd_ = ["gh", "issue", "list", "--label", "user-test", "--state", "all", "--limit", "500",
                "--json", "body"]
        raw = subprocess.run(cmd_, check=True, capture_output=True, text=True).stdout
        reports = [parse_issue(i["body"]) for i in json.loads(raw)]
        from tieout.events import LOG, is_app_session, read
        from tieout.friction import detect
        sessions = [e for e in read(LOG) if is_app_session(e)] if LOG.exists() else []
        Path("docs").mkdir(exist_ok=True)              # only agent names from sessions are used, never text
        Path("docs/feedback.md").write_text(fix_list_markdown(rank(reports, detect(sessions))))
        readme = Path("README.md")
        readme.write_text(update_readme(readme.read_text(), publish(reports)))
        print(f"{len(reports)} report(s): docs/feedback.md and the README block are updated")
        return 0
    print("usage: python -m tieout.feedback weekly")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
