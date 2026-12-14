"""Regression tests for the deck writer and the checker.

R2 (Dec 14 2026): table labels were not filled, so "{cap_500bp|pct2}" would reach the client's
slide. The checker now blocks any template text left on a slide.

R1 (Dec 14 2026): the pricing slide labels typed "5.00%" by hand; the checker rightly flagged
them as untraced. The writer must now refuse typed numbers before a deck is written.
"""

import shutil

import pytest

from tieout.deck.writer import FreeDigitsError, no_free_digits, slide_specs, validate


def test_years_print_without_commas():
    """R5 (Dec 14 2026): year built went through the count format and printed as 1,931."""
    from tieout.deck.fmt import FORMATS

    assert FORMATS["year"](1931) == "1931"
    specs = slide_specs({"address": "1 A St", "borough": "BK"}, "Firm")
    assert "{year_built|year}" in " ".join(specs["property"]["lines"])


def test_placeholders_are_the_only_digits():
    assert no_free_digits("Value at {cap_500bp|pct2} cap")
    assert not no_free_digits("Value at 5.00% cap")


def test_writer_refuses_typed_numbers():
    specs = slide_specs({"address": "12 Test Street", "borough": "BK"}, "Hudson Ridge Advisors")
    validate(specs, allowed_literals=["12 Test Street"])  # the real specs pass
    specs["pricing"]["table"].append(("Value at 5.00% cap", "{value_at_500bp|usd}"))
    with pytest.raises(FreeDigitsError):
        validate(specs, allowed_literals=["12 Test Street"])


needs_office = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")),
                                  reason="LibreOffice recalculates the workbook")


@needs_office
def test_end_to_end_catches_every_planted_error(tmp_path):
    from tests.test_data_build import FIXTURE
    from tieout.data.build import build_all
    from tieout.data.errors import ERROR_TYPES
    from tieout.pipeline import run_deal

    idx = build_all(FIXTURE, tmp_path / "deals", n_errors=len(ERROR_TYPES))
    for d in idx:
        r = run_deal(tmp_path / "deals" / d["deal_id"], tmp_path / "out" / d["deal_id"])
        found = {i["rule"] for i in r["review"]["items"]}
        assert not any(i["category"] == "tie_out" for i in r["review"]["items"]), d
        for planted in d["planted_errors"]:
            expected = {"stale_month": "t12_not_consecutive",
                        "missing_units": "unit_count_mismatch"}.get(planted, planted)
            assert expected in found, (d["deal_id"], planted, found)


@needs_office
def test_stale_deck_is_caught(tmp_path):
    """Change the workbook after the deck is written: every changed number must be flagged."""
    from tests.test_data_build import FIXTURE
    from tieout.checker.tieout import check_deck
    from tieout.data.build import build_all
    from tieout.pipeline import run_deal

    build_all(FIXTURE[:1], tmp_path / "deals", n_errors=0)
    r = run_deal(tmp_path / "deals" / "deal_01", tmp_path / "out")
    values = dict(r["values"])
    values["asking_price"] = values["asking_price"] * 0.95
    items = check_deck(tmp_path / "out" / "offering_memo.pptx", values, r["manifest"],
                       exclude=["100 Test Street"])
    assert any(i.rule == "stale_number" and i.evidence["metric"] == "asking_price" for i in items)


def test_long_kpi_values_shrink_to_fit(tmp_path):
    """R10 (Dec 14 2026): "$1,143,741" wrapped onto two lines inside the NOI tile on a real deal."""
    from pptx import Presentation

    from tieout.deck.writer import write

    vals = {"units": 60.0, "occupancy": 0.95, "noi": 1143741.0, "cap_rate": 0.046, "vacant": 3.0,
            "expense_ratio": 0.35, "dscr": 0.94, "year_built": 1940.0, "res_area_sqft": 50000.0,
            "floors": 5.0, "in_place_monthly": 1.0, "market_monthly": 1.0, "occupied": 57.0, "egi": 1.0,
            "opex": 1.0, "asking_price": 24800000.0, "price_per_unit": 413333.0, "grm": 13.1,
            "value_at_500bp": 1.0, "value_at_550bp": 1.0, "cap_500bp": 0.05, "cap_550bp": 0.055}
    write(vals, {}, {"address": "225 Park Place", "borough": "BK"}, "hudson_ridge", tmp_path / "d.pptx")
    sizes = {p.text: p.font.size.pt for sl in Presentation(tmp_path / "d.pptx").slides
             for sh in sl.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs
             if p.font.size and p.text in ("$1,143,741", "60", "$24,800,000")}
    assert sizes["60"] == 28 and sizes["$1,143,741"] == 24 and sizes["$24,800,000"] == 24
