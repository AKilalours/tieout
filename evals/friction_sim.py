"""Simulated user sessions with known labels, to measure the friction detector.

Real usage data does not exist yet, so the detector is first measured on sessions whose
truth we set. The personas include noise (a single regenerate, one edit) that must NOT be
flagged. Real sessions from the app are reported separately and never mixed in.
"""

from __future__ import annotations

import random

HELD_OUT_ON = [False]

PERSONAS = {
    "happy": [],
    "deck_fighter": ["regenerate_loop", "heavy_rewrite"],
    "excel_person": ["excel_round_trip", "number_override"],
    "email_picky": ["email_rejections"],
    "angry": ["negative_feedback"],
    "drive_by": ["abandoned"],
    # Near misses: busy but satisfied users. None of these should be flagged.
    "careful_happy": [],
}


def session(sid: str, persona: str, rng: random.Random) -> tuple[list[dict], set[str]]:
    t = 1_000_000.0 + rng.random() * 1e5
    ev = []

    def e(type_, agent="", target="", text="", gap=(5, 40)):
        nonlocal t
        t += rng.uniform(*gap)
        ev.append({"session": sid, "ts": t, "type": type_, "agent": agent, "target": target,
                   "text": text})

    e("open_deal")
    e("step_view", target="review")
    if rng.random() < 0.5:  # noise: one harmless regenerate
        e("regenerate", "narrative", "highlights")
    if rng.random() < 0.4:  # noise: one small edit
        e("edit_text", "narrative", "highlights")
    if persona == "deck_fighter":
        for _ in range(rng.randint(3, 5)):
            e("regenerate", "narrative", "comps", gap=(10, 50))
        e("edit_text", "narrative", "comps")
        e("edit_text", "narrative", "highlights")
    if persona == "excel_person":
        e("override_number", "underwriter", "expense_ratio")
        e("download_xlsx")
        e("upload_edited_xlsx", gap=(120, 900))
    if persona == "email_picky":
        for i in range(rng.randint(3, 5)):
            e("reject_email", "outreach", f"b{i}")
    if persona == "angry":
        e("feedback", "underwriter", text=rng.choice(HELD_OUT["angry"] if HELD_OUT_ON[0] else
                                                     ["the cap rate is wrong again",
                                                      "numbers are off, fix this"]))
    if persona == "careful_happy":
        for _ in range(3):
            e("regenerate", "narrative", "pricing", gap=(200, 400))
        e("reject_email", "outreach", "b1")
        e("reject_email", "outreach", "b2")
        e("feedback", "deck", text=rng.choice(HELD_OUT["careful_happy"] if HELD_OUT_ON[0] else
                                              ["Love it, why didn't we have this before",
                                               "Great, saved me an afternoon",
                                               "Off to send this to the seller, thanks"]))
    if persona != "drive_by":
        e(rng.choice(["download_pptx", "approve_email", "done"]))
    return ev, set(PERSONAS[persona])


# Phrasings the detector was never tuned on. Used only for the held-out run.
HELD_OUT = {
    "angry": ["this keeps giving me the wrong NOI", "the deck is broken on slide four",
              "expense ratio is incorrect, again", "slow and the rents are messed up"],
    "careful_happy": ["why is this so fast, amazing", "nice, the comps look right to me",
                      "perfect, sending it off now", "really helpful, thanks for the trace"],
}


def run(n: int = 300, seed: int = 7, held_out: bool = False) -> dict:
    from tieout.friction import detect

    HELD_OUT_ON[0] = held_out
    rng = random.Random(seed + (1000 if held_out else 0))
    events, truth = [], {}
    for i in range(n):
        p = rng.choice(list(PERSONAS))
        ev, labels = session(f"s{i:04d}", p, rng)
        events += ev
        truth[f"s{i:04d}"] = labels
    found = {(f["session"], f["signal"]) for f in detect(events)}
    want = {(s, sig) for s, sigs in truth.items() for sig in sigs}
    tp, fp, fn = len(found & want), len(found - want), len(want - found)
    per = {}
    for sig in {s for v in PERSONAS.values() for s in v}:
        w = {x for x in want if x[1] == sig}
        f = {x for x in found if x[1] == sig}
        per[sig] = {"precision": round(len(w & f) / len(f), 3) if f else None,
                    "recall": round(len(w & f) / len(w), 3) if w else None}
    return {"sessions": n, "precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None, "per_signal": per}


if __name__ == "__main__":
    import json
    from pathlib import Path

    res = {"tuning_set": run(), "held_out": run(held_out=True),
           "note": "simulated sessions; real usage is reported separately"}
    Path("evals/results").mkdir(parents=True, exist_ok=True)
    Path("evals/results/friction.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
