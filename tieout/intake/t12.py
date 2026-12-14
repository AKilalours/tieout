"""Read a trailing-12 operating statement (xlsx or text PDF) into annual line totals."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pdfplumber
from openpyxl.utils import get_column_letter

from tieout.intake.rent_roll import _dec
from tieout.intake.vocab import T12_LINES, T12_REPORTED_TOTALS, match

MONTH_NAMES = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_month(v) -> date | None:
    s = str(v or "").strip().lower()
    m = re.match(r"^([a-z]{3})[a-z]*\.?\s+(\d{4})$", s)
    if m and m[1] in MONTH_NAMES:
        return date(int(m[2]), MONTH_NAMES[m[1]], 1)
    m = re.match(r"^(\d{1,2})/(\d{4})$", s)
    if m:
        return date(int(m[2]), int(m[1]), 1)
    return None


@dataclass
class T12Read:
    file: str
    months: list[date]
    lines: dict[str, Decimal]
    where: dict[str, dict]
    reported: dict[str, Decimal] = field(default_factory=dict)
    method: str = ""
    unmapped: list[str] = field(default_factory=list)


def read(path: Path) -> T12Read:
    return _read_xlsx(path) if path.suffix == ".xlsx" else _read_pdf(path)


def _read_xlsx(path: Path) -> T12Read:
    wb = openpyxl.load_workbook(path, data_only=False)
    for ws in wb.worksheets:
        for r in range(1, min(ws.max_row, 20) + 1):
            mcols = [(c, parse_month(ws.cell(r, c).value)) for c in range(1, ws.max_column + 1)]
            mcols = [(c, m) for c, m in mcols if m]
            if len(mcols) < 10:
                continue
            first, last = mcols[0][0], mcols[-1][0]
            out = T12Read(path.name, [m for _, m in mcols], {}, {}, method="rules:xlsx_month_header")
            for rr in range(r + 1, ws.max_row + 1):
                name = ws.cell(rr, 1).value
                key = match(name, T12_LINES)
                vals = [_dec(ws.cell(rr, c).value) for c in range(first, last + 1)]
                if key and all(v is not None for v in vals):
                    out.lines[key] = sum(vals, Decimal(0))
                    out.where[key] = {"kind": "xlsx", "file": path.name, "sheet": ws.title,
                                      "cell": f"{get_column_letter(last + 1)}{rr}",
                                      "months_range": f"{get_column_letter(first)}{rr}:"
                                                      f"{get_column_letter(last)}{rr}"}
                elif name and not match(name, T12_REPORTED_TOTALS) and any(vals):
                    out.unmapped.append(str(name))
            return out
    raise ValueError(f"no month header found in {path.name}")


NUM = re.compile(r"^-?[\d,]+$")
MONTH_TOKEN = re.compile(r"([A-Z][a-z]{2} \d{4})")


def _read_pdf(path: Path) -> T12Read:
    """Borderless tables: parse each text line as a label followed by numbers."""
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            lines = (page.extract_text() or "").splitlines()
            out = None
            for line in lines:
                months = [parse_month(m) for m in MONTH_TOKEN.findall(line)]
                if out is None and len(months) >= 10:
                    out = T12Read(path.name, months, {}, {}, method="rules:pdf_text_lines")
                    continue
                if out is None:
                    continue
                toks = line.split()
                nums = []
                while toks and NUM.match(toks[-1]):
                    nums.insert(0, toks.pop())
                label = " ".join(toks)
                if not nums:
                    continue
                total = _dec(nums[-1])
                key, rep = match(label, T12_LINES), match(label, T12_REPORTED_TOTALS)
                if key:
                    out.lines[key] = total
                    out.where[key] = {"kind": "pdf", "file": path.name, "page": pno,
                                      "row_label": label}
                elif rep:
                    out.reported[rep] = total
                else:
                    out.unmapped.append(label)
            if out:
                return out
    raise ValueError(f"no operating statement found in {path.name}")
