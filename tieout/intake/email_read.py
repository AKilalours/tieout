"""Pull the stated facts out of a seller email. Every fact keeps the exact words it came from."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from email import policy
from email.parser import BytesParser
from pathlib import Path


@dataclass
class EmailFact:
    key: str
    value: Decimal | int
    quote: str


PATTERNS = [
    ("asking_price", re.compile(r"asking \$([\d,]+(?:\.\d+)?)\s*(million|m)?", re.I)),
    ("closing_days", re.compile(r"within (\d+) days", re.I)),
    ("stated_avg_rent", re.compile(r"average (?:in-place )?rent is \$([\d,]+)", re.I)),
    ("stated_occupancy", re.compile(r"(fully occupied|occupancy is (\d+(?:\.\d+)?)%)", re.I)),
]


def read(path: Path) -> tuple[str, list[EmailFact]]:
    msg = BytesParser(policy=policy.default).parse(path.open("rb"))
    body = msg.get_body(preferencelist=("plain",)).get_content()
    facts: list[EmailFact] = []
    for key, pat in PATTERNS:
        m = pat.search(body)
        if not m:
            continue
        if key == "asking_price":
            v = Decimal(m[1].replace(",", ""))
            value = v * 1_000_000 if m[2] else v
        elif key == "stated_occupancy":
            value = Decimal(1) if m[1].lower() == "fully occupied" else Decimal(m[2]) / 100
        elif key == "closing_days":
            value = int(m[1])
        else:
            value = Decimal(m[1].replace(",", ""))
        facts.append(EmailFact(key, value, m[0]))
    return body, facts
