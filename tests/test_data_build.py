"""The generator must be deterministic and every answer key must agree with its documents."""

import json
from decimal import Decimal

import openpyxl
import pdfplumber
import pytest
from openpyxl.utils.cell import coordinate_from_string

from tieout.data.build import build_all
from tieout.data.deal import Building
from tieout.data.errors import ERROR_TYPES

# Test-only buildings. Real ones come from PLUTO via data/public/buildings.csv.
FIXTURE = [Building(bbl=f"30000{i}", borough=b, address=f"{100 + i} Test Street",
                    zipcode="11201", bldgclass="C1", units=u, res_area_sqft=u * 800,
                    year_built=y, floors=5)
           for i, (b, u, y) in enumerate([("BK", 24, 1931), ("MN", 40, 1962), ("QN", 18, 1985),
                                          ("BX", 60, 1927), ("SI", 12, 2004), ("BK", 32, 1955),
                                          ("MN", 20, 1910), ("QN", 48, 1968), ("BX", 16, 1999),
                                          ("BK", 30, 1940)])]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("deals")
    return root, build_all(FIXTURE, root, n_errors=len(ERROR_TYPES))


def test_every_layout_and_error_type_appears(built):
    _, idx = built
    assert {d["layout"] for d in idx} >= {"clean", "renamed_columns", "merged_headers_subtotals",
                                          "extra_tabs_offset", "text_pdf", "scanned_pdf"}
    assert sum(bool(d["planted_errors"]) for d in idx) == len(ERROR_TYPES)


def test_deterministic(built, tmp_path):
    _, idx = built
    assert build_all(FIXTURE, tmp_path, n_errors=len(ERROR_TYPES)) == idx


def test_answer_key_matches_xlsx(built):
    root, idx = built
    for d in idx:
        key = json.loads((root / d["deal_id"] / "answer_key.json").read_text())
        w = key["where"]["t12"]
        if not w["file"].endswith(".xlsx"):
            continue
        ws = openpyxl.load_workbook(root / d["deal_id"] / w["file"])[w["sheet"]]
        _, row = coordinate_from_string(w["total_cells"]["Real Estate Taxes"])
        monthly = [ws.cell(row, c).value for c in range(2, 14)]
        assert sum(monthly) == key["documented"]["t12_lines"]["Real Estate Taxes"]


def test_noi_identity(built):
    root, idx = built
    for d in idx:
        k = json.loads((root / d["deal_id"] / "answer_key.json").read_text())["documented"]
        assert k["t12_noi"] == k["t12_egi"] - k["t12_total_opex"]
        assert k["occupied_count"] + k["vacant_count"] == k["unit_count"]


def test_text_pdf_is_readable(built):
    root, idx = built
    d = next(d for d in idx if d["layout"] == "text_pdf")
    with pdfplumber.open(root / d["deal_id"] / "rent_roll.pdf") as pdf:
        text = "".join(p.extract_text() or "" for p in pdf.pages)
    assert "Market Rent" in text


def test_planted_errors_show_in_documents(built):
    root, idx = built
    for d in idx:
        k = json.loads((root / d["deal_id"] / "answer_key.json").read_text())
        for e in k["planted_errors"]:
            doc = k["documented"]
            if e["type"] == "missing_units":
                assert doc["unit_count"] == k["building_record"]["units"] - 2
            if e["type"] == "email_occupancy_mismatch":
                assert Decimal(doc["stated_occupancy"]) == 1 and doc["vacant_count"] > 0


def test_answer_key_records_what_the_email_says(built):
    """R3 (Dec 14 2026): the key stored exact occupancy (0.9583) while the email says 96%."""
    root, idx = built
    for d in idx:
        k = json.loads((root / d["deal_id"] / "answer_key.json").read_text())["documented"]
        body = (root / d["deal_id"] / "thread.eml").read_text()
        occ = Decimal(k["stated_occupancy"])
        assert ("fully occupied" in body) if occ == 1 else (f"{occ * 100:.0f}%" in body)


def test_rent_stabilized_list_is_read_by_block_and_lot(tmp_path):
    """Tester report (Dec 16 2026): nothing said whether a prewar Brooklyn walk-up is rent
    stabilized. The state's building list is parsed by block and lot, and a building missing
    from it is "not on the list", never "free market"."""
    from tieout.data import regulation as R

    text = ("List of Bronx Buildings Containing Stabilized Units\n"
            "10451 342 E 146TH ST    BRONX 60 MULTIPLE DWELLING A   2326 26\n"
            "10451 345 E 146TH ST    BRONX 60 MULTIPLE DWELLING A 421-A (1-15)  2329 93\n")
    rows = R.parse_lines(text, "2")
    assert [r["bbl"] for r in rows] == ["2023260026", "2023290093"]
    p = tmp_path / "rs.csv"
    p.write_text("bbl,zip,line\n2023260026,10451,x\n")
    assert R.status("2023260026", p) == "stabilized"
    assert R.status("2099990001", p) == "not on the list"
    assert R.status("2023260026", tmp_path / "missing.csv") == "unknown"
