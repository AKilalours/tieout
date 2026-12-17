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

from tieout.agents.comps import sold_label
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
        texts += [x for row in spec.get("kpis", []) for x in row]
        texts += [x for row in spec.get("table", []) for x in row]
        for t in texts:
            for lit in allowed_literals:
                t = t.replace(lit, "")
            if not no_free_digits(t):
                raise FreeDigitsError(f"slide '{name}' has a typed number: {t!r}")


# What the state's building registration says, in words a buyer reads first in New York.
REGULATION = {
    "stabilized": ["Rent regulation: on the state's list of buildings with rent-stabilized units"],
    "not on the list": ["Rent regulation: not on the state's list of buildings with stabilized units"],
}


def slide_specs(prop: dict, firm_name: str, comps: list | None = None,
                narrative: dict | None = None) -> dict[str, dict]:
    boro = {"MN": "Manhattan", "BK": "Brooklyn", "QN": "Queens", "BX": "The Bronx",
            "SI": "Staten Island"}.get(prop["borough"], prop["borough"])
    base = {
        "cover": {"title": prop["address"], "lines": ["Offering memorandum",
                                                       f"Offered by {firm_name}",
                                                       "Asking {asking_price|usd}"]},
        "highlights": {"title": "Investment highlights", "kpis": [
            ("Homes", "{units|count}"), ("Occupied", "{occupancy|pct}"),
            ("Net operating income", "{noi|usd}"), ("Cap rate", "{cap_rate|pct}")], "lines": [
            f"Multifamily building in {boro}",
            "{vacant|count} vacant homes to lease up at market rents",
            "Operating expenses at {expense_ratio|pct} of income",
            "Debt service coverage of {dscr|mult} at the assumed loan"]},
        "property": {"title": "The property", "lines": [
            "Address: " + prop["address"],
            "Year built: {year_built|year}",
            "Residential area: {res_area_sqft|count} square feet",
            "Floors: {floors|count}"] + REGULATION.get(prop.get("regulation", "unknown"), [])},
        "rent_roll": {"title": "Rent roll", "table": [
            ("Homes", "{units|count}"), ("Occupied", "{occupied|count}"),
            ("Vacant", "{vacant|count}"), ("In-place rent, monthly", "{in_place_monthly|usd}"),
            ("Market rent, monthly", "{market_monthly|usd}")]},
        "financials": {"title": "Trailing twelve months", "table": [
            ("Effective gross income", "{egi|usd}"), ("Operating expenses", "{opex|usd}"),
            ("Net operating income", "{noi|usd}"), ("Expense ratio", "{expense_ratio|pct}")]},
        "comps": ({"title": "Comparable sales", "table": [
            (c.address, f"{{comp_{i}_units|count}} homes · {{comp_{i}_price|usd}} · "
                        f"{{comp_{i}_ppu|usd}} per home · sold {sold_label(c.sale_date)}")
            for i, c in enumerate(comps, 1)] + [
            ("Median of recorded sales", "{comps_median_ppu|usd} per home"),
            ("This offering", "{price_per_unit|usd} per home")]}
            if comps else {"title": "Comparable sales",
                           "lines": ["Recorded sales data not loaded for this deal."]}),
        "pricing": {"title": "Pricing", "kpis": [
            ("Asking price", "{asking_price|usd}"), ("Per home", "{price_per_unit|usd}"),
            ("Cap rate", "{cap_rate|pct}")], "table": [
            ("Gross rent multiplier", "{grm|mult}"),
            ("Value at {cap_500bp|pct2} cap", "{value_at_500bp|usd}"),
            ("Value at {cap_550bp|pct2} cap", "{value_at_550bp|usd}"),
            ("Debt service coverage", "{dscr|mult}")]},
        "contact": {"title": "Contact", "lines": [firm_name, "Tours by appointment."]},
    }
    for slide, lines in (narrative or {}).items():
        if lines:
            base[slide] = {**base[slide], "lines": lines}
    return base


def write(values: dict[str, float], cells: dict[str, str], prop: dict, firm: str,
          path: Path, specs: dict | None = None, comps: list | None = None,
          narrative: dict | None = None) -> list[dict]:
    """values: metric -> number (recalculated workbook plus public record). Returns manifest."""
    cfg = FIRMS[firm]
    specs = specs or slide_specs(prop, cfg["name"], comps, narrative)
    validate(specs, allowed_literals=[prop["address"]] + [c.address for c in comps or []]
             + [f"sold {sold_label(c.sale_date)}" for c in comps or []])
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

    accent = RGBColor.from_string(cfg["colors"]["accent"])
    ink = RGBColor.from_string(cfg["colors"]["text"])
    light = RGBColor(0xF4, 0xF2, 0xEC)
    W, H = prs.slide_width, prs.slide_height

    def box(slide, x, y, w, h, color):
        r = slide.shapes.add_shape(1, x, y, w, h)
        r.fill.solid()
        r.fill.fore_color.rgb = color
        r.line.fill.background()
        return r

    def text(slide, x, y, w, h, value, size, color, bold=False):
        tf = slide.shapes.add_textbox(x, y, w, h).text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = value
        p.font.size, p.font.bold, p.font.name = Pt(size), bold, cfg["font"]
        p.font.color.rgb = color
        return tf

    for n, name in enumerate(cfg["slides"], 1):
        spec = specs[name]
        s = prs.slides.add_slide(prs.slide_layouts[6])
        if name == "cover":
            box(s, 0, 0, int(W * 0.62), H, primary)
            box(s, int(W * 0.62), 0, Inches(0.12), H, accent)
            text(s, Inches(0.8), Inches(2.1), Inches(7.2), Inches(1.6), fill(spec["title"], n, "title"),
                 40, RGBColor(0xFF, 0xFF, 0xFF), True)
            body = spec["lines"]
            text(s, Inches(0.8), Inches(3.7), Inches(7.2), Inches(0.5), fill(body[0], n, "line 1"),
                 20, accent, True)
            text(s, Inches(0.8), Inches(4.2), Inches(7.2), Inches(0.5), fill(body[1], n, "line 2"),
                 16, RGBColor(0xFF, 0xFF, 0xFF))
            text(s, Inches(8.8), Inches(2.6), Inches(4.2), Inches(0.4), "Asking", 14, ink)
            text(s, Inches(8.8), Inches(3.0), Inches(4.4), Inches(1.0),
                 fill(body[2].replace("Asking ", ""), n, "line 3"), 36, primary, True)
            continue
        box(s, 0, 0, W, Inches(0.18), primary)
        text(s, Inches(0.6), Inches(0.45), Inches(12), Inches(0.9), fill(spec["title"], n, "title"),
             30, primary, True)
        box(s, Inches(0.6), Inches(1.25), Inches(1.2), Inches(0.06), accent)
        y = Inches(1.6)
        if spec.get("kpis"):
            k = len(spec["kpis"])
            gap = Inches(0.25)
            w = int((W - Inches(1.2) - gap * (k - 1)) / k)
            for i, (label, val) in enumerate(spec["kpis"]):
                x = Inches(0.6) + i * (w + gap)
                box(s, x, y, w, Inches(1.35), light)
                box(s, x, y, Inches(0.08), Inches(1.35), accent)
                text(s, x + Inches(0.25), y + Inches(0.15), w - Inches(0.3), Inches(0.4),
                     fill(label, n, f"kpi label {i + 1}"), 12, ink)
                shown = fill(val, n, f"kpi {i + 1}")
                # Long figures shrink to stay on one line inside the tile.
                size = 28 if len(shown) <= 9 else 24 if len(shown) <= 11 else 20
                text(s, x + Inches(0.25), y + Inches(0.5), w - Inches(0.3), Inches(0.8), shown, size,
                     primary, True)
            y += Inches(1.7)
        if "lines" in spec:
            tf = s.shapes.add_textbox(Inches(0.6), y, Inches(12), Inches(3.5)).text_frame
            tf.word_wrap = True
            for i, line in enumerate(spec["lines"]):
                para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                para.text = "▪  " + fill(line, n, f"line {i + 1}")
                para.font.size, para.font.name = Pt(20), cfg["font"]
                para.font.color.rgb = ink
                para.space_after = Pt(10)
        if "table" in spec:
            rows = spec["table"]
            # Long rows (comps carry price and sale month) get a wide value column and smaller
            # type, so each row stays on one line and the table ends above the footer.
            wide = any(len(v) > 40 for _, v in rows)
            t = s.shapes.add_table(len(rows), 2, Inches(0.6), y, Inches(12.1 if wide else 9),
                                   Inches(0.48 * len(rows))).table
            t.columns[0].width, t.columns[1].width = ((Inches(3.9), Inches(8.2)) if wide
                                                      else (Inches(5.2), Inches(3.8)))
            size = 13 if wide else 15
            for i, (label, val) in enumerate(rows):
                for j, v in enumerate((fill(label, n, f"table label {i + 1}"),
                                       fill(val, n, f"table row {i + 1}"))):
                    c = t.cell(i, j)
                    c.text = v
                    c.fill.solid()
                    c.fill.fore_color.rgb = light if i % 2 == 0 else RGBColor(0xFF, 0xFF, 0xFF)
                    f = c.text_frame.paragraphs[0].font
                    f.size, f.name, f.bold = Pt(size), cfg["font"], j == 1
                    f.color.rgb = primary if j == 1 else ink
        box(s, 0, H - Inches(0.45), W, Inches(0.45), primary)
        text(s, Inches(0.6), H - Inches(0.42), Inches(8), Inches(0.4), cfg["name"], 11,
             RGBColor(0xFF, 0xFF, 0xFF))
    prs.save(path)
    path.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


DO_NOT_SEND = "DRAFT · BLOCKED BY THE CHECKER · NOT FOR DISTRIBUTION"


def stamp_blocked(path: Path) -> None:
    """Mark every slide of a blocked deck so it cannot pass for a finished one."""
    prs = Presentation(path)
    for slide in prs.slides:
        tb = slide.shapes.add_textbox(Inches(0.3), Inches(0.08), prs.slide_width - Inches(0.6), Inches(0.4))
        p = tb.text_frame.paragraphs[0]
        p.text = DO_NOT_SEND
        p.font.size, p.font.bold = Pt(14), True
        p.font.color.rgb = RGBColor(0xB4, 0x53, 0x2A)
    prs.save(path)
