"""Underwriter: cited facts in, the firm's workbook out, every derived number a live formula.

The returned cell map says where each metric lives. The deck writer may only show a number
by naming its cell, which is what makes the tie-out check possible.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from tieout.data.firms import FIRMS
from tieout.intake.vocab import INCOME_LINES
from tieout.ledger import Fact

# Financing inputs are assumptions, shown as blue inputs a broker can change.
ASSUMPTIONS = {"ltv": Decimal("0.65"), "rate": Decimal("0.065"), "amort_years": 30}
SENSITIVITY_CAPS = [Decimal("0.0450") + Decimal("0.0025") * i for i in range(9)]
T12_ORDER = ["Gross Potential Rent", "Vacancy Loss", "Credit Loss", "Other Income",
             "Real Estate Taxes", "Insurance", "Utilities", "Repairs and Maintenance", "Payroll",
             "Other", "Management Fee"]
INPUT = Font(color="0000FF")


def _key(label: str) -> str:
    return "t12_" + label.lower().replace(" and ", "_").replace(" ", "_")


def _ref(sheet: str, cell: str) -> str:
    return f"'{sheet}'!{cell}"


def build(facts: list[Fact], firm: str, address: str, path: Path, comps: list | None = None,
          overrides: dict | None = None) -> dict[str, str]:
    """overrides: broker-changed inputs (asking_price, ltv, rate, amort_years)."""
    f = {x.key: x for x in facts}
    ov = overrides or {}
    tabs = FIRMS[firm]["workbook_tabs"]
    summary, rr_t, t12_t, pf_t, sens_t = tabs
    color = FIRMS[firm]["colors"]["primary"]
    head = PatternFill("solid", fgColor=color)
    wb = Workbook()
    wb.active.title = summary
    for t in tabs[1:]:
        wb.create_sheet(t)
    cells: dict[str, str] = {}

    def header(ws, row, labels):
        for c, h in enumerate(labels, 1):
            x = ws.cell(row, c, h)
            x.font, x.fill = Font(bold=True, color="FFFFFF"), head

    # Rent roll tab: one row per unit, values typed from the documents.
    ws = wb[rr_t]
    header(ws, 1, ["Unit", "Status", "In-place rent", "Market rent", "Source"])
    # Rows in document order; a unit's market rent fact follows its in-place rent fact, so a
    # duplicated unit keeps each row's own market rent.
    pairs: list[list] = []
    for x in facts:
        if x.key.startswith("unit_") and x.key.endswith("_in_place_rent"):
            pairs.append([x, None])
        elif (x.key.startswith("unit_") and x.key.endswith("_market_rent") and pairs
              and pairs[-1][1] is None and pairs[-1][0].key[:-len("_in_place_rent")]
              == x.key[:-len("_market_rent")]):
            pairs[-1][1] = x
    units = [p[0] for p in pairs]
    for i, (u, mk) in enumerate(pairs, 2):
        label = u.key[len("unit_"):-len("_in_place_rent")].upper()
        ws.cell(i, 1, label)
        ws.cell(i, 2, "Occupied" if u.value > 0 else "Vacant")
        ws.cell(i, 3, int(u.value)).font = INPUT
        if mk is not None:
            ws.cell(i, 4, int(mk.value)).font = INPUT
        c = u.citation
        ws.cell(i, 5, f"{c.file} {c.sheet or ''}{('!' + c.cell) if c.cell else ''}"
                      f"{(' p.' + str(c.page)) if c.page else ''}".strip())
    last = len(units) + 1
    s = last + 2
    rows = {"units": f"=COUNTA(A2:A{last})", "occupied": f'=COUNTIF(B2:B{last},"Occupied")',
            "vacant": f'=COUNTIF(B2:B{last},"Vacant")', "in_place_monthly": f"=SUM(C2:C{last})",
            "occupancy": f"=B{s + 1}/B{s}"}
    labels = {"units": "Units", "occupied": "Occupied", "vacant": "Vacant",
              "in_place_monthly": "In-place rent (monthly)", "occupancy": "Occupancy"}
    for j, (k, formula) in enumerate(rows.items()):
        ws.cell(s + j, 1, labels[k]).font = Font(bold=True)
        ws.cell(s + j, 2, formula)
        cells[k] = _ref(rr_t, f"B{s + j}")
    ws.cell(s + 5, 1, "Market rent (monthly, as documented)").font = Font(bold=True)
    ws.cell(s + 5, 2, f"=SUM(D2:D{last})")
    cells["market_monthly"] = _ref(rr_t, f"B{s + 5}")

    # T-12 tab: annual totals as documented, with the source of each.
    ws = wb[t12_t]
    header(ws, 1, ["Line item", "Trailing 12 months", "Source"])
    r, inc_rows, exp_rows = 2, [], []
    for label in T12_ORDER:
        x = f.get(_key(label))
        if x is None:
            continue
        ws.cell(r, 1, label)
        ws.cell(r, 2, int(x.value)).font = INPUT
        c = x.citation
        page = f" p.{c.page}" if c.page else ""
        ws.cell(r, 3, f"{c.file} {c.cell or ''}{page}")
        (inc_rows if label in INCOME_LINES else exp_rows).append(r)
        if label == "Gross Potential Rent":
            cells["gpr"] = _ref(t12_t, f"B{r}")
        r += 1
    for k, lab, formula in [
        ("egi", "Effective gross income", "=" + "+".join(f"B{i}" for i in inc_rows)),
        ("opex", "Total operating expenses", "=" + "+".join(f"B{i}" for i in exp_rows)),
    ]:
        ws.cell(r, 1, lab).font = Font(bold=True)
        ws.cell(r, 2, formula)
        cells[k] = _ref(t12_t, f"B{r}")
        r += 1
    ws.cell(r, 1, "Net operating income").font = Font(bold=True)
    ws.cell(r, 2, f"=B{r - 2}-B{r - 1}")
    cells["noi"] = _ref(t12_t, f"B{r}")

    # Pro forma tab: pricing and debt, all formulas off the cells above.
    ws = wb[pf_t]
    header(ws, 1, ["Metric", "Value", "How"])
    asking = int(ov.get("asking_price") or (f["asking_price"].value if "asking_price" in f else 0))
    spec = [
        ("asking_price", "Asking price", asking, "seller email"),
        ("units_pf", "Units", f"={cells['units']}", "rent roll"),
        ("noi_pf", "Net operating income", f"={cells['noi']}", "operating statement"),
        ("cap_rate", "Cap rate at asking", "=B4/B2", "NOI / price"),
        ("price_per_unit", "Price per unit", "=B2/B3", "price / units"),
        ("expense_ratio", "Expense ratio", f"={cells['opex']}/{cells['egi']}", "opex / EGI"),
        ("grm", "Gross rent multiplier", f"=B2/{cells['gpr']}", "price / GPR"),
        ("ltv", "Loan to value (assumption)", float(ov.get("ltv", ASSUMPTIONS["ltv"])), "input"),
        ("loan", "Loan amount", "=B2*B9", "price x LTV"),
        ("rate", "Interest rate (assumption)", float(ov.get("rate", ASSUMPTIONS["rate"])), "input"),
        ("amort_years", "Amortization years (assumption)",
         int(ov.get("amort_years", ASSUMPTIONS["amort_years"])), "input"),
        ("annual_debt_service", "Annual debt service", "=-PMT(B11/12,B12*12,B10)*12",
         "12 monthly payments"),
        ("dscr", "Debt service coverage", "=B4/B13", "NOI / debt service"),
        ("debt_yield", "Debt yield", "=B4/B10", "NOI / loan"),
    ]
    for i, (k, lab, val, how) in enumerate(spec, 2):
        ws.cell(i, 1, lab)
        c = ws.cell(i, 2, val)
        if how in ("input", "seller email"):
            c.font = INPUT
        ws.cell(i, 3, how)
        cells[k] = _ref(pf_t, f"B{i}")

    # Sensitivity tab: value at a range of cap rates.
    ws = wb[sens_t]
    header(ws, 1, ["Cap rate", "Implied value", "Value per unit"])
    for i, cap in enumerate(SENSITIVITY_CAPS, 2):
        ws.cell(i, 1, float(cap))
        ws.cell(i, 2, f"={cells['noi']}/A{i}")
        ws.cell(i, 3, f"=B{i}/{cells['units']}")
        cells[f"value_at_{int(cap * 10000)}bp"] = _ref(sens_t, f"B{i}")
        cells[f"cap_{int(cap * 10000)}bp"] = _ref(sens_t, f"A{i}")

    # Comps tab: recorded sales from NYC Department of Finance, typed with their source.
    if comps:
        ws = wb.create_sheet("Comps")
        header(ws, 1, ["Address", "Neighborhood", "Homes", "Sale date", "Sale price", "Price per home",
                       "Source"])
        for i, c in enumerate(comps, 2):
            ws.cell(i, 1, c.address)
            ws.cell(i, 2, c.neighborhood)
            ws.cell(i, 3, c.units).font = INPUT
            ws.cell(i, 4, c.sale_date)
            ws.cell(i, 5, c.sale_price).font = INPUT
            ws.cell(i, 6, f"=E{i}/C{i}")
            ws.cell(i, 7, "NYC Dept. of Finance rolling sales")
            cells[f"comp_{i - 1}_units"] = _ref("Comps", f"C{i}")
            cells[f"comp_{i - 1}_price"] = _ref("Comps", f"E{i}")
            cells[f"comp_{i - 1}_ppu"] = _ref("Comps", f"F{i}")
        n = len(comps) + 1
        ws.cell(n + 2, 1, "Median price per home").font = Font(bold=True)
        ws.cell(n + 2, 6, f"=MEDIAN(F2:F{n})")
        cells["comps_median_ppu"] = _ref("Comps", f"F{n + 2}")
        ws.cell(n + 3, 1, "Subject value at comps median").font = Font(bold=True)
        ws.cell(n + 3, 6, f"=F{n + 2}*{cells['units']}")
        cells["comps_implied_value"] = _ref("Comps", f"F{n + 3}")
        ws.cell(n + 4, 1, "Asking price vs comps median per home").font = Font(bold=True)
        ws.cell(n + 4, 6, f"={cells['price_per_unit']}/F{n + 2}-1")
        cells["ask_vs_comps"] = _ref("Comps", f"F{n + 4}")

    # Summary tab: the headline numbers, each a reference.
    ws = wb[summary]
    ws["A1"] = address
    ws["A1"].font = Font(bold=True, size=14)
    for i, (k, lab) in enumerate([("asking_price", "Asking price"), ("units", "Units"),
                                  ("occupancy", "Occupancy"), ("noi", "NOI"),
                                  ("cap_rate", "Cap rate"), ("price_per_unit", "Price per unit"),
                                  ("dscr", "DSCR")], 3):
        ws.cell(i, 1, lab)
        ws.cell(i, 2, f"={cells[k]}")
    for w in wb.worksheets:
        w.column_dimensions["A"].width = 34
        for col in range(2, 6):
            w.column_dimensions[get_column_letter(col)].width = 18
    wb.save(path)
    return cells
