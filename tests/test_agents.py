"""Agents with a fake model: the rules that protect the client must hold whatever the model says."""

import shutil
from datetime import date

import pytest

from tieout.agents import comps, crm, narrative, orchestrator, outreach
from tieout.agents.guard import problems
from tieout.llm.client import FakeLLM

VALUES = {"noi": 651888.0, "cap_rate": 0.055, "units": 48.0, "asking_price": 11850000.0,
          "occupancy": 0.9375, "price_per_unit": 246875.0}


def test_guard():
    ok = {"noi", "cap_rate"}
    assert problems("Strong income of {noi|usd}", ok) == []
    assert "contains a typed number; use a placeholder" in problems("NOI of $651,888", ok)
    assert problems("{rent_growth|pct}", ok) == ["unknown value {rent_growth}"]
    assert problems("{noi|euro}", ok) == ["unknown format |euro"]


def test_numbers_written_as_words_are_caught():
    """R9 (Dec 14 2026): llama wrote "Eighty-nine units"; with no digit, the old guard let a
    figure reach a slide without a cell behind it."""
    ok = {"units"}
    assert problems("Eighty-nine units", ok)[0].startswith("contains a number written as a word")
    assert problems("A ten percent discount", ok)
    assert problems("{units|count} homes, well located, someone's favourite", ok) == []


def test_address_digits_are_a_name_not_a_figure():
    """R7 (Dec 14 2026): llama wrote "632 Sterling Place offers {units|count} homes" and the guard
    rejected the street number as a typed figure, penalising every model for naming the building."""
    ok = {"units"}
    assert problems("632 Sterling Place offers {units|count} homes", ok, ["632 Sterling Place"]) == []
    assert problems("632 Sterling Place offers 10 homes", ok, ["632 Sterling Place"]) == [
        "contains a typed number; use a placeholder"]
    assert problems("Offers {units} homes", ok) == ["placeholder without a format: {units}"]


def test_narrative_sends_back_typed_numbers_then_falls_back():
    calls = []

    def model(agent, msgs):
        calls.append(msgs)
        return {"lines": ["Delivers $651,888 of NOI"]}

    out = narrative.write("highlights", VALUES, {"address": "1 Test St"}, FakeLLM(model))
    assert out["by"] == "template" and len(calls) == 2
    assert "typed number" in calls[1][-1]["content"]


def test_narrative_accepts_clean_text():
    out = narrative.write("highlights", VALUES, {}, FakeLLM(
        lambda a, m: {"lines": ["Net operating income of {noi|usd}", "Priced at a {cap_rate|pct} cap"]}))
    assert out["by"] == "model" and out["lines"][0] == "Net operating income of {noi|usd}"


def test_outreach_never_sends_and_needs_a_person():
    b = crm.buyers("hudson_ridge")[0]
    deal = {"borough": "BK", "borough_name": "Brooklyn", "units": 48, "asking_price": 11850000.0,
            "address": "1 Test St"}
    d = outreach.draft(b, deal, VALUES, "Hudson Ridge Advisors", FakeLLM(
        lambda a, m: {"subject": "A {units|count}-home deal", "body": "Hi, priced at {asking_price|usd}."}))
    assert d["status"] == "awaiting approval" and d["by"] == "model"
    assert "$11,850,000" in d["body"] and "48" in d["subject"]
    with pytest.raises(ValueError):
        outreach.approve(d, "  ")
    assert outreach.approve(d, "Akila")["status"] == "approved"
    assert not hasattr(outreach, "send")


def test_outreach_rejects_invented_numbers():
    b = crm.buyers("hudson_ridge")[0]
    deal = {"borough": "BK", "borough_name": "Brooklyn", "units": 48, "asking_price": 1.0,
            "address": "1 Test St"}
    d = outreach.draft(b, deal, VALUES, "Firm", FakeLLM(
        lambda a, m: {"subject": "Hi", "body": "Rents will grow 8% a year."}))
    assert d["by"] == "template" and "typed number" in d["reason"]


def test_crm_contacts_are_unsendable():
    assert all(p["email"].endswith(".example.com") for p in crm.buyers("kestrel_vine"))


def test_comps_prefer_closer_buildings():
    sales = [{"borough": "BK", "residential_units": u, "sale_price": u * 300000,
              "sale_date": "2026-06-01", "year_built": 1930, "zip_code": z, "address": f"{u} A ST",
              "neighborhood": "PARK SLOPE"} for u, z in [(48, "11215"), (30, "11201"), (90, "11215"),
                                                          (47, "11201")]]
    sales.append({**sales[0], "borough": "QN", "sale_date": "2026-05-01"})
    got = comps.pick({"units": 48, "borough": "BK", "year_built": 1931, "zipcode": "11215"}, sales,
                     date(2026, 11, 30))
    assert [c.units for c in got][0] == 48 and all(c.units != 90 for c in got)
    assert comps.summary(got)["median_price_per_unit"] == 300000


def test_router_rules_first_and_refuses_unsafe():
    assert orchestrator.route("drop the ask to 11.5m", None)["args"] == {"name": "asking_price",
                                                                         "value": 11500000.0}
    assert orchestrator.route("use 60% ltv", None)["args"]["value"] == pytest.approx(0.60)
    r = orchestrator.route("please change the unit count to 50",
                           FakeLLM(lambda a, m: {"tool": "set_input", "args": {"name": "units"}}))
    assert r["tool"] == "none" and r["by"] == "model, refused"


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="needs LibreOffice")
def test_changing_the_ask_touches_only_pricing(tmp_path):
    from tests.test_data_build import FIXTURE
    from tieout.data.build import build_all
    from tieout.pipeline import run_deal

    build_all(FIXTURE[:1], tmp_path / "deals", n_errors=0)
    r = run_deal(tmp_path / "deals" / "deal_01", tmp_path / "out", with_emails=False)
    g = orchestrator.dependency_graph(tmp_path / "out" / "underwriting.xlsx")
    hit = orchestrator.impact(g, r["cells"], r["manifest"], "asking_price")
    assert {"cap_rate", "price_per_unit", "grm", "dscr"} <= set(hit["metrics"])
    assert "noi" not in hit["metrics"] and "occupancy" not in hit["metrics"]
    assert hit["untouched_slides"]


def test_friction_detector_on_simulated_sessions():
    from evals.friction_sim import run

    for held_out in (False, True):
        r = run(n=200, held_out=held_out)
        assert r["precision"] >= 0.9 and r["recall"] >= 0.9, r


def test_praise_is_not_a_complaint():
    """R4 (Dec 14 2026): 'why didn't we have this' and 'Off to send' were read as complaints."""
    from tieout.friction import _negative

    assert not _negative("Love it, why didn't we have this before")
    assert not _negative("Off to send this to the seller, thanks")
    assert _negative("the numbers are off again")


def test_judge_agreement_math():
    from evals.judge import quadratic_kappa

    assert quadratic_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0
    assert quadratic_kappa([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) < 0


def test_record_mode_resumes_from_saved_answers(tmp_path, monkeypatch):
    """R8 (Dec 14 2026): a recording run died after 16 answers; rerunning must not redo them."""
    import tieout.llm.client as c

    monkeypatch.setattr(c, "RECORDINGS", tmp_path)
    llm = c.LLM(c.ModelConfig("http://127.0.0.1:9", "m"), mode="record")
    msgs = [{"role": "user", "content": "hi"}]
    rec = tmp_path / "m" / f"{llm._key(msgs, False)}.json"
    rec.parent.mkdir(parents=True)
    rec.write_text('{"content": "saved", "usage": {}, "seconds": 1.0}')
    assert llm.chat("x", msgs) == "saved"  # the dead endpoint is never called
    with pytest.raises(c.LLMError):
        llm.chat("x", [{"role": "user", "content": "new"}])  # missing: really calls, and fails


def test_prompt_v2_never_shows_a_figure():
    """The cause of 0/32 in v1: the prompt held the very figures the model was told not to type."""
    import json as _json
    import re as _re

    seen = []
    vals = {**VALUES, "year_built": 1931.0, "expense_ratio": 0.4}
    narrative.write("highlights", vals, {"address": "1 A St"},
                    FakeLLM(lambda a, m: seen.append(m) or {"lines": ["{units|count} homes"]}))
    payload = _json.loads(seen[0][1]["content"])
    assert not _re.search(r"\d", _json.dumps(payload["how it looks"]))
    assert all(_re.fullmatch(r"\{[a-z_]+\|[a-z0-9]+\}", t) for t in payload["tokens"].values())


def test_echoing_a_given_buyer_fact_is_allowed():
    note = "bought a 24-unit walk-up last spring"
    ok = {"units"}
    assert problems("Since you bought a 24-unit walk-up, {units|count} homes may fit", ok, [note]) == []
    assert problems("Rents grow 24 percent", {"units"}, [note])  # the word still counts as a figure


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="needs LibreOffice")
def test_recorded_model_answers_replay_exactly(tmp_path):
    """The committed recordings must reproduce model-written copy on any machine, with no model."""
    from pathlib import Path

    from tieout.llm import LLM, ModelConfig
    from tieout.pipeline import run_deal

    rec = Path("evals/recordings/llama3.1_8b")
    if not rec.exists() or not Path("data/deals/deal_01").exists():
        pytest.skip("recordings or deals not present")
    llm = LLM(ModelConfig("http://localhost:11434/v1", "llama3.1:8b"), mode="replay")
    r = run_deal(Path("data/deals/deal_01"), tmp_path, llm=llm, with_emails=False)
    lines = r["run"]["narrative"]["highlights"]
    assert lines and all("{" in x or not any(c.isdigit() for c in x) for x in lines)
    assert llm.usage()["calls"] >= 1 and all(c.replayed for c in llm.trace)


def test_comps_leave_out_non_market_and_portfolio_sales():
    """Testers saw a comps median no broker would quote: $81K a home in Brooklyn. Causes were
    sales far from market (transfers) and one portfolio price recorded on several lots."""
    def s(u, price, d="2026-06-01", addr="1 A ST"):
        return {"borough": "BK", "residential_units": u, "sale_price": price, "sale_date": d,
                "year_built": 1930, "zip_code": "11215", "address": addr, "neighborhood": "PARK SLOPE",
                "price_per_unit": price / u}
    sales = [s(40, 40 * 300000, addr=f"{i} B ST", d=f"2026-0{i}-02") for i in range(1, 8)]
    sales += [s(40, 40 * 20000, addr="9 LOW ST"),                     # far below market
              s(40, 40 * 2000000, addr="9 HIGH ST"),                  # far above
              s(40, 9999999, addr="7 P ST", d="2026-07-07"), s(41, 9999999, addr="8 P ST", d="2026-07-07")]
    got = {c.address for c in comps.pick({"units": 40, "borough": "BK", "zipcode": "11215"}, sales,
                                          date(2026, 11, 30), k=20)}
    assert not got & {"9 Low St", "9 High St", "7 P St", "8 P St"}


def test_comp_addresses_read_like_addresses():
    assert comps.clean_address("1201 OCEAN PARKWAY, 56") == "1201 Ocean Parkway"
    assert comps.clean_address("529 EAST 22ND STREET") == "529 East 22nd Street"


def test_blocked_deal_drafts_cannot_be_approved():
    """A tester approved a buyer email for a deal the checker had blocked."""
    d = {"status": "awaiting approval", "buyer": "x"}
    held = outreach.hold(d, "deal is blocked by the checker")
    with pytest.raises(ValueError, match="blocked"):
        outreach.approve(held, "Akila")
    assert outreach.approve(d, "Akila")["status"] == "approved"
