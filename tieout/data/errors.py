"""Planted errors: known traps put into the documents (never the truth) and recorded."""

from __future__ import annotations

import copy
import random
from datetime import date
from decimal import Decimal

from tieout.data.deal import T12, Deal, Unit

ERROR_TYPES = ["duplicate_unit", "missing_units", "stale_month",
               "email_rent_mismatch", "email_occupancy_mismatch"]


class Rendering:
    """What the documents will show. Starts equal to the truth."""

    def __init__(self, deal: Deal):
        self.units: list[Unit] = copy.deepcopy(deal.units)
        self.t12: T12 = copy.deepcopy(deal.t12)
        occ = [u for u in deal.units if u.occupied]
        self.email_occupancy = Decimal(len(occ)) / Decimal(len(deal.units))
        self.email_avg_rent = (sum((u.in_place_rent for u in occ), Decimal(0)) /
                               Decimal(max(len(occ), 1))).quantize(Decimal("1"))
        self.errors: list[dict] = []


def plant(deal: Deal, kind: str, rng: random.Random) -> Rendering:
    r = Rendering(deal)
    if kind == "duplicate_unit":
        u = rng.choice([u for u in r.units if u.occupied])
        r.units.insert(r.units.index(u) + 1, copy.deepcopy(u))
        r.errors.append({"type": kind, "where": "rent_roll", "detail": f"unit {u.unit} listed twice"})
    elif kind == "missing_units":
        gone = rng.sample(range(len(r.units)), 2)
        labels = [r.units[i].unit for i in sorted(gone)]
        r.units = [u for i, u in enumerate(r.units) if i not in gone]
        r.errors.append({"type": kind, "where": "rent_roll",
                         "detail": f"units {', '.join(labels)} missing; building record has "
                                   f"{len(deal.units)} homes"})
    elif kind == "stale_month":
        first, last = r.t12.months[0], r.t12.months[-1]
        r.t12.months[0] = date(last.year - 1, last.month, 1)
        r.errors.append({"type": kind, "where": "t12",
                         "detail": f"column {first:%b %Y} is labelled {r.t12.months[0]:%b %Y}; "
                                   "the statement does not cover 12 consecutive months"})
    elif kind == "email_rent_mismatch":
        true = r.email_avg_rent
        r.email_avg_rent = (true * Decimal("1.08")).quantize(Decimal("1"))
        r.errors.append({"type": kind, "where": "email",
                         "detail": f"email says average rent ${r.email_avg_rent:,}; rent roll "
                                   f"averages ${true:,}"})
    elif kind == "email_occupancy_mismatch":
        r.email_occupancy = Decimal(1)
        r.errors.append({"type": kind, "where": "email",
                         "detail": "email says the building is fully occupied; rent roll shows "
                                   f"{sum(not u.occupied for u in r.units)} vacant units"})
    else:
        raise ValueError(kind)
    return r
