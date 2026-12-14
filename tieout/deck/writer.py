"""Deck writer: the firm's slide order and brand, every number pulled from a workbook cell.

Slides are written from specs with placeholders like {noi|usd}. The writer resolves each
placeholder from the recalculated workbook and records it in a manifest. Prose may be
reworded by a model later, but text containing digits outside placeholders is rejected.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from tieout.data.firms import FIRMS
from tieout.deck.fmt import FORMATS

PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)\|([a-z0-9]+)\}")


def no_free_digits(text: str) -> bool:
    """True when every digit in the text sits inside a placeholder."""
    return not re.search(r"\d", PLACEHOLDER.sub("", text))


class FreeDigitsError(ValueError):
    pass


def validate(specs: dict, allowed_literals: list[str]) -> None:
    """Refuse any slide text with a number typed in rather than referenced."""
    for name, spec in specs.items():
        texts = [spec["title"], *spec.get("lines", [])]
        texts += [x for row in spec.get("table", []) for x in row]
        for t in texts:
            for lit in allowed_literals:
                t = t.replace(lit, "")
            if not no_free_digits(t):
                raise FreeDigitsError(f"slide '{name}' has a typed number: {t!r}")


def slide_specs(prop: dict, firm_name: str) -> dict[str, dict]:
    boro = {"MN": "Manhattan", "BK": "Brooklyn", "QN": "Queens", "BX": "The Bronx",
            "SI": "Staten Island"}.get(prop["borough"], prop["borough"])
    return {
        "cover": {"title": prop["address"], "lines": ["Offering memorandum",
                                                       f"Offered by {firm_name}",
                                                       "Asking {asking_price|usd}"]},
        "highlights": {"title": "Investment highlights", "lines": [
            f"{{units|count}} homes in {boro}",
            "{occupancy|pct} occupied today",
            "Net operating income of {noi|usd}",
            "Offered at a {cap_rate|pct} cap rate"]},
        "property": {"title": "The property", "lines": [
            "Address: " + prop["address"],
            "Year built: {year_built|count}",
            "Residential area: {res_area_sqft|count} square feet",
            "Floors: {floors|count}"]},
        "rent_roll": {"title": "Rent roll", "table": [
            ("Homes", "{units|count}"), ("Occupied", "{occupied|count}"),
            ("Vacant", "{vacant|count}"), ("In-place rent, monthly", "{in_place_monthly|usd}"),
            ("Market rent, monthly", "{market_monthly|usd}")]},
        "financials": {"title": "Trailing twelve months", "table": [
            ("Effective gross income", "{egi|usd}"), ("Operating expenses", "{opex|usd}"),
            ("Net operating income", "{noi|usd}"), ("Expense ratio", "{expense_ratio|pct}")]},
        "comps": {"title": "Comparable sales", "lines": ["Recorded sales nearby, from city records."]},
        "pricing": {"title": "Pricing", "table": [
            ("Asking price", "{asking_price|usd}"), ("Price per home", "{price_per_unit|usd}"),
            ("Cap rate", "{cap_rate|pct}"), ("Gross rent multiplier", "{grm|mult}"),
            ("Value at {cap_500bp|pct2} cap", "{value_at_500bp|usd}"),
            ("Value at {cap_550bp|pct2} cap", "{value_at_550bp|usd}"),
            ("Debt service coverage", "{dscr|mult}")]},
        "contact": {"title": "Contact", "lines": [firm_name, "Tours by appointment."]},
    }


def write(values: dict[str, float], cells: dict[str, str], prop: dict, firm: str,
          path: Path, specs: dict | None = None) -> list[dict]:
    """values: metric -> number (recalculated workbook plus public record). Returns manifest."""
    cfg = FIRMS[firm]
    specs = specs or slide_specs(prop, cfg["name"])
    validate(specs, allowed_literals=[prop["address"]])
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    primary = RGBColor.from_string(cfg["colors"]["primary"])
    manifest: list[dict] = []

    def fill(text: str, slide_no: int, where: str) -> str:
        def sub(m):
            key, kind = m[1], m[2]
            shown = FORMATS[kind](values[key])
            manifest.append({"slide": slide_no, "where": where, "metric": key,
                             "cell": cells.get(key, "public_record"), "format": kind,
                             "text": shown})
            return shown
        return PLACEHOLDER.sub(sub, text)

    for n, name in enumerate(cfg["slides"], 1):
        spec = specs[name]
        s = prs.slides.add_slide(prs.slide_layouts[6])
        bar = s.shapes.add_shape(1, 0, 0, prs.slide_width, Inches(0.25))
        bar.fill.solid()
        bar.fill.fore_color.rgb = primary
        bar.line.fill.background()
        tb = s.shapes.add_textbox(Inches(0.6), Inches(0.5), Inches(12), Inches(1))
        p = tb.text_frame.paragraphs[0]
        p.text = fill(spec["title"], n, "title")
        p.font.size, p.font.bold, p.font.name = Pt(32), True, cfg["font"]
        p.font.color.rgb = primary
        if "lines" in spec:
            body = s.shapes.add_textbox(Inches(0.6), Inches(1.8), Inches(12), Inches(5)).text_frame
            for i, line in enumerate(spec["lines"]):
                para = body.paragraphs[0] if i == 0 else body.add_paragraph()
                para.text = fill(line, n, f"line {i + 1}")
                para.font.size, para.font.name = Pt(22), cfg["font"]
        if "table" in spec:
            rows = spec["table"]
            t = s.shapes.add_table(len(rows), 2, Inches(0.6), Inches(1.8), Inches(8),
                                   Inches(0.5 * len(rows))).table
            for i, (label, val) in enumerate(rows):
                t.cell(i, 0).text = fill(label, n, f"table label {i + 1}")
                t.cell(i, 1).text = fill(val, n, f"table row {i + 1}")
    prs.save(path)
    path.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
