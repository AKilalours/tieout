"""Blind labelling: a person scores model-written texts before seeing any judge's opinion.

    streamlit run evals/label_app.py

One text at a time, in a shuffled order. The page never shows which model wrote a text or
what a judge said, so the labels can be used to check the judges.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from anywhere
from evals.judge import RUBRICS  # noqa: E402

TEXTS = Path("evals/results/judged_texts.json")
LABELS = Path("evals/labels")
FACTS = [("asking_price", "Asking", "usd"), ("units", "Homes", "n"), ("occupancy", "Occupied", "pct"),
         ("noi", "NOI", "usd"), ("cap_rate", "Cap rate", "pct"), ("price_per_unit", "Per home", "usd"),
         ("comps_median_ppu", "Comps median per home", "usd"), ("expense_ratio", "Expense ratio", "pct"),
         ("dscr", "DSCR", "x"), ("year_built", "Built", "year")]


def show(v, f):
    if v is None:
        return "–"
    return {"usd": f"${v:,.0f}", "pct": f"{v:.1%}", "x": f"{v:.2f}x", "year": f"{v:.0f}"}.get(f, f"{v:,.0f}")


st.set_page_config(page_title="Label the copy", layout="centered")
st.title("Label the copy")
if not TEXTS.exists():
    st.error("No texts yet. Run ./scripts/record_models.sh first.")
    st.stop()
who = st.text_input("Your name (labels are saved under it)").strip()
if not who:
    st.stop()
slug = re.sub(r"[^a-z0-9]+", "-", who.lower()).strip("-")
path = LABELS / f"human-{slug}.json"
rows = json.loads(path.read_text()) if path.exists() else []
done = {r["id"] for r in rows}
texts = json.loads(TEXTS.read_text())
random.Random(slug).shuffle(texts)
todo = [t for t in texts if t["id"] not in done]
st.progress(len(done) / len(texts), text=f"{len(done)} of {len(texts)} texts labelled "
            f"({len(rows)} labels; 30 are needed to check a judge)")
if not todo:
    st.success("All done. Next: TIEOUT_LLM_MODE=record python -m evals.calibrate")
    st.stop()
t = todo[0]
st.caption("Deck highlights" if t["kind"] == "deck_copy" else
           f"Email to a buyer who prefers: {t['context'].get('buyer', '')}")
st.markdown("\n".join(f"> {line}" for line in t["text"].splitlines()))
with st.expander("What the documents say (check each claim against this)", expanded=True):
    # A table, not metric tiles: tiles cut long figures ("$8,00..."), and a labeller has to read
    # every figure in full to judge whether a claim is supported.
    st.markdown("| | |\n|---|---|\n" + "\n".join(
        f"| {label} | **{show(t['values'].get(k), f)}** |" for k, label, f in FACTS))
# No score is preselected: a label only counts when the person chose it. (A first version
# started every slider at 3, and a click-through run saved 155 of 160 labels as 3.)
scores = {}
for crit, desc in RUBRICS[t["kind"]].items():
    scores[crit] = st.radio(f"**{crit}**: {desc}", [1, 2, 3, 4, 5], index=None, horizontal=True,
                            key=f"{t['id']}-{crit}")
missing = [c for c, s in scores.items() if s is None]
if missing:
    st.caption("Score every line to save: " + ", ".join(missing))
if st.button("Save and next", type="primary", disabled=bool(missing)):
    rows += [{"id": t["id"], "kind": t["kind"], "criterion": c, "human": s, "labeller": who}
             for c, s in scores.items()]
    LABELS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2) + "\n")
    st.rerun()
