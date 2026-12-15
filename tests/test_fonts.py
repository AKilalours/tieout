"""R9 (Dec 15 2026): the scanned rent rolls opened /usr/share/fonts/..., a Linux-only path, so seven
data-build tests errored on macOS while CI (Linux) stayed green. The font now ships in the package."""

import hashlib
import re
from pathlib import Path

import pytest

from tieout.data import render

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


@pytest.mark.skipif(not Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").exists(),
                    reason="only where the system copy exists")
def test_bundled_font_is_byte_identical_to_the_ci_system_font():
    sys_dir = Path("/usr/share/fonts/truetype/dejavu")
    for name in PINNED:
        assert (sys_dir / name).read_bytes() == (render.FONT_DIR / name).read_bytes(), name
