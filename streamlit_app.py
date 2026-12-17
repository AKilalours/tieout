"""TieOut app. Pick a deal or bring your own; the story shows what happened, the panel below acts on it."""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from evals.judge import RUBRICS, calibration
from tieout import events
from tieout.agents import orchestrator, outreach
from tieout.app import helpers, view
from tieout.app.scenarios import grid
from tieout.data.firms import FIRMS
from tieout.llm import LLM, ModelConfig
from tieout.pipeline import BORO, run_deal

st.set_page_config(page_title="TieOut", page_icon="📐", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""<style>header[data-testid="stHeader"],footer,#MainMenu{display:none}
.block-container{padding-top:.6rem;max-width:1240px}.stApp{background:#F6F3EC}
div.stButton>button{border-radius:999px;font-weight:700}</style>""", unsafe_allow_html=True)

DEALS = Path(os.environ.get("TIEOUT_DEALS", "data/deals"))
WORK = Path(os.environ.get("TIEOUT_WORK", "out/app"))
try:
    for k, v in st.secrets.items():
        os.environ.setdefault(k, str(v))
except Exception:
    pass
S = st.session_state
S.setdefault("session", events.new_session())


def model() -> LLM:
    """A live model if configured; otherwise the recorded answers of the best measured model."""
    cfg = ModelConfig.from_env()
    if os.environ.get("LLM_MODEL") and (os.environ.get("LLM_API_KEY") or "localhost" in cfg.base_url):
        return LLM(cfg, mode=os.environ.get("TIEOUT_LLM_MODE", "live"))
    return LLM(ModelConfig(cfg.base_url, os.environ.get("TIEOUT_REPLAY_MODEL", "llama3.1:8b")), mode="replay")


@st.cache_data(show_spinner=False)
def story(deal_dir: str, firm: str) -> tuple[str, dict]:
    dd = Path(deal_dir)
    r = run_deal(dd, WORK / dd.name, firm=firm, llm=model())
    v = view.build(r, dd, WORK / dd.name)
    v["scenarios"] = grid(r["facts"], firm, r["prop"]["address"], r["comps"], float(r["values"]["asking_price"]))
    return view.page(v, "all", view.global_view()), {"emails": r["emails"], "cells": r["cells"],
                                                      "narrative": r["run"]["narrative"]}


# ---------------------------------------------------------------- pick a deal
index = json.loads((DEALS / "index.json").read_text()) if (DEALS / "index.json").exists() else []
top = st.columns([3, 2, 1])
names = {f"{d['address']} · {BORO[d['borough']]} · {d['units']} homes": d for d in index}
choice = top[0].selectbox("Deal", list(names), label_visibility="collapsed") if names else None
firm = top[1].selectbox("Firm", list(FIRMS), format_func=lambda k: FIRMS[k]["name"], label_visibility="collapsed")
with top[2].popover("Bring your own"):
    with st.form("up"):
        rr = st.file_uploader("Rent roll", type=["xlsx", "pdf"])
        t12 = st.file_uploader("Operating statement (12 months)", type=["xlsx", "pdf"])
        mail = st.text_area("Seller email", height=80)
        addr = st.text_input("Address")
        boro = st.selectbox("Borough", list(BORO))
        units = st.number_input("Homes", 1, 2000, 24)
        if st.form_submit_button("Run") and rr and t12 and addr:
            prop = {"source": "entered by user", "bbl": "", "address": addr, "borough": boro, "units": int(units),
                    "year_built": 0, "res_area_sqft": 0, "floors": 0}
            S.upload = str(helpers.save_upload(WORK / "uploads", rr, t12, mail, prop, firm))
deal_dir = S.get("upload") or (str(DEALS / names[choice]["deal_id"]) if choice else None)
if not deal_dir:
    st.stop()
if S.get("opened") != deal_dir:
    events.log(S.session, "open_deal", target=Path(deal_dir).name)
    S.opened = deal_dir

with st.spinner("Agents at work"):
    html, r = story(deal_dir, firm)
components.html(html, height=5200, scrolling=False)

# ---------------------------------------------------------------- your turn
st.markdown("### Your turn")
a, b, c = st.tabs(["Approve buyer emails", "Ask or change", "Label the copy"])
with a:
    who = st.text_input("Your name, to approve")
    S.setdefault("drafts", {})
    drafts = S.drafts.setdefault(deal_dir, r["emails"])
    for i, d in enumerate(drafts):
        cols = st.columns([5, 1, 1])
        cols[0].markdown(f"**{d['buyer']}** · {d['company']} — {d['subject']}  \n`{d['status']}`"
                         + (f" · {d['hold_reason']}" if d.get("hold_reason") else ""))
        if d["status"] == "awaiting approval":
            if cols[1].button("Approve", key=f"a{i}", disabled=not who.strip()):
                drafts[i] = outreach.approve(d, who)
                events.log(S.session, "approve_email", "outreach", d["buyer_id"])
                st.rerun()
            if cols[2].button("Reject", key=f"r{i}"):
                drafts[i] = outreach.reject(d, who or "unknown", "not a fit")
                events.log(S.session, "reject_email", "outreach", d["buyer_id"])
                st.rerun()
    st.caption("Nothing is sent from here.")
with b:
    q = st.chat_input("“drop the ask to 11.5m”, “where does NOI come from”")
    if q:
        events.log(S.session, "ask", "orchestrator", text=q)
        act = orchestrator.route(q, model())
        st.write(f"**{act['tool'].replace('_', ' ')}** {act['args']} · decided by {act['by']}")
        if act["tool"] == "explain" and act["args"].get("metric") in r["cells"]:
            e = orchestrator.explain(act["args"]["metric"], r["cells"], WORK / Path(deal_dir).name / "underwriting.xlsx")
            st.code(f"{e['cell']}  {e['formula']}")
        elif act["tool"] == "set_input":
            st.info("Use the sliders in “Move it” above: every position there is a recalculated workbook.")
with c:
    cal = calibration()
    st.caption(cal.get("status", f"{cal.get('labels')} labels"))
    lines = r["narrative"].get("highlights")
    if lines:
        st.write("\n".join(f"- {x}" for x in lines))
        scores = {k: st.select_slider(k, [1, 2, 3, 4, 5], 3, key=f"l{k}") for k in RUBRICS["deck_copy"]}
        if st.button("Save my labels"):
            p = Path("evals/labels") / f"{S.session}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            rows = json.loads(p.read_text()) if p.exists() else []
            rows += [{"kind": "deck_copy", "criterion": k, "human": v, "judge": None, "deal": Path(deal_dir).name,
                      "text": lines} for k, v in scores.items()]
            p.write_text(json.dumps(rows, indent=2))
            st.success("Saved")
    else:
        st.caption("This deal's copy came from the template; pick a deal with model-written copy to label.")
