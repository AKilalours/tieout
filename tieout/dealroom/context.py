"""Turn a long deal-room thread into current facts and a small context a model can use.

What goes in, what stays out, and why:
  out   quoted replies          the words below "On ... wrote:" repeat old figures
  out   other people's numbers  a buyer's offer or a past listing price is not the ask
  out   noise                   tours, NDAs, scheduling carry no deal facts
  in    the seller side only    only ownership's representative states the deal's terms
  in    the latest statement    a later message from the seller replaces an earlier one
Every kept fact points at the message it came from, and every dropped message says why.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal

from tieout.dealroom.thread import SELLER, Message

MONEY = r"\$([\d,]+(?:\.\d+)?)(M)?"
FACTS = {
    "asking_price": re.compile(r"asking(?: price)?(?: is)?(?: now)? " + MONEY, re.I),
    "real_estate_taxes": re.compile(r"taxes[^$]{0,40}" + MONEY, re.I),
    "stated_occupancy": re.compile(r"occupancy is (?:now )?(\d+)%", re.I),
    "offers_due": re.compile(r"(?:call for offers is|offers are (?:now )?due) ([A-Z][a-z]+ \d{1,2})", re.I),
}
QUOTE = re.compile(r"\n\s*On .{0,60}wrote:\n.*", re.S)


def _value(key: str, m: re.Match, year: int):
    if key in ("asking_price", "real_estate_taxes"):
        v = Decimal(m[1].replace(",", ""))
        return int(v * 1_000_000) if m[2] else int(v)
    if key == "stated_occupancy":
        return round(int(m[1]) / 100, 2)
    return datetime.strptime(f"{m[1]} {year}", "%B %d %Y").strftime("%Y-%m-%d")


def own_words(body: str) -> str:
    return QUOTE.sub("", body)


def tokens(text: str) -> int:
    return max(1, len(text) // 4)  # a rough count is enough to compare context sizes


def resolve(messages: list[Message]) -> dict:
    """Current value of each fact, with the message it came from, plus why each message was dropped."""
    facts, dropped = {}, {}
    for m in sorted(messages, key=lambda x: x.date):
        text = own_words(m.body)
        found = {k: p.search(text) for k, p in FACTS.items()}
        found = {k: x for k, x in found.items() if x}
        if m.role != SELLER:
            dropped[m.id] = ("names a number, but not on behalf of ownership" if found or "$" in text
                             else "no deal facts")
            continue
        if not found:
            dropped[m.id] = "no deal facts"
            continue
        for k, x in found.items():
            prev = facts.get(k)
            facts[k] = {"value": _value(k, x, m.date.year), "message": m.id, "quote": x[0],
                        "date": m.date.isoformat(), "replaces": prev["message"] if prev else None}
    used = {f["message"] for f in facts.values()}
    for m in messages:
        if m.role == SELLER and m.id not in used and m.id not in dropped:
            dropped[m.id] = "superseded by a later message from ownership"
    return {"facts": facts, "dropped": dropped}


def pack(messages: list[Message], resolved: dict, budget: int = 400) -> dict:
    """The context a model would get: only the messages that set a current fact, within a budget."""
    keep = sorted({f["message"] for f in resolved["facts"].values()})
    by_id = {m.id: m for m in messages}
    parts, used = [], 0
    for mid in keep:
        m = by_id[mid]
        line = f"[{mid} · {m.sender} · {m.date:%Y-%m-%d}] {own_words(m.body)}"
        if used + tokens(line) > budget:
            break
        parts.append(line)
        used += tokens(line)
    full = sum(tokens(f"[{m.id} · {m.sender}] {m.body}") for m in messages)
    return {"text": "\n".join(parts), "tokens": used, "full_thread_tokens": full,
            "messages_in": len(parts), "messages_total": len(messages)}


def naive(messages: list[Message]) -> dict:
    """The obvious approach, for comparison: the same patterns over the whole thread, every sender
    and every quoted reply included, the last match wins."""
    out = {}
    for m in sorted(messages, key=lambda x: x.date):
        for k, p in FACTS.items():
            for x in p.finditer(m.body):
                out[k] = {"value": _value(k, x, m.date.year), "message": m.id}
    return out
