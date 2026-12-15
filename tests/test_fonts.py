"""R9 (Dec 15 2026): the scanned rent rolls opened /usr/share/fonts/..., a Linux-only path, so seven
data-build tests errored on macOS while CI (Linux) stayed green. The font now ships in the package.
R10 (Dec 15 2026): a test compared the bundled font with the runner's system copy; a new runner image
ships another build of the same font, so CI failed though nothing renders with the system copy."""

import hashlib
import re
from pathlib import Path

import pytest

from tieout.data import render
from tieout.data.deal import Building, build_deal
from tieout.data.errors import Rendering

ROOT = Path(__file__).parent.parent
# DejaVu Sans 2.37, the exact files the measured results were produced with (Ubuntu fonts-dejavu-core).
PINNED = {"DejaVuSans.ttf": "ae7b7855e115a5966d8b1b3f80f254ccc117ec86f9965e202ee2940453837280",
          "DejaVuSans-Bold.ttf": "5c1247acef7f2b8522a31742c76d6adcb5569bacc0be7ceaa4dc39dd252ce895"}


def test_scan_fonts_ship_with_the_package_and_are_the_measured_ones():
    for p in (render.FONT, render.FONT_BOLD):
        assert p.is_file() and (ROOT / "tieout") in p.parents, p
        assert hashlib.sha256(p.read_bytes()).hexdigest() == PINNED[p.name], f"{p.name} changed"
    assert render.scan_font().getname() == ("DejaVu Sans", "Book")
    assert render.scan_font(bold=True).getname() == ("DejaVu Sans", "Bold")


def test_no_code_reads_fonts_from_a_system_folder():
    """Would have caught R9 on Linux too: no absolute font path anywhere in the package."""
    system = re.compile(r"/usr/share/fonts|/usr/local/share/fonts|/Library/Fonts|Windows\\+Fonts", re.I)
    bad = [str(p.relative_to(ROOT)) for p in (ROOT / "tieout").rglob("*.py") if system.search(p.read_text())]
    assert not bad, bad


def test_missing_font_fails_with_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "FONT", tmp_path / "DejaVuSans.ttf")
    with pytest.raises(FileNotFoundError, match="git checkout -- tieout/data/fonts"):
        render.scan_font()


def test_scanned_rent_roll_opens_only_the_bundled_fonts(tmp_path, monkeypatch):
    """The scan must not depend on whatever DejaVu build the machine has (CI's changes per image)."""
    opened = []
    real = render.ImageFont.truetype

    def spy(font, *args, **kwargs):
        opened.append(Path(font))
        return real(font, *args, **kwargs)

    monkeypatch.setattr(render.ImageFont, "truetype", spy)
    building = Building(bbl="300001", borough="BK", address="100 Test Street", zipcode="11201",
                        bldgclass="C1", units=12, res_area_sqft=9600, year_built=1931, floors=4)
    deal = build_deal(building, "deal_01", "test", seed=1)
    render.rent_roll(deal, Rendering(deal), 6, tmp_path)
    assert (tmp_path / "rent_roll.pdf").is_file()
    assert opened and {p.name for p in opened} == set(PINNED), opened
    assert all(p.parent == render.FONT_DIR for p in opened), opened
