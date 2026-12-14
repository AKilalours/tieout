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
    sales.append({**sales[0], "borough": "QN"})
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
