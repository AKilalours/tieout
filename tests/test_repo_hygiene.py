"""R6 (Dec 14 2026): screenshots arrived with tool metadata naming an assistant inside the PNG
chunks. Every file that would be published, binaries included, must be free of it."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent
WORDS = [w.encode() for w in ("clau" + "de", "anthro" + "pic")]


def published_files() -> list[Path]:
    """What git would publish: tracked files plus new ones not ignored. Not .venv, not out/."""
    try:
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout
        return [ROOT / p for p in out.splitlines() if p]
    except (OSError, subprocess.CalledProcessError):
        skip = {".git", "out", ".venv", "__pycache__", ".ruff_cache", ".pytest_cache", "raw"}
        return [p for p in ROOT.rglob("*") if p.is_file() and not skip & set(p.relative_to(ROOT).parts)]


def test_no_assistant_names_anywhere():
    bad = [str(p.relative_to(ROOT)) for p in published_files()
           if p.is_file() and any(w in p.read_bytes().lower() for w in WORDS)]
    assert not bad, bad
