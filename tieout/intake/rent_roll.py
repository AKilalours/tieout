"""Read a rent roll in any of the supported layouts into unit rows with citations."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import openpyxl
import pdfplumber

from tieout.intake.vocab import RENT_ROLL_COLUMNS, match, norm

SKIP_UNIT = re.compile(r"(sub)?total|floor \d+|^$", re.I)


@dataclass
class UnitRow:
    unit: str
    beds: int | None
    occupied: bool
    in_place_rent: Decimal
    market_rent: Decimal | None
    where: dict


@dataclass
class RentRollRead:
    file: str
    units: list[UnitRow]
    method: str
    notes: list[str] = field(default_factory=list)


def _dec(v) -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v).replace(",", "").replace("$", "").strip())
    except InvalidOperation:
        return None


def _occupied(v) -> bool:
    return not norm(v).startswith("vac")


def read(path: Path) -> RentRollRead:
    if path.suffix == ".xlsx":
        return _read_xlsx(path)
    with pdfplumber.open(path) as pdf:
        has_text = any((p.extract_text() or "").strip() for p in pdf.pages)
    return _read_pdf_text(path) if has_text else _read_pdf_scan(path)


def _header_map(cells: list) -> dict[str, int]:
    found: dict[str, int] = {}
    for i, c in enumerate(cells):
        key = match(c, RENT_ROLL_COLUMNS)
        if key and key not in found:
            found[key] = i
    return found


def _read_xlsx(path: Path) -> RentRollRead:
    wb = openpyxl.load_workbook(path, data_only=False)
    for ws in wb.worksheets:
        for r in range(1, min(ws.max_row, 20) + 1):
            cols = _header_map([ws.cell(r, c).value for c in range(1, ws.max_column + 1)])
            needed = {"unit", "status", "in_place_rent", "market_rent"}
            if not needed <= cols.keys():
                continue
            units, notes = [], []
            for rr in range(r + 1, ws.max_row + 1):
                label = ws.cell(rr, cols["unit"] + 1).value
                if label is None or SKIP_UNIT.search(str(label)):
                    if label and "subtotal" in str(label).lower():
                        notes.append(f"skipped subtotal row {rr}")
                    continue
                ip = _dec(ws.cell(rr, cols["in_place_rent"] + 1).value)
                mk = _dec(ws.cell(rr, cols["market_rent"] + 1).value)
                if ip is None or mk is None:
                    continue
                beds = _dec(ws.cell(rr, cols["beds"] + 1).value) if "beds" in cols else None
                units.append(UnitRow(
                    unit=str(label), beds=int(beds) if beds is not None else None,
                    occupied=_occupied(ws.cell(rr, cols["status"] + 1).value),
                    in_place_rent=ip, market_rent=mk,
                    where={"kind": "xlsx", "file": path.name, "sheet": ws.title, "row": rr}))
            return RentRollRead(path.name, units, "rules:xlsx_header_match", notes)
    raise ValueError(f"no rent roll header found in {path.name}")


def _read_pdf_text(path: Path) -> RentRollRead:
    """Borderless table: the same row pattern as a scan, on the PDF's own text."""
    units = []
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            for line in (page.extract_text() or "").splitlines():
                m = SCAN_ROW.match(line.strip())
                if m:
                    units.append(UnitRow(m["unit"], int(m["beds"]), m["status"] == "Occupied",
                                         _dec(m["ip"]), _dec(m["mk"]),
                                         {"kind": "pdf", "file": path.name, "page": pno,
                                          "row_label": line.strip()[:120]}))
    return RentRollRead(path.name, units, "rules:pdf_text_lines")


SCAN_ROW = re.compile(
    r"^(?P<unit>\d+[A-Z])\s+(?P<beds>\d)\s+[\d.]+\s+[\d,]+\s+(?P<status>Occupied|Vacant)"
    r"(?:\s+\d{4}-\d{2}-\d{2}\s+\d{4}-\d{2}-\d{2})?\s+(?P<ip>[\d,]+)\s+(?P<mk>[\d,]+)\s*$")


DIGIT_FIX = str.maketrans({"z": "2", "Z": "2", "i": "1", "I": "1", "l": "1", "|": "1",
                           "S": "5", "s": "5", "o": "0", "O": "0", "B": "8"})
BATH_FIX = {"is": "1.5", "io": "1.0", "i0": "1.0", "1o": "1.0", "2o": "2.0"}
TOTAL_LINE = re.compile(r"^TOTAL\s+([\d,.]+)\s+([\d,.]+)\s*$", re.I)


def _repair_int(tok: str) -> int | None:
    t = tok.translate(DIGIT_FIX).replace(",", "").replace(".", "")
    return int(t) if t.isdigit() else None


def parse_scan_line(line: str) -> tuple[UnitRow | None, bool]:
    """Parse one OCR line. Returns (row, repaired). Row is None when a needed field is unreadable."""
    toks = line.split()
    status_i = next((i for i, t in enumerate(toks) if re.match(r"(?i)^(occ|vac)", t)), None)
    if status_i is None or status_i < 4 or len(toks) < status_i + 3:
        return None, False
    unit = toks[0][:-1].translate(DIGIT_FIX) + toks[0][-1].upper()
    beds = _repair_int(toks[1])
    ip, mk = _repair_int(toks[-2]), _repair_int(toks[-1])
    if not re.match(r"^\d+[A-Z]$", unit) or beds is None or ip is None:
        return None, False
    repaired = (unit != toks[0] or str(beds) != toks[1]
                or toks[-2].replace(",", "") != str(ip) or toks[-1].replace(",", "") != str(mk))
    occupied = toks[status_i].lower().startswith("occ")
    return UnitRow(unit, beds, occupied, Decimal(ip), Decimal(mk) if mk is not None else None,
                   {}), repaired or mk is None


OCR_PASSES = [(300, 6), (400, 6), (400, 4)]


def _read_pdf_scan(path: Path) -> RentRollRead:
    """Read each page three ways and combine unit by unit.

    Different resolutions and layout modes drop different lines. A unit seen in any pass is
    kept; when passes disagree on a value, the majority wins and the row is marked low
    confidence. The document's own TOTAL row is the final check.
    """
    from collections import Counter

    import pytesseract

    reads: dict[str, list[tuple[UnitRow, bool, int, str]]] = {}
    order: list[str] = []
    per_pass: list[Counter] = []
    doc_total = None
    unreadable: set[str] = set()
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            for k, (dpi, psm) in enumerate(OCR_PASSES):
                if len(per_pass) <= k:
                    per_pass.append(Counter())
                img = page.to_image(resolution=dpi).original.convert("L")
                for line in pytesseract.image_to_string(img, config=f"--psm {psm}").splitlines():
                    line = line.strip()
                    t = TOTAL_LINE.match(line)
                    if t:
                        doc_total = doc_total or (_repair_int(t[1]), _repair_int(t[2]))
                        continue
                    row, repaired = parse_scan_line(line)
                    if row:
                        if row.unit not in reads:
                            order.append(row.unit)
                        reads.setdefault(row.unit, []).append((row, repaired, pno, line[:120]))
                        per_pass[k][row.unit] += 1
                    elif re.match(r"^\w{1,4}\s+\S+\s+\S+\s+\d", line) and "Unit" not in line:
                        unreadable.add(line.split()[0])
    # A label seen in one pass only, with exactly the values of a better-attested unit, is a
    # misread label, not a real home.
    seen = {u: sum(c[u] > 0 for c in per_pass) for u in order}
    vals = {u: Counter((r.in_place_rent, r.market_rent) for r, *_ in reads[u]).most_common(1)[0][0]
            for u in order}
    phantom = {u for u in order if seen[u] == 1 and any(
        v != u and seen[v] >= 2 and vals[v] == vals[u] for v in order)}
    units = []
    for u in [x for x in order if x not in phantom]:
        rs = reads[u]
        vote = Counter((r.in_place_rent, r.market_rent, r.occupied) for r, _, _, _ in rs)
        (ip, mk, occ), n = vote.most_common(1)[0]
        best = next(x for x in rs if (x[0].in_place_rent, x[0].market_rent, x[0].occupied) == (ip, mk, occ))
        row = best[0]
        if mk is None:
            mk = next((x[0].market_rent for x in rs if x[0].market_rent is not None), None)
            row.market_rent = mk
        unsure = len(vote) > 1 or best[1] or mk is None
        row.where = {"kind": "pdf", "file": path.name, "page": best[2], "ocr_line": best[3],
                     "repaired": unsure, "passes": f"{n}/{len(rs)} reads agree"}
        units.append(row)
        # A label printed twice in the document shows up twice within one pass.
        for _ in range(max(c[u] for c in per_pass) - 1):
            units.append(UnitRow(row.unit, row.beds, row.occupied, row.in_place_rent, row.market_rent,
                                 dict(row.where)))
    notes = [f"ignored misread label {u}" for u in sorted(phantom)]
    partial = [u.unit for u in units if u.market_rent is None]
    if partial:
        notes.append(f"market rent unreadable for {', '.join(partial)}; sent to review")
    missing = sorted(unreadable - set(reads))
    if missing:
        notes.append(f"{len(missing)} unit lines unreadable; sent to review")
    if doc_total:
        got = sum(int(u.in_place_rent) for u in units)
        notes.append(f"parsed in-place total {got:,} vs document TOTAL {doc_total[0]:,}"
                     + ("" if got == doc_total[0] else " (MISMATCH)"))
    return RentRollRead(path.name, units, "rules:ocr_three_pass_vote", notes)
