"""Recalculate a workbook with LibreOffice and read back the values, so formulas are checked
by a spreadsheet engine, not by our own code."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import openpyxl


def recalculated_values(path: Path, cells: dict[str, str]) -> dict[str, float | None]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice is needed to recalculate workbooks")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", tmp,
                        str(path)], check=True, capture_output=True, timeout=120)
        wb = openpyxl.load_workbook(Path(tmp) / path.name, data_only=True)
        out = {}
        for k, ref in cells.items():
            sheet, cell = ref.rsplit("!", 1)
            out[k] = wb[sheet.strip("'")][cell].value
        return out


def recalculated_workbook(path: Path) -> openpyxl.Workbook:
    """The whole workbook as the spreadsheet engine computed it (values, not formulas)."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice is needed to recalculate workbooks")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", tmp,
                        str(path)], check=True, capture_output=True, timeout=120)
        return openpyxl.load_workbook(Path(tmp) / path.name, data_only=True)
