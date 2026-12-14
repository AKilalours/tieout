"""Shared check for any model-written text that will reach a client."""

from __future__ import annotations

import re

PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)\|([a-z0-9]+)\}")
# Figures written as words carry a number just as much as digits do.
NUMBER_WORDS = re.compile(
    r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|"
    r"ninety|hundred|thousand|million|billion|dozen|half|percent)(-\w+)?\b", re.I)
FORMATS = {"usd", "pct", "pct2", "mult", "count", "year"}


def problems(text: str, allowed: set[str], literals: list[str] | None = None) -> list[str]:
    """Why this text may not be used; empty means it may.

    literals: exact strings that may appear with digits in them, such as the property's own
    address ("632 Sterling Place"). They are names, not figures.
    """
    for lit in sorted(literals or [], key=len, reverse=True):
        if lit:
            text = text.replace(lit, "")
    # A figure the model was given as a fact (a buyer's "24-unit walk-up") is an echo, not an
    # invention. Only digit runs that appear in those given facts are allowed.
    for run in sorted({r for lit in literals or [] for r in re.findall(r"\d[\d,]*", lit)}, key=len,
                      reverse=True):
        text = re.sub(rf"(?<![\d,]){re.escape(run)}(?![\d,])", "", text)
    out = []
    for key, kind in PLACEHOLDER.findall(text):
        if key not in allowed:
            out.append(f"unknown value {{{key}}}")
        if kind not in FORMATS:
            out.append(f"unknown format |{kind}")
    plain = PLACEHOLDER.sub("", text)
    if re.search(r"\d", plain):
        out.append("contains a typed number; use a placeholder")
    words = NUMBER_WORDS.findall(plain)
    if words:
        out.append("contains a number written as a word (" + "".join(words[0]) + "); use a placeholder")
    bare = re.findall(r"\{([a-z0-9_]+)\}", text)
    if bare:
        out.append("placeholder without a format: " + ", ".join(f"{{{b}}}" for b in bare[:3]))
    elif re.search(r"\{[^}]*\}", PLACEHOLDER.sub("", text)):
        out.append("malformed placeholder")
    return out
