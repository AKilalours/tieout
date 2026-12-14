"""What-if grid, computed by the spreadsheet engine, not by the page.

Each point is a real workbook built with the broker's changed inputs and recalculated by
LibreOffice. All points go through one LibreOffice run, so a full grid takes seconds. The
page's sliders only choose among these computed results; it never does arithmetic.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import openpyxl

from tieout.underwrite.workbook import build

ASK = [0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15]
LTV = [0.55, 0.65, 0.75]
RATE = [0.055, 0.065, 0.075]
METRICS = ["asking_price", "cap_rate", "price_per_unit", "grm", "loan", "annual_debt_service", "dscr",
           "debt_yield"]


def grid(facts, firm: str, address: str, comps, base_ask: float) -> dict:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {}
    points, files = [], []
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        cells = None
        for i, a in enumerate(ASK):
            for j, ltv in enumerate(LTV):
                for k, rate in enumerate(RATE):
                    f = t / f"s_{i}_{j}_{k}.xlsx"
                    ask = round(base_ask * a / 50_000) * 50_000
                    cells = build(facts, firm, address, f, comps,
                                  {"asking_price": ask, "ltv": ltv, "rate": rate})
                    points.append((i, j, k))
                    files.append(f)
        out = t / "out"
        subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(out),
                        *map(str, files)], check=True, capture_output=True, timeout=600)
        values = {}
        for (i, j, k), f in zip(points, files, strict=True):
            wb = openpyxl.load_workbook(out / f.name, data_only=True)
            row = {}
            for m in METRICS:
                sheet, cell = cells[m].rsplit("!", 1)
                row[m] = wb[sheet.strip("'")][cell].value
            values[f"{i}_{j}_{k}"] = row
    return {"ask": ASK, "ltv": LTV, "rate": RATE, "base": [ASK.index(1.0), LTV.index(0.65), RATE.index(0.065)],
            "values": values}
