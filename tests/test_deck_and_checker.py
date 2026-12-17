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


@needs_office
def test_slide_totals_are_formulas_and_typed_ones_are_blocked(tmp_path):
    """R11 (Dec 16 2026, tester report): market rent on the rent roll slide was a typed number
    in the workbook, so the trace showed rows that nothing tied to it. Totals are now formulas,
    and the checker blocks any slide number typed into a cell that no document states."""
    import openpyxl

    from tests.test_data_build import FIXTURE
    from tieout.checker.tieout import check_typed
    from tieout.data.build import build_all
    from tieout.pipeline import run_deal

    build_all(FIXTURE[:1], tmp_path / "deals", n_errors=0)
    r = run_deal(tmp_path / "deals" / "deal_01", tmp_path / "out")
    wb_path = tmp_path / "out" / "underwriting.xlsx"
    assert not check_typed(wb_path, r["cells"], r["manifest"], r["facts"])
    sheet, cell = r["cells"]["market_monthly"].rsplit("!", 1)
    wb = openpyxl.load_workbook(wb_path)
    assert str(wb[sheet.strip("'")][cell].value).startswith("=SUM(")
    wb[sheet.strip("'")][cell].value = 123456
    wb.save(wb_path)
    items = check_typed(wb_path, r["cells"], r["manifest"], r["facts"])
    assert [i.rule for i in items] == ["typed_number"] and items[0].severity == "block"


def test_market_findings_change_the_status():
    """R12 (Dec 16 2026, tester report): a deal showed "Ready to send" while the same page said
    its DSCR was below the lender floor. Market findings were forced to info severity."""
    from tieout.checker.tieout import check_market, review_sheet

    items = check_market({"cap_rate": 0.05, "expense_ratio": 0.4, "dscr": 0.94})
    assert review_sheet(items)["status"] == "needs review"
    fine = check_market({"cap_rate": 0.05, "expense_ratio": 0.4, "dscr": 1.4})
    assert review_sheet(fine)["status"] == "ready"


@needs_office
def test_blocked_deck_is_stamped_and_its_drafts_held(tmp_path):
    """R13 (Dec 16 2026, tester report): a blocked deal's deck looked finished and its buyer
    drafts could be approved."""
    from pptx import Presentation

    from tests.test_data_build import FIXTURE
    from tieout.data.build import build_all
    from tieout.data.errors import ERROR_TYPES
    from tieout.deck.writer import DO_NOT_SEND
    from tieout.pipeline import run_deal

    idx = build_all(FIXTURE, tmp_path / "deals", n_errors=len(ERROR_TYPES))
    d = next(x for x in idx if "duplicate_unit" in x["planted_errors"])
    r = run_deal(tmp_path / "deals" / d["deal_id"], tmp_path / "out")
    assert r["review"]["status"] == "blocked"
    slides = Presentation(tmp_path / "out" / "offering_memo.pptx").slides
    texts = [sh.text_frame.text for s in slides for sh in s.shapes if sh.has_text_frame]
    assert sum(DO_NOT_SEND in t for t in texts) == len(slides)
    assert all(e["status"] == "held" for e in r["emails"])


def test_repaired_values_are_named_once_per_row():
    """R14 (Dec 16 2026, tester report): "6 values were repaired; spot-check them" did not say
    which. The flag now names each value and its page, one entry per document row."""
    from tieout.checker.tieout import check_documents
    from tieout.ledger import Citation, Fact

    pdf = Citation(kind="pdf", file="rent_roll.pdf", page=1)
    facts = [Fact(key="unit_1a_in_place_rent", value=2620, unit="usd", citation=pdf, extracted_by="ocr",
                  confidence=0.8),
             Fact(key="unit_1a_market_rent", value=2900, unit="usd", citation=pdf, extracted_by="ocr",
                  confidence=0.8),
             Fact(key="unit_count", value=1, unit="count", citation=pdf, extracted_by="ocr",
                  confidence=1.0),
             Fact(key="occupied_count", value=1, unit="count", citation=pdf, extracted_by="ocr",
                  confidence=1.0)]
    items = [i for i in check_documents(facts, {}, {"t12_months": [f"2025-{m:02d}-01" for m in range(1, 13)]})
             if i.rule == "low_confidence_reads"]
    assert len(items) == 1 and items[0].severity == "warn"
    assert items[0].message.startswith("1 values") and "unit 1A rent (rent_roll.pdf p.1)" in items[0].message
