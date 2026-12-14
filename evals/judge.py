"""Subjective evals: a rubric judge for deck copy and buyer emails, and how far to trust it.

The judge scores 1 to 5 per criterion with a reason. It is checked against human labels
(evals/labels/*.json, written in the app's labelling page). Until enough labels exist the
report says so instead of quoting a judge score as if it meant something.
"""

from __future__ import annotations

import json
from pathlib import Path

from tieout.llm import LLM, LLMError

RUBRICS = {
    "deck_copy": {
        "supported": "Every claim is backed by the values given. 5 = all, 1 = invents facts.",
        "clarity": "A busy broker gets the point in one read. 5 = instantly, 1 = confusing.",
        "specific": "Names this building's real strengths, not boilerplate. 5 = specific, 1 = generic.",
        "tone": "Confident, professional, no hype. 5 = right for an institutional buyer, 1 = salesy.",
    },
    "buyer_email": {
        "personal": "Uses what we know about this buyer. 5 = clearly for them, 1 = mass mail.",
        "supported": "Every claim is backed by the values given. 5 = all, 1 = invents facts.",
        "ask": "One clear, easy next step. 5 = obvious, 1 = none or several.",
        "respectful": "No pressure or false urgency. 5 = respectful, 1 = pushy.",
    },
}

SYSTEM = """You grade commercial real estate marketing text against a rubric. Be strict; a 5 is
rare. Reply as JSON: {"scores": {criterion: 1-5}, "reasons": {criterion: "one short reason"}}"""


def judge(kind: str, text: str, values: dict, llm: LLM, context: dict | None = None) -> dict:
    rubric = RUBRICS[kind]
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps({"rubric": rubric, "values": values,
                                                    "context": context or {}, "text": text})}]
    try:
        out = llm.chat_json(f"judge:{kind}", msgs)
        scores = {k: int(out["scores"][k]) for k in rubric}
        if not all(1 <= v <= 5 for v in scores.values()):
            raise ValueError("score out of range")
        return {"scores": scores, "reasons": out.get("reasons", {}),
                "mean": round(sum(scores.values()) / len(scores), 2)}
    except (LLMError, KeyError, ValueError, TypeError) as e:
        return {"error": str(e)}


def quadratic_kappa(a: list[int], b: list[int], k: int = 5) -> float:
    """Agreement between two raters on a 1..k scale; 1 is perfect, 0 is chance."""
    n = len(a)
    if n == 0:
        return float("nan")
    obs = [[0] * k for _ in range(k)]
    for x, y in zip(a, b, strict=True):
        obs[x - 1][y - 1] += 1
    ha = [sum(r) for r in obs]
    hb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * obs[i][j]
            den += w * ha[i] * hb[j] / n
    return 1 - num / den if den else 1.0


def calibration(labels_dir: Path = Path("evals/labels"), min_labels: int = 30) -> dict:
    """Judge vs human, per criterion. Labels: {"kind","criterion","human","judge"} rows."""
    rows = []
    for p in labels_dir.glob("*.json"):
        rows += json.loads(p.read_text())
    if len(rows) < min_labels:
        return {"status": f"{len(rows)} human labels; need {min_labels} before the judge is trusted",
                "labels": len(rows)}
    out = {"labels": len(rows), "criteria": {}}
    for crit in sorted({r["criterion"] for r in rows}):
        rs = [r for r in rows if r["criterion"] == crit]
        h, j = [r["human"] for r in rs], [r["judge"] for r in rs]
        out["criteria"][crit] = {
            "n": len(rs), "exact": round(sum(x == y for x, y in zip(h, j, strict=True)) / len(rs), 3),
            "within_one": round(sum(abs(x - y) <= 1 for x, y in zip(h, j, strict=True)) / len(rs), 3),
            "kappa": round(quadratic_kappa(h, j), 3)}
    return out
