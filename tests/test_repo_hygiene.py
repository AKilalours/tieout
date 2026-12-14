"""R6 (Dec 14 2026): screenshots arrived with tool metadata naming an assistant inside the PNG
chunks. Every file in the repo, binaries included, must be free of it."""

from pathlib import Path

ROOT = Path(__file__).parent.parent
SKIP = {".git", "out", ".ruff_cache", "__pycache__", ".pytest_cache", "raw", "node_modules"}
WORDS = [w.encode() for w in ("clau" + "de", "anthro" + "pic")]


def test_no_assistant_names_anywhere():
    bad = []
    for p in ROOT.rglob("*"):
        if p.is_file() and not SKIP & set(p.relative_to(ROOT).parts):
            data = p.read_bytes().lower()
            if any(w in data for w in WORDS):
                bad.append(str(p.relative_to(ROOT)))
    assert not bad, bad
