"""Shared check for any model-written text that will reach a client."""

from __future__ import annotations

import re

PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)\|([a-z0-9]+)\}")
FORMATS = {"usd", "pct", "pct2", "mult", "count", "year"}


def problems(text: str, allowed: set[str]) -> list[str]:
    """Why this text may not be used; empty means it may."""
    out = []
    for key, kind in PLACEHOLDER.findall(text):
        if key not in allowed:
            out.append(f"unknown value {{{key}}}")
        if kind not in FORMATS:
            out.append(f"unknown format |{kind}")
    if re.search(r"\d", PLACEHOLDER.sub("", text)):
        out.append("contains a typed number; use a placeholder")
    if re.search(r"\{[^}]*\}", PLACEHOLDER.sub("", text)):
        out.append("malformed placeholder")
    return out
