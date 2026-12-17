"""Blind labelling: a person scores model-written texts before seeing any judge's opinion.

    streamlit run evals/label_app.py          # on your own machine
    the "Label the copy" page of the hosted app   # for testers, no setup

One text at a time, in a shuffled order. The page never shows which model wrote a text or
what a judge said, so the labels can be used to check the judges. No score is preselected.
On the hosted app, labels are kept in the private repository (labels/<name>.json), because the
hosted app forgets its files on restart; `python -m evals.calibrate --pull` brings them down.
"""

from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # run from anywhere
from evals.judge import RUBRICS  # noqa: E402
from tieout.events import GitHubStore  # noqa: E402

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


def store() -> GitHubStore | None:
    try:  # the hosted app keeps its settings in Secrets
        for k, v in st.secrets.items():
            os.environ.setdefault(k, str(v))
    except Exception:
        pass
    return GitHubStore.from_env(background=False)


def load(path: Path, slug: str, remote: GitHubStore | None) -> list[dict]:
    if path.exists():
        return json.loads(path.read_text())
    if remote is not None:  # a restarted hosted app: pick up where this person left off
        try:
            text = remote.read_files("labels").get(f"labels/{path.name}")
            if text:
                return json.loads(text)
        except Exception:
            pass
    return []


def main() -> None:
    st.title("Label the copy")
    st.caption("Score short texts a model wrote about real NYC buildings. About 2 minutes each. "
               "Your scores check whether an automatic grader can be trusted.")
    if not TEXTS.exists():
        st.error("No texts yet. Run ./scripts/record_models.sh first.")
        st.stop()
    who = st.text_input("Your first name (your scores are saved under it)").strip()
    if not who:
        st.stop()
    slug = re.sub(r"[^a-z0-9]+", "-", who.lower()).strip("-") or "anon"
    path = LABELS / f"human-{slug}.json"
    remote = store()
    if "rows" not in st.session_state or st.session_state.get("who") != slug:
        st.session_state.rows, st.session_state.who = load(path, slug, remote), slug
    rows = st.session_state.rows
    done = {r["id"] for r in rows}
    texts = json.loads(TEXTS.read_text())
    random.Random(slug).shuffle(texts)
    todo = [t for t in texts if t["id"] not in done]
    st.progress(len(done) / len(texts), text=f"{len(done)} of {len(texts)} texts scored. "
                "10 is a great contribution; stop any time, your progress is saved.")
    if not todo:
        st.success("All done. Thank you!")
        st.stop()
    t = todo[0]
    st.caption("Deck highlights" if t["kind"] == "deck_copy" else
               f"Email to a buyer who prefers: {t['context'].get('buyer', '')}")
    st.markdown("\n".join(f"> {line}" for line in t["text"].splitlines()))
    with st.expander("What the documents say (check each claim against this)", expanded=True):
        # A table, not metric tiles: tiles cut long figures ("$8,00..."), and a labeller has to
        # read every figure in full to judge whether a claim is supported.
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
        text = json.dumps(rows, indent=2) + "\n"
        try:
            LABELS.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        except OSError:
            pass
        if remote is not None and not remote.put_file(f"labels/{path.name}", text, f"labels {slug}"):
            st.warning("Saved on this page, but not yet to storage; it will retry on the next save.")
        st.rerun()


if __name__ == "__main__":
    st.set_page_config(page_title="Label the copy", layout="centered")
    main()
