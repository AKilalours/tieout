"""README numbers come from measured results, never from memory.

    python -m evals.claims --write   fill every <!--claim:key-->...<!--/claim--> from results
    python -m evals.claims --check   fail if any README number differs from results (CI)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

CLAIM = re.compile(r"<!--claim:([a-z0-9_.]+)-->(.*?)<!--/claim-->")


def results() -> dict:
    out = {}
    for name in ("latest", "models", "models_v1", "friction", "dealroom", "calibration"):
        p = Path("evals/results") / f"{name}.json"
        if p.exists():
            out[name] = json.loads(p.read_text())
    return out


def value(key: str, res: dict) -> str:
    cur = res
    for part in key.split("."):
        if isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return "not yet measured"
    if isinstance(cur, float) and cur <= 1:
        return f"{cur:.1%}"
    return str(cur)


def main(mode: str) -> int:
    readme = Path("README.md")
    text, res = readme.read_text(), results()
    fixed = CLAIM.sub(lambda m: f"<!--claim:{m[1]}-->{value(m[1], res)}<!--/claim-->", text)
    if mode == "--write":
        readme.write_text(fixed)
        return 0
    bad = [(m[1], m[2], value(m[1], res)) for m in CLAIM.finditer(text) if m[2] != value(m[1], res)]
    for k, shown, real in bad:
        print(f"README says {shown!r} for {k}; results say {real!r}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "--check"))
