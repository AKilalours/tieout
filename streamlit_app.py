"""TieOut app. Pick a deal or bring your own; the story shows what happened, the panel below acts on it."""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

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
# The owner and reviewers open the app with ?staff=1 so their visits are not counted as real
# users. Kept for the whole visit, so following a link inside the app does not drop it.
S.staff = S.get("staff") or "staff" in st.query_params


def track(*args, **kw) -> None:
    if not S.staff:
        events.log(*args, **kw)


# One app, one link for testers: <app link>?page=label opens the labelling page. (A multipage
# link worked locally but crashed on the hosted app's newer Streamlit, so pages are routed here.)
if st.query_params.get("page") == "label":
    from evals.label_app import main as label_page
    label_page()
    st.stop()


def model() -> LLM:
    """A live model if configured; otherwise the recorded answers of the best measured model."""
    cfg = ModelConfig.from_env()
    if os.environ.get("LLM_MODEL") and (os.environ.get("LLM_API_KEY") or "localhost" in cfg.base_url):
        return LLM(cfg, mode=os.environ.get("TIEOUT_LLM_MODE", "live"))
    return LLM(ModelConfig(cfg.base_url, os.environ.get("TIEOUT_REPLAY_MODEL", "llama3.1:8b")), mode="replay")


def code_version() -> str:
    """A fingerprint of the code that computes a deal. Part of the cache key: the hosted app once
    kept serving results computed by the code before a fix (old lender floor, old status)."""
    import hashlib
    h = hashlib.sha256()
    for p in sorted(Path("tieout").rglob("*")):
        if p.suffix in (".py", ".html") and p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()[:12]


@st.cache_data(show_spinner=False)
def story(deal_dir: str, firm: str, version: str) -> tuple[str, dict]:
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
    track(S.session, "open_deal", target=Path(deal_dir).name)
    S.opened = deal_dir

with st.spinner("Agents at work: reading the documents and building the deal (about 20 seconds the first time)"):
    html, r = story(deal_dir, firm, code_version())
# The story scrolls inside a screen-sized frame. A 5200px frame made each scene's "one screen
# tall" 5200px, so the first scene filled the frame with its content far below and the rest were cut.
components.html(html, height=880, scrolling=True)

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
                track(S.session, "approve_email", "outreach", d["buyer_id"])
                st.rerun()
            if cols[2].button("Reject", key=f"r{i}"):
                drafts[i] = outreach.reject(d, who or "unknown", "not a fit")
                track(S.session, "reject_email", "outreach", d["buyer_id"])
                st.rerun()
    st.caption("Nothing is sent from here.")
with b:
    q = st.chat_input("“drop the ask to 11.5m”, “where does NOI come from”")
    if q:
        track(S.session, "ask", "orchestrator", text=q)
        act = orchestrator.route(q, model())
        st.write(f"**{act['tool'].replace('_', ' ')}** {act['args']} · decided by {act['by']}")
        if act["tool"] == "explain" and act["args"].get("metric") in r["cells"]:
            e = orchestrator.explain(act["args"]["metric"], r["cells"], WORK / Path(deal_dir).name / "underwriting.xlsx")
            st.code(f"{e['cell']}  {e['formula']}")
        elif act["tool"] == "set_input":
            st.info("Use the sliders in “Move it” above: every position there is a recalculated workbook.")
with c:
    st.markdown("Score short model-written texts, blind to which model wrote them. "
                "Your scores check whether the automatic grader can be trusted.")
    st.markdown("[Open the labelling page ✍️](?page=label" + ("&staff=1" if S.staff else "") + ")")