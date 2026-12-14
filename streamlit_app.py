"""TieOut app: a deal pack in, a tied-out workbook, deck and buyer emails out.

Seven guided steps. Every screen shows what happened instead of describing it.
"""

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
from tieout.app.style import CSS, rail
from tieout.data.firms import FIRMS
from tieout.deck.fmt import FORMATS
from tieout.friction import detect, report
from tieout.llm import LLM, ModelConfig
from tieout.pipeline import BORO, run_deal

st.set_page_config(page_title="TieOut", page_icon="📐", layout="wide", initial_sidebar_state="collapsed")
st.markdown(CSS, unsafe_allow_html=True)

DEALS = Path(os.environ.get("TIEOUT_DEALS", "data/deals"))
WORK = Path(os.environ.get("TIEOUT_WORK", "out/app"))
UPLOADS = WORK / "uploads"
try:  # hosted secrets become env settings; locally there are none
    for k, v in st.secrets.items():
        os.environ.setdefault(k, str(v))
except Exception:
    pass


def model() -> LLM:
    """A live model if one is configured; otherwise the recorded answers of the best measured model,
    which cover the sample deals exactly. Anything not recorded falls back to the template."""
    cfg = ModelConfig.from_env()
    if os.environ.get("LLM_MODEL") and (os.environ.get("LLM_API_KEY") or "localhost" in cfg.base_url):
        return LLM(cfg, mode=os.environ.get("TIEOUT_LLM_MODE", "live"))
    return LLM(ModelConfig(cfg.base_url, os.environ.get("TIEOUT_REPLAY_MODEL", "llama3.1:8b")), mode="replay")


S = st.session_state
S.setdefault("step", 0)
S.setdefault("session", events.new_session())
S.setdefault("overrides", {})


def go(step: int):
    S.step = step
    events.log(S.session, "step_view", target=str(step))


def nxt(label: str, step: int, hint: str):
    st.markdown(f'<div class="next">Next: <b>{label}</b> · {hint}</div>', unsafe_allow_html=True)
    st.button(f"{label} →", on_click=go, args=(step,), type="primary", key=f"next{step}")


def fmt(metric: str, v) -> str:
    if v is None:
        return "–"
    kind = ("pct" if metric in ("cap_rate", "occupancy", "expense_ratio", "debt_yield", "ltv", "rate",
                                "ask_vs_comps") else "mult" if metric in ("dscr", "grm")
            else "count" if metric in ("units", "occupied", "vacant", "amort_years") else "usd")
    return FORMATS[kind](v)


def page(r, sections: str, height: int):
    key = (S.run_key, "view")
    if S.get("view_key") != key:
        S.view_data = view.build(r, Path(S.deal_dir), WORK / Path(S.deal_dir).name)
        S.view_key = key
    components.html(view.page(S.view_data, sections), height=height, scrolling=True)


def run_current(deal_dir: Path, firm: str):
    key = (str(deal_dir), firm, json.dumps(S.overrides, sort_keys=True))
    if S.get("run_key") != key:
        with st.spinner("Agents at work"):
            prev = S.get("result")
            narr = prev["run"]["narrative"] if prev and S.get("run_deal") == str(deal_dir) else None
            S.result = run_deal(deal_dir, WORK / deal_dir.name, firm=firm, llm=model(),
                                overrides=S.overrides, narrative_cache=narr)
            S.prev_values = prev["values"] if prev and S.get("run_deal") == str(deal_dir) else None
            S.run_key, S.run_deal = key, str(deal_dir)
    return S.result


# ---------------------------------------------------------------- header
st.markdown('<div class="hero"><div><div class="tag">Deal pack in · deal materials out</div>'
            '<h1>TieOut</h1></div><div style="text-align:right;font-size:13px;opacity:.8">'
            'Every number traced to its source<br>Nothing leaves without your approval</div></div>',
            unsafe_allow_html=True)
st.markdown(rail(S.step), unsafe_allow_html=True)

# ---------------------------------------------------------------- 1 Deal
if S.step == 0:
    left, right = st.columns([1.1, 1])
    with left:
        st.markdown('<div class="lbl">Try a deal</div>', unsafe_allow_html=True)
        index = json.loads((DEALS / "index.json").read_text()) if (DEALS / "index.json").exists() else []
        if index:
            names = {f"{d['address']} · {BORO[d['borough']]} · {d['units']} homes · {d['layout'].replace('_', ' ')}":
                     d for d in index}
            pick = st.selectbox("Deal", list(names), label_visibility="collapsed")
            d = names[pick]
            c = st.columns(3)
            c[0].markdown(f'<div class="card"><div class="lbl">Homes</div><div class="big">{d["units"]}</div></div>',
                          unsafe_allow_html=True)
            c[1].markdown(f'<div class="card"><div class="lbl">Borough</div><div class="big">{d["borough"]}</div></div>',
                          unsafe_allow_html=True)
            c[2].markdown(f'<div class="card"><div class="lbl">Format</div><div style="font-weight:700;margin-top:8px">'
                          f'{d["layout"].replace("_", " ")}</div></div>', unsafe_allow_html=True)
            S.deal_dir = DEALS / d["deal_id"]
        else:
            st.info("No sample deals built yet. Upload your own on the right.")
    with right:
        st.markdown('<div class="lbl">Or bring your own</div>', unsafe_allow_html=True)
        with st.form("upload"):
            rr = st.file_uploader("Rent roll (Excel or PDF)", type=["xlsx", "pdf"])
            t12 = st.file_uploader("Operating statement, trailing 12 months (Excel or PDF)", type=["xlsx", "pdf"])
            mail = st.text_area("Seller email (paste)", height=90)
            a, b, c = st.columns([2, 1, 1])
            addr = a.text_input("Address")
            boro = b.selectbox("Borough", list(BORO))
            units = c.number_input("Homes", 1, 2000, 24)
            if st.form_submit_button("Use my deal") and rr and t12 and addr:
                prop = {"source": "entered by user", "bbl": "", "address": addr, "borough": boro,
                        "units": int(units), "year_built": 0, "res_area_sqft": 0, "floors": 0}
                S.deal_dir = helpers.save_upload(UPLOADS, rr, t12, mail, prop, list(FIRMS)[0])
                S.overrides = {}
    st.markdown('<div class="lbl" style="margin-top:8px">Whose template?</div>', unsafe_allow_html=True)
    fc = st.columns(len(FIRMS))
    for i, f in enumerate(FIRMS.values()):
        col = f["colors"]
        fc[i].markdown(f'<div class="card" style="border-top:8px solid #{col["primary"]}">'
                       f'<b>{f["name"]}</b><br><span class="chip" style="background:#{col["accent"]}33">'
                       f'{f["font"]}</span><span class="chip info">{len(f["slides"])} slides</span></div>',
                       unsafe_allow_html=True)
    S.firm = st.radio("Firm", list(FIRMS), format_func=lambda k: FIRMS[k]["name"], horizontal=True,
                      label_visibility="collapsed")
    if S.get("deal_dir"):
        events.log(S.session, "open_deal", target=Path(S.deal_dir).name)
        nxt("Run the agents", 1, "watch each agent do its part")

# ---------------------------------------------------------------- 2 Agents
elif S.step == 1:
    r = run_current(Path(S.deal_dir), S.firm)
    page(r, "today,relay,flow", 1180)
    u = r["run"]["llm"]
    c = st.columns(4)
    c[0].metric("Total seconds", f"{sum(s['seconds'] for s in r['run']['steps']):.1f}")
    c[1].metric("Model calls", u["calls"])
    c[2].metric("Tokens", f"{u['prompt_tokens'] + u['completion_tokens']:,}")
    c[3].metric("Cost", f"${u['usd']:.4f}")
    m = model()
    wrote = [k for k, v in r["run"]["narrative"].items() if v]
    st.caption(("Slide wording written by " + m.config.model + (" (recorded answers)" if m.mode == "replay" else "")
                + ": " + ", ".join(wrote)) if wrote else "Slide wording from the firm template.")
    nxt("See the review", 2, "what needs a person, and why")

# ---------------------------------------------------------------- 3 Review
elif S.step == 2:
    r = run_current(Path(S.deal_dir), S.firm)
    page(r, "review", 520)
    items = r["review"]["items"]
    st.markdown('<div class="lbl">Was each flag useful? Your answer trains the checker.</div>',
                unsafe_allow_html=True)
    tabs = st.tabs([f"Errors ({sum(i['category'] in ('tie_out', 'consistency') for i in items)})",
                    f"Look at ({sum(i['category'] == 'review' for i in items)})",
                    f"Market ({sum(i['category'] == 'market' for i in items)})", "Every fact"])
    groups = [("tie_out", "consistency"), ("review",), ("market",)]
    for t, cats in zip(tabs[:3], groups, strict=True):
        with t:
            shown = [i for i in items if i["category"] in cats]
            if not shown:
                st.markdown('<span class="chip ok">Nothing here</span>', unsafe_allow_html=True)
            for n, i in enumerate(shown):
                st.markdown(f'<div class="card flag {i["severity"]}"><span class="chip {i["severity"]}">'
                            f'{i["severity"]}</span><span class="chip info">{i["rule"].replace("_", " ")}</span>'
                            f'<div style="font-size:16px;font-weight:600;margin-top:6px">{i["message"]}</div></div>',
                            unsafe_allow_html=True)
                a, b, _ = st.columns([1, 1, 6])
                if a.button("👍", key=f"up{cats}{n}"):
                    events.log(S.session, "thumbs_up", "checker", i["rule"])
                if b.button("👎", key=f"dn{cats}{n}"):
                    events.log(S.session, "thumbs_down", "checker", i["rule"])
    with tabs[3]:
        q = st.text_input("Find a fact", placeholder="noi, unit_3a, asking")
        for fct in [x for x in r["facts"] if q.lower() in x.key][:60]:
            c = fct.citation.model_dump()
            st.markdown(f'<span class="chip {"model" if "model" in fct.extracted_by else "rules"}">'
                        f'{fct.extracted_by.split(":")[0]}</span> <b>{fct.key}</b> = {fct.value} · '
                        f'<span style="color:#5B6B7A">{helpers.evidence(Path(S.deal_dir), c)}</span>',
                        unsafe_allow_html=True)
    nxt("Open the deck", 3, "every number on it is clickable to its cell")

# ---------------------------------------------------------------- 4 Deck
elif S.step == 3:
    r = run_current(Path(S.deal_dir), S.firm)
    out = WORK / Path(S.deal_dir).name
    page(r, "trace", 760)
    st.markdown('<div class="lbl">The real slides</div>', unsafe_allow_html=True)
    imgs = st.cache_data(lambda h: helpers.slide_images(out / "offering_memo.pptx"))(
        helpers.file_hash(out / "offering_memo.pptx"))
    n = len(imgs) or len({m["slide"] for m in r["manifest"]})
    k = st.slider("Slide", 1, max(n, 1), 1, label_visibility="collapsed")
    left, right = st.columns([1.7, 1])
    with left:
        if imgs:
            st.image(imgs[k - 1], width="stretch")
    with right:
        st.markdown('<div class="lbl">Every number on this slide</div>', unsafe_allow_html=True)
        for m in [m for m in r["manifest"] if m["slide"] == k]:
            with st.expander(f"{m['text']}  ·  {m['metric'].replace('_', ' ')}"):
                if m["cell"] != "public_record":
                    e = orchestrator.explain(m["metric"], r["cells"], out / "underwriting.xlsx")
                    st.code(f"{e['cell']}\n{e['formula']}", language="text")
                else:
                    st.caption("From the city's building record")
    c = st.columns(3)
    c[0].download_button("⬇ Deck (.pptx)", (out / "offering_memo.pptx").read_bytes(), "offering_memo.pptx",
                         on_click=lambda: events.log(S.session, "download_pptx"))
    c[1].download_button("⬇ Workbook (.xlsx)", (out / "underwriting.xlsx").read_bytes(), "underwriting.xlsx",
                         on_click=lambda: events.log(S.session, "download_xlsx"))
    c[2].download_button("⬇ Review sheet", (out / "review_sheet.json").read_bytes(), "review_sheet.json")
    nxt("Adjust the deal", 4, "change the ask and see exactly what moves")

# ---------------------------------------------------------------- 5 Adjust
elif S.step == 4:
    r = run_current(Path(S.deal_dir), S.firm)
    out = WORK / Path(S.deal_dir).name
    v = r["values"]
    page(r, "ripple", 560)
    left, right = st.columns([1, 1.2])
    with left:
        ask = st.slider("Asking price", int(v["asking_price"] * 0.8), int(v["asking_price"] * 1.2),
                        int(v["asking_price"]), step=50_000, format="$%d")
        ltv = st.slider("Loan to value", 0.40, 0.80, float(v["ltv"]), 0.05)
        rate = st.slider("Interest rate", 0.04, 0.09, float(v["rate"]), 0.0025, format="%.4f")
        graph = orchestrator.dependency_graph(out / "underwriting.xlsx")
        changed = {k for k, new in (("asking_price", ask), ("ltv", ltv), ("rate", rate))
                   if abs(new - v[k]) > 1e-9}
        hit = set()
        for k in changed:
            hit |= set(orchestrator.impact(graph, r["cells"], r["manifest"], k)["slides"])
        if changed:
            st.markdown(f'<div class="card">Will change <b>{len(hit)}</b> slides: '
                        + "".join(f'<span class="chip warn">slide {s}</span>' for s in sorted(hit))
                        + "<br>Everything else stays as it is.</div>", unsafe_allow_html=True)
            if st.button("Apply", type="primary"):
                S.overrides = {**S.overrides, "asking_price": ask, "ltv": ltv, "rate": rate}
                for k in changed:
                    events.log(S.session, "change_input", "orchestrator", k)
                st.rerun()
        ask_box = st.chat_input("Ask or change something: “drop the ask to 11.5m”, “where does NOI come from”")
        if ask_box:
            events.log(S.session, "ask", "orchestrator", text=ask_box)
            act = orchestrator.route(ask_box, model())
            st.markdown(f'<span class="chip {"model" if "model" in act["by"] else "rules"}">{act["by"]}</span> '
                        f'<b>{act["tool"].replace("_", " ")}</b> {act["args"]}', unsafe_allow_html=True)
            if act["tool"] == "set_input" and act["args"].get("value"):
                S.overrides = {**S.overrides, act["args"]["name"]: act["args"]["value"]}
                st.rerun()
            elif act["tool"] == "explain" and act["args"].get("metric") in r["cells"]:
                e = orchestrator.explain(act["args"]["metric"], r["cells"], out / "underwriting.xlsx")
                st.code(f"{e['cell']}  {e['formula']}", language="text")
            elif act["tool"] == "draft_emails":
                go(5)
                st.rerun()
            else:
                st.caption(act["args"].get("reason", ""))
    with right:
        prev = S.get("prev_values") or {}
        for metric in ("asking_price", "cap_rate", "price_per_unit", "grm", "annual_debt_service", "dscr",
                       "debt_yield", "noi"):
            before, now = prev.get(metric), v.get(metric)
            moved = before is not None and now is not None and abs(before - now) > 1e-9
            arrow = ""
            if moved:
                arrow = (f' <span class="{"diff-up" if now > before else "diff-down"}">'
                         f'{"▲" if now > before else "▼"} from {fmt(metric, before)}</span>')
            st.markdown(f'<div class="card" style="padding:10px 16px"><span class="lbl">'
                        f'{metric.replace("_", " ")}</span><div style="font-size:22px;font-weight:800">'
                        f'{fmt(metric, now)}{arrow}</div></div>', unsafe_allow_html=True)
    nxt("Reach buyers", 5, "drafts wait for your approval")

# ---------------------------------------------------------------- 6 Buyers
elif S.step == 5:
    r = run_current(Path(S.deal_dir), S.firm)
    S.setdefault("emails", {})
    drafts = S.emails.setdefault(S.run_key[0], r["emails"])
    st.markdown(f'<span class="chip ok">{sum(d["status"] == "approved" for d in drafts)} approved</span>'
                f'<span class="chip warn">{sum(d["status"] == "awaiting approval" for d in drafts)} waiting</span>'
                f'<span class="chip info">nothing is sent from here</span>', unsafe_allow_html=True)
    who = st.text_input("Your name (needed to approve)")
    for i, d in enumerate(drafts):
        with st.container():
            st.markdown(f'<div class="card"><b>{d["buyer"]}</b> · {d["company"]} '
                        f'<span class="chip {d["by"] if d["by"] == "model" else "rules"}">'
                        f'{"written for them" if d["by"] == "model" else "template"}</span>'
                        f'<span class="chip {"ok" if d["status"] == "approved" else "warn" if d["status"] != "rejected" else "block"}">'
                        f'{d["status"]}</span><div style="font-weight:700;margin-top:8px">{d["subject"]}</div>'
                        f'<div style="white-space:pre-wrap;color:#333;margin-top:6px">{d["body"]}</div></div>',
                        unsafe_allow_html=True)
            a, b, _ = st.columns([1, 1, 5])
            if d["status"] == "awaiting approval":
                if a.button("Approve", key=f"ap{i}", disabled=not who.strip()):
                    drafts[i] = outreach.approve(d, who)
                    events.log(S.session, "approve_email", "outreach", d["buyer_id"])
                    st.rerun()
                if b.button("Reject", key=f"rj{i}"):
                    drafts[i] = outreach.reject(d, who or "unknown", "not a fit")
                    events.log(S.session, "reject_email", "outreach", d["buyer_id"])
                    st.rerun()
    nxt("Quality lab", 6, "how well every agent is doing, measured")

# ---------------------------------------------------------------- 7 Quality
elif S.step == 6:
    res = Path("evals/results/latest.json")
    latest = json.loads(res.read_text()) if res.exists() else {}
    if "deals" in latest:
        c = st.columns(4)
        c[0].markdown(f'<div class="card"><div class="lbl">Fields read right</div><div class="big">'
                      f'{latest["extraction_accuracy_all"]:.1%}</div></div>', unsafe_allow_html=True)
        c[1].markdown(f'<div class="card"><div class="lbl">Workbook math</div><div class="big">'
                      f'{latest["math_correct"]}/{latest["math_checks"]}</div></div>', unsafe_allow_html=True)
        c[2].markdown(f'<div class="card"><div class="lbl">Decks fully traced</div><div class="big">'
                      f'{latest["decks_tie_out_clean"]}/{latest["deals"]}</div></div>', unsafe_allow_html=True)
        c[3].markdown(f'<div class="card"><div class="lbl">Planted errors caught</div><div class="big">'
                      f'{latest["planted_caught"]}/{latest["planted_errors"]}</div>'
                      f'<span class="chip info">{latest["false_alarms"]} false alarms</span></div>',
                      unsafe_allow_html=True)
        st.bar_chart({k.replace("_", " "): v for k, v in latest["extraction_accuracy"].items()}, height=220)
    else:
        st.info("Run `python -m evals.run` to fill this page.")
    models_res = Path("evals/results/models.json")
    if models_res.exists():
        st.markdown('<div class="lbl">Model comparison</div>', unsafe_allow_html=True)
        st.dataframe(json.loads(models_res.read_text())["rows"], width="stretch")
    ev = events.read()
    found = detect(ev)
    rep = report(found, len({e["session"] for e in ev}))
    st.markdown('<div class="lbl">Where users struggle (live usage)</div>', unsafe_allow_html=True)
    c = st.columns(3)
    c[0].metric("Sessions", rep["sessions"])
    c[1].metric("With friction", rep["sessions_with_friction"])
    c[2].metric("Agent to fix first", rep["top_agents"][0][0] if rep["top_agents"] else "–")
    with st.expander("Label deck copy (trains trust in the judge)"):
        cal = calibration()
        st.caption(cal.get("status", f"{cal['labels']} labels"))
        r = S.get("result")
        if r and r["run"]["narrative"].get("highlights"):
            st.write(r["run"]["narrative"]["highlights"])
            scores = {c: st.select_slider(c, [1, 2, 3, 4, 5], 3, key=f"lab{c}") for c in RUBRICS["deck_copy"]}
            if st.button("Save my labels"):
                p = Path("evals/labels") / f"{S.session}.json"
                p.parent.mkdir(parents=True, exist_ok=True)
                rows = json.loads(p.read_text()) if p.exists() else []
                rows += [{"kind": "deck_copy", "criterion": c, "human": s, "judge": None,
                          "text": r["run"]["narrative"]["highlights"]} for c, s in scores.items()]
                p.write_text(json.dumps(rows, indent=2))
                st.success("Saved")
        else:
            st.caption("Run a deal with a model connected to get copy to label.")
    st.button("Start another deal", on_click=go, args=(0,))
