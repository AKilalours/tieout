"""The true state of one generated deal, before any document is rendered.

Documents are rendered from this truth; planted errors change a document, never the
truth, and each one is recorded so the checker can be scored against it.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from tieout.data import assumptions as A

BOROUGH_CODES = {"1": "MN", "2": "BX", "3": "BK", "4": "QN", "5": "SI",
                 "MN": "MN", "BX": "BX", "BK": "BK", "QN": "QN", "SI": "SI"}
MONTHS = 12


def money(x: Decimal | float | int) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Building:
    """A real building from PLUTO."""

    bbl: str
    borough: str
    address: str
    zipcode: str
    bldgclass: str
    units: int
    res_area_sqft: int
    year_built: int
    floors: int


@dataclass
class Unit:
    unit: str
    beds: int
    baths: Decimal
    sqft: int
    occupied: bool
    lease_start: date | None
    lease_end: date | None
    in_place_rent: Decimal  # monthly; 0 when vacant
    market_rent: Decimal    # monthly


@dataclass
class T12:
    months: list[date]
    income: dict[str, list[Decimal]]
    expenses: dict[str, list[Decimal]]

    def total(self, lines: dict[str, list[Decimal]], name: str) -> Decimal:
        return sum(lines[name], Decimal(0))

    @property
    def total_income(self) -> Decimal:
        return sum((self.total(self.income, k) for k in self.income), Decimal(0))

    @property
    def total_expenses(self) -> Decimal:
        return sum((self.total(self.expenses, k) for k in self.expenses), Decimal(0))

    @property
    def noi(self) -> Decimal:
        return self.total_income - self.total_expenses


@dataclass
class Deal:
    deal_id: str
    building: Building
    firm: str
    as_of: date
    units: list[Unit]
    t12: T12
    asking_price: Decimal
    closing_days: int
    planted_errors: list[dict] = field(default_factory=list)


def _pick_beds(rng: random.Random) -> int:
    r, acc = rng.random(), 0.0
    for beds, share in A.BED_MIX.items():
        acc += share
        if r <= acc:
            return beds
    return 1


def _unit_label(i: int, floors: int, units: int) -> str:
    per_floor = max(1, -(-units // max(floors, 1)))
    floor, pos = divmod(i, per_floor)
    return f"{floor + 1}{'ABCDEFGHJKLMNPQRSTUVWXYZ'[pos % 23]}"


def build_deal(building: Building, deal_id: str, firm: str, seed: int,
               as_of: date = date(2026, 11, 30)) -> Deal:
    rng = random.Random(seed)
    boro = BOROUGH_CODES[building.borough]
    pre_1974 = 0 < building.year_built < 1974
    share_lo, share_hi = A.IN_PLACE_SHARE_PRE_1974 if pre_1974 else A.IN_PLACE_SHARE_LATER
    avg_sqft = max(350, building.res_area_sqft // max(building.units, 1))
    n_vacant = max(0, round(building.units * rng.uniform(*A.VACANCY_SHARE)))
    vacant_idx = set(rng.sample(range(building.units), n_vacant))

    units: list[Unit] = []
    for i in range(building.units):
        beds = _pick_beds(rng)
        market = money(A.BASE_RENT[boro][beds] * Decimal(str(rng.uniform(*A.MARKET_RENT_NOISE))))
        occupied = i not in vacant_idx
        if occupied:
            in_place = money(market * Decimal(str(rng.uniform(share_lo, share_hi))))
            start = date(as_of.year - rng.randint(0, 6), rng.randint(1, 12), 1)
            end = date(max(start.year + 1, as_of.year + rng.randint(0, 1)), start.month, 1)
            if end <= as_of:
                end = date(as_of.year + 1, start.month, 1)
        else:
            in_place, start, end = Decimal(0), None, None
        units.append(Unit(
            unit=_unit_label(i, building.floors, building.units), beds=beds,
            baths=Decimal("1") if beds < 2 else Decimal(rng.choice(["1", "1.5", "2"])),
            sqft=int(avg_sqft * (0.6 + 0.25 * beds) * rng.uniform(0.9, 1.1)),
            occupied=occupied, lease_start=start, lease_end=end,
            in_place_rent=in_place, market_rent=market))

    t12 = _build_t12(units, as_of, rng)
    cap = Decimal(str(rng.uniform(*A.ASKING_CAP_RATE)))
    step = Decimal(A.PRICE_ROUNDING)
    asking = (t12.noi / cap / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * step
    return Deal(deal_id=deal_id, building=building, firm=firm, as_of=as_of, units=units,
                t12=t12, asking_price=asking, closing_days=rng.choice([30, 45, 60, 90]))


def _build_t12(units: list[Unit], as_of: date, rng: random.Random) -> T12:
    months = []
    y, m = as_of.year, as_of.month
    for _ in range(MONTHS):
        months.insert(0, date(y, m, 1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    n = len(units)
    gpr_month = sum((u.in_place_rent if u.occupied else u.market_rent for u in units), Decimal(0))
    vacancy_month = sum((u.market_rent for u in units if not u.occupied), Decimal(0))
    credit = Decimal(str(rng.uniform(*A.CREDIT_LOSS_SHARE)))
    income: dict[str, list[Decimal]] = {"Gross Potential Rent": [], "Vacancy Loss": [],
                                        "Credit Loss": [], "Other Income": []}
    for _ in months:
        wiggle = Decimal(str(rng.uniform(0.985, 1.0)))
        income["Gross Potential Rent"].append(money(gpr_month * wiggle))
        income["Vacancy Loss"].append(-money(vacancy_month * Decimal(str(rng.uniform(0.8, 1.2)))))
        income["Credit Loss"].append(-money(gpr_month * credit * Decimal(str(rng.uniform(0.7, 1.3)))))
        income["Other Income"].append(money(n * rng.uniform(*A.OTHER_INCOME_PER_UNIT_MONTH)))
    egi = sum((sum(v, Decimal(0)) for v in income.values()), Decimal(0))

    def spread(annual: Decimal) -> list[Decimal]:
        weights = [rng.uniform(0.8, 1.2) for _ in months]
        s = sum(weights)
        parts = [money(annual * Decimal(str(w / s))) for w in weights]
        parts[-1] += money(annual) - sum(parts, Decimal(0))
        return parts

    expenses: dict[str, list[Decimal]] = {
        "Real Estate Taxes": spread(egi * Decimal(str(rng.uniform(*A.REAL_ESTATE_TAX_SHARE_OF_EGI)))),
    }
    for name, (lo, hi) in A.EXPENSE_PER_UNIT_YEAR.items():
        expenses[name] = spread(Decimal(n * rng.uniform(lo, hi)))
    expenses["Management Fee"] = spread(egi * Decimal(str(rng.uniform(*A.MANAGEMENT_SHARE_OF_EGI))))
    return T12(months=months, income=income, expenses=expenses)
