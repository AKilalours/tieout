"""Render a deal's documents in one of six layouts and return where each fact lives."""

from __future__ import annotations

import random
from datetime import datetime, timezone
from decimal import Decimal
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from tieout.data.deal import Deal, Unit
from tieout.data.errors import Rendering

# The scanned rent rolls are drawn in DejaVu Sans 2.37, the font every measured result was produced
# with. The two font files ship inside the package (license in fonts/LICENSE), so the scans are the
# same on macOS and Linux and no system font path is needed. Never swap in another font: OCR scores
# and the README claims depend on this one.
FONT_DIR = Path(__file__).parent / "fonts"
FONT = FONT_DIR / "DejaVuSans.ttf"
FONT_BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"


def scan_font(bold: bool = False, size: int = 22) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD if bold else FONT
    if not path.is_file():
        raise FileNotFoundError(f"{path.name} is missing from {FONT_DIR}. It ships with the repo; "
                                "restore it with: git checkout -- tieout/data/fonts")
    return ImageFont.truetype(str(path), size)

HEADERS = {
    1: ["Unit", "Beds", "Baths", "SqFt", "Status", "Lease Start", "Lease End",
        "Current Rent", "Market Rent"],
    2: ["Apt #", "BR", "BA", "Size (SF)", "Occ.", "Move-In", "Lease Exp",
        "Contract Rent", "Mkt Rent"],
}


def _row(u: Unit, layout: int) -> list:
    occ = ("Occupied" if u.occupied else "Vacant") if layout != 2 else ("Occ" if u.occupied else "VAC")
    return [u.unit, u.beds, float(u.baths), u.sqft, occ,
            u.lease_start.isoformat() if u.lease_start else "",
            u.lease_end.isoformat() if u.lease_end else "",
            int(u.in_place_rent), int(u.market_rent)]


def _fmt(v) -> str:
    return f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else str(v)


# ---------------------------------------------------------------- rent roll

def rent_roll(deal: Deal, r: Rendering, layout: int, out: Path) -> dict:
    """Write the rent roll; return its location record for the answer key."""
    if layout in (1, 2, 3, 4):
        return _rent_roll_xlsx(deal, r, layout, out / "rent_roll.xlsx")
    if layout == 5:
        return _rent_roll_pdf(deal, r, out / "rent_roll.pdf")
    return _rent_roll_scan(deal, r, out / "rent_roll.pdf")


def _rent_roll_xlsx(deal: Deal, r: Rendering, layout: int, path: Path) -> dict:
    wb = Workbook()
    ws = wb.active
    hdr = HEADERS[2] if layout == 2 else HEADERS[1]
    sheet = "Rent Roll"
    start = 1
    if layout == 4:
        ws.title = "Notes"
        ws["A1"] = "Prepared by ownership. Figures unaudited."
        ws["A2"] = f"As of {deal.as_of:%B %d, %Y}"
        summ = wb.create_sheet("Summary")
        summ["A1"], summ["B1"] = "Property", deal.building.address
        summ["A2"], summ["B2"] = "Homes", len(r.units)
        sheet = f"RR {deal.as_of:%m-%Y}"
        ws = wb.create_sheet(sheet)
        ws["A1"] = deal.building.address
        ws["A2"] = "RENT ROLL"
        ws["A3"] = f"As of {deal.as_of:%m/%d/%Y}"
        start = 6
    else:
        ws.title = sheet

    if layout == 3:
        ws.cell(start, 1, "Unit Info")
        ws.merge_cells(start_row=start, start_column=1, end_row=start, end_column=5)
        ws.cell(start, 6, "Lease")
        ws.merge_cells(start_row=start, start_column=6, end_row=start, end_column=7)
        ws.cell(start, 8, "Monthly Rent")
        ws.merge_cells(start_row=start, start_column=8, end_row=start, end_column=9)
        for c in (1, 6, 8):
            ws.cell(start, c).alignment = Alignment(horizontal="center")
        start += 1
    for c, h in enumerate(hdr, 1):
        ws.cell(start, c, h).font = Font(bold=True)
    row = start + 1
    first_data = row
    floor = None
    for u in r.units:
        f = "".join(ch for ch in u.unit if ch.isdigit())
        if layout == 3 and floor is not None and f != floor:
            ws.cell(row, 1, f"Floor {floor} subtotal").font = Font(italic=True)
            row += 1
        floor = f
        for c, v in enumerate(_row(u, layout), 1):
            ws.cell(row, c, v)
        row += 1
    last_data = row - 1
    ws.cell(row, 1, "TOTAL").font = Font(bold=True)
    ws.cell(row, 8, f"=SUM(H{first_data}:H{last_data})")
    ws.cell(row, 9, f"=SUM(I{first_data}:I{last_data})")
    for c in range(1, 10):
        ws.column_dimensions[get_column_letter(c)].width = 13
    wb.save(path)
    return {"file": path.name, "sheet": sheet, "rows": f"A{first_data}:I{last_data}",
            "total_in_place_cell": f"H{row}", "total_market_cell": f"I{row}"}


def _rent_roll_pdf(deal: Deal, r: Rendering, path: Path) -> dict:
    doc = SimpleDocTemplate(str(path), pagesize=letter, topMargin=36, bottomMargin=36)
    st = getSampleStyleSheet()
    data = [HEADERS[1]] + [[_fmt(v) for v in _row(u, 1)] for u in r.units]
    tot_ip = sum(int(u.in_place_rent) for u in r.units)
    tot_mk = sum(int(u.market_rent) for u in r.units)
    data.append(["TOTAL", "", "", "", "", "", "", f"{tot_ip:,}", f"{tot_mk:,}"])
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 7),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                           ("ALIGN", (7, 0), (8, -1), "RIGHT")]))
    doc.build([Paragraph(f"Rent Roll: {deal.building.address}", st["Heading2"]),
               Paragraph(f"As of {deal.as_of:%B %d, %Y}", st["Normal"]), Spacer(1, 8), t])
    pages = -(-len(data) // 48)
    return {"file": path.name, "page_range": [1, pages], "total_on_last_page": True}


def _rent_roll_scan(deal: Deal, r: Rendering, path: Path) -> dict:
    rng = random.Random(deal.deal_id)
    font = scan_font()
    bold = scan_font(bold=True)
    xs = [60, 180, 260, 340, 450, 590, 760, 930, 1100]
    rows = [HEADERS[1]] + [[_fmt(v) for v in _row(u, 1)] for u in r.units]
    tot_ip = sum(int(u.in_place_rent) for u in r.units)
    tot_mk = sum(int(u.market_rent) for u in r.units)
    rows.append(["TOTAL", "", "", "", "", "", "", f"{tot_ip:,}", f"{tot_mk:,}"])
    per_page, pages = 44, []
    body = rows[1:]
    for p in range(0, len(body), per_page):
        img = Image.new("L", (1275, 1650), 250)
        d = ImageDraw.Draw(img)
        if p == 0:
            d.text((60, 50), f"RENT ROLL  {deal.building.address}", font=bold, fill=20)
        y = 130
        for c, h in enumerate(rows[0]):
            d.text((xs[c], y), h, font=bold, fill=25)
        for line in body[p:p + per_page]:
            y += 32
            for c, v in enumerate(line):
                d.text((xs[c], y), v, font=font, fill=30)
        img = img.rotate(rng.uniform(-0.8, 0.8), fillcolor=250).filter(ImageFilter.GaussianBlur(0.6))
        pages.append(img.convert("RGB"))
    pages[0].save(path, save_all=True, append_images=pages[1:], resolution=150)
    return {"file": path.name, "page_range": [1, len(pages)], "image_only": True,
            "total_on_last_page": True}


# ---------------------------------------------------------------- T-12

def t12(deal: Deal, r: Rendering, layout: int, out: Path) -> dict:
    if layout in (1, 2, 3, 4):
        return _t12_xlsx(deal, r, layout, out / "t12.xlsx")
    return _t12_pdf(deal, r, out / "t12.pdf")


def _t12_lines(r: Rendering):
    yield "INCOME", None
    for k, v in r.t12.income.items():
        yield k, v
    yield "Effective Gross Income", "egi"
    yield "EXPENSES", None
    for k, v in r.t12.expenses.items():
        yield k, v
    yield "Total Operating Expenses", "opex"
    yield "Net Operating Income", "noi"


def _t12_xlsx(deal: Deal, r: Rendering, layout: int, path: Path) -> dict:
    wb = Workbook()
    ws = wb.active
    ws.title = "T12" if layout in (1, 2) else "Operating Statement"
    top = 1 if layout in (1, 2) else 4
    if top > 1:
        ws["A1"] = deal.building.address
        ws["A2"] = "Trailing 12 Month Operating Statement"
    ws.cell(top, 1, "Line Item").font = Font(bold=True)
    for i, m in enumerate(r.t12.months):
        label = m.strftime("%b %Y") if layout != 2 else m.strftime("%m/%Y")
        ws.cell(top, 2 + i, label).font = Font(bold=True)
    tcol = 2 + len(r.t12.months)
    tl = get_column_letter(tcol)
    ws.cell(top, tcol, "Total").font = Font(bold=True)
    cells: dict[str, str] = {}
    row = top + 1
    income_rows, expense_rows = [], []
    section = None
    for name, vals in _t12_lines(r):
        ws.cell(row, 1, name)
        if vals is None:
            ws.cell(row, 1).font = Font(bold=True)
            section = name
        elif isinstance(vals, list):
            for i, v in enumerate(vals):
                ws.cell(row, 2 + i, int(v))
            ws.cell(row, tcol, f"=SUM(B{row}:{get_column_letter(tcol - 1)}{row})")
            (income_rows if section == "INCOME" else expense_rows).append(row)
            cells[name] = f"{tl}{row}"
        else:
            src = income_rows if vals == "egi" else expense_rows
            if vals == "noi":
                ws.cell(row, tcol, f"={cells['Effective Gross Income']}-{cells['Total Operating Expenses']}")
            else:
                ws.cell(row, tcol, "=" + "+".join(f"{tl}{x}" for x in src))
            ws.cell(row, 1).font = Font(bold=True)
            cells[name] = f"{tl}{row}"
        row += 1
    ws.column_dimensions["A"].width = 28
    wb.save(path)
    return {"file": path.name, "sheet": ws.title, "total_cells": cells}


def _t12_pdf(deal: Deal, r: Rendering, path: Path) -> dict:
    doc = SimpleDocTemplate(str(path), pagesize=landscape(letter), leftMargin=24, rightMargin=24)
    st = getSampleStyleSheet()
    head = ["Line Item"] + [m.strftime("%b %Y") for m in r.t12.months] + ["Total"]
    data = [head]
    egi = sum((sum(v) for v in r.t12.income.values()), Decimal(0))
    opex = sum((sum(v) for v in r.t12.expenses.values()), Decimal(0))
    for name, vals in _t12_lines(r):
        if vals is None:
            data.append([name] + [""] * 13)
        elif isinstance(vals, list):
            data.append([name] + [f"{int(v):,}" for v in vals] + [f"{int(sum(vals)):,}"])
        else:
            tot = {"egi": egi, "opex": opex, "noi": egi - opex}[vals]
            data.append([name] + [""] * 12 + [f"{int(tot):,}"])
    t = Table(data)
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 6.5),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("ALIGN", (1, 0), (-1, -1), "RIGHT")]))
    doc.build([Paragraph(f"Operating Statement, {deal.building.address}", st["Heading3"]),
               Spacer(1, 6), t])
    return {"file": path.name, "page_range": [1, 1]}


# ---------------------------------------------------------------- email

def email(deal: Deal, r: Rendering, out: Path, firm_name: str) -> dict:
    occ_pct = (r.email_occupancy * 100).quantize(Decimal("1"))
    occ_line = ("The building is fully occupied." if r.email_occupancy == 1
                else f"Occupancy is {occ_pct}% today.")
    body = (
        f"Hi team,\n\nThanks for taking a look at {deal.building.address}. "
        f"Ownership is asking ${int(deal.asking_price):,} and would like to close within "
        f"{deal.closing_days} days of contract.\n\n{occ_line} Average in-place rent is "
        f"${int(r.email_avg_rent):,} a month, with upside as units turn.\n\n"
        "The rent roll and trailing 12 operating statement are attached. Happy to set up a "
        "tour next week.\n\nBest,\nOwner's representative\n")
    msg = EmailMessage()
    msg["From"] = "owner.rep@example.com"
    msg["To"] = f"deals@{firm_name.lower().replace(' ', '')}.example.com"
    msg["Subject"] = f"{deal.building.address}: offering details"
    msg["Date"] = format_datetime(datetime(deal.as_of.year, deal.as_of.month, deal.as_of.day,
                                           15, 0, tzinfo=timezone.utc))
    msg.set_content(body)
    (out / "thread.eml").write_bytes(bytes(msg))
    return {"file": "thread.eml",
            "quotes": {"asking_price": f"asking ${int(deal.asking_price):,}",
                       "closing_days": f"within {deal.closing_days} days",
                       "stated_occupancy": occ_line,
                       "stated_avg_rent": f"${int(r.email_avg_rent):,} a month"}}
