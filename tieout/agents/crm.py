"""Each fictional firm's buyer list. People and companies here are invented for the demo;
contact details use reserved example domains so nothing can ever be sent to a real person."""

from __future__ import annotations

import random

FIRST = ["Maya", "Daniel", "Priya", "Marcus", "Elena", "Jonah", "Aisha", "Theo", "Lena", "Omar",
         "Grace", "Victor", "Nadia", "Samuel", "Ruth", "Kenji", "Leila", "Owen", "Ivy", "Rafael"]
LAST = ["Alder", "Brook", "Cove", "Dale", "Ellison", "Fenwick", "Garrow", "Hale", "Ivers", "Juno",
        "Keel", "Larch", "Moor", "Nash", "Orrin", "Pike", "Quill", "Rowe", "Slate", "Thorne"]
FIRM_WORDS = ["Harbor", "Granite", "Linden", "Meridian", "Cobble", "Ironbound", "Bluestone",
              "Westway", "Fulton", "Atlas"]
STYLES = ["value-add, renovates units as they turn", "long-term hold, prefers stabilized income",
          "1031 exchange buyer on a deadline", "family office, conservative leverage",
          "first-time multifamily buyer, needs hand-holding"]


def buyers(firm: str, n: int = 30) -> list[dict]:
    rng = random.Random(f"crm-{firm}")
    out = []
    for i in range(n):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        company = f"{rng.choice(FIRM_WORDS)} {rng.choice(['Capital', 'Partners', 'Holdings', 'Realty'])}"
        lo = rng.choice([8, 10, 15, 20, 30])
        out.append({
            "id": f"{firm}-b{i + 1:02d}", "name": f"{first} {last}", "company": company,
            "email": f"{first.lower()}.{last.lower()}@{company.split()[0].lower()}.example.com",
            "boroughs": rng.sample(["MN", "BK", "QN", "BX", "SI"], rng.randint(1, 3)),
            "min_units": lo, "max_units": lo * rng.choice([3, 4, 6]),
            "max_price": rng.choice([8, 12, 20, 35, 60]) * 1_000_000,
            "style": rng.choice(STYLES), "last_deal_note": rng.choice(
                ["bought a 24-unit walk-up last spring", "passed on two deals over price",
                 "asked to see more stabilized buildings", "closed a 1031 exchange in March",
                 "new relationship, met at a conference"]),
        })
    return out


def match(deal: dict, people: list[dict]) -> list[dict]:
    """Buyers whose stated criteria fit this deal."""
    return [b for b in people if deal["borough"] in b["boroughs"]
            and b["min_units"] <= deal["units"] <= b["max_units"]
            and deal["asking_price"] <= b["max_price"]]
