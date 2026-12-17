"""What a model may refer to, as ready-made tokens, and what it may know, as words.

Prompt v1 showed models the formatted values and asked them not to type numbers; both local
models typed them anyway (0 of 32 drafts valid). v2 gives tokens to copy and describes the
deal in words, so there is no figure in the prompt to copy.
"""

from __future__ import annotations

from tieout.cre.checks import MIN_DSCR

TOKENS = [
    ("homes", "units", "count"), ("occupancy", "occupancy", "pct"),
    ("vacant homes", "vacant", "count"), ("net operating income", "noi", "usd"),
    ("asking price", "asking_price", "usd"), ("price per home", "price_per_unit", "usd"),
    ("cap rate", "cap_rate", "pct"), ("expense ratio", "expense_ratio", "pct"),
    ("year built", "year_built", "year"), ("median price per home of recorded nearby sales",
                                           "comps_median_ppu", "usd"),
    ("debt service coverage", "dscr", "mult"),
]


def tokens(values: dict) -> dict[str, str]:
    return {label: f"{{{key}|{kind}}}" for label, key, kind in TOKENS if values.get(key) is not None}


def in_words(values: dict) -> dict[str, str]:
    """How the deal looks, without a single figure."""
    out = {}
    occ = values.get("occupancy")
    if occ is not None:
        out["occupancy"] = "full" if occ >= 0.99 else "very high" if occ >= 0.95 else (
            "healthy" if occ >= 0.9 else "room to lease up")
    er = values.get("expense_ratio")
    if er is not None:
        out["expenses"] = "lean" if er < 0.35 else "typical" if er < 0.5 else "heavy"
    vs = values.get("ask_vs_comps")
    if vs is not None:
        out["price vs recorded sales"] = ("below the median" if vs < -0.05 else "near the median"
                                          if vs <= 0.05 else "above the median")
    yb = values.get("year_built")
    if yb:
        out["age"] = "prewar" if yb < 1945 else "postwar" if yb < 1980 else "newer construction"
    dscr = values.get("dscr")
    if dscr is not None:
        out["financing"] = "comfortable" if dscr >= float(MIN_DSCR) else "tight at the assumed loan"
    return out
