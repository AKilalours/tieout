"""One place that turns numbers into deck text, so the checker formats them the same way."""

from __future__ import annotations


def usd(v: float) -> str:
    return f"${round(v):,}"


def pct(v: float, places: int = 1) -> str:
    return f"{v * 100:.{places}f}%"


def mult(v: float) -> str:
    return f"{v:.2f}x"


def count(v: float) -> str:
    return f"{round(v):,}"


def pct2(v: float) -> str:
    return pct(v, 2)


def year(v: float) -> str:
    return str(round(v))


FORMATS = {"usd": usd, "pct": pct, "pct2": pct2, "mult": mult, "count": count, "year": year}
