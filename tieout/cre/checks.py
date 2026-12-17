"""Sanity checks a senior analyst would run by eye.

These do not raise. They return findings, because a strange number is something a
reviewer should see, not something that stops the pipeline. The tie-out checker will
collect these into the review sheet.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

Severity = Literal["info", "warn", "block"]

# Plausible ranges for NYC multifamily. Outside them is not wrong, only worth a look.
CAP_RATE_RANGE = (Decimal("0.02"), Decimal("0.12"))
EXPENSE_RATIO_RANGE = (Decimal("0.25"), Decimal("0.65"))
# One floor for the checker, the wording and the chart. Agency multifamily loans commonly
# size to 1.25x; some lenders go to 1.20x. We use the stricter one.
MIN_DSCR = Decimal("1.25")


class Finding(BaseModel):
    rule: str
    severity: Severity
    message: str


def check_cap_rate(rate: Decimal) -> list[Finding]:
    lo, hi = CAP_RATE_RANGE
    if lo <= rate <= hi:
        return []
    return [Finding(rule="cap_rate_range", severity="warn",
                    message=f"cap rate {rate:.2%} is outside {lo:.0%} to {hi:.0%}")]


def check_expense_ratio(ratio: Decimal) -> list[Finding]:
    lo, hi = EXPENSE_RATIO_RANGE
    if lo <= ratio <= hi:
        return []
    return [Finding(rule="expense_ratio_range", severity="warn",
                    message=f"expense ratio {ratio:.1%} is outside {lo:.0%} to {hi:.0%}")]


def check_dscr(value: Decimal) -> list[Finding]:
    if value >= MIN_DSCR:
        return []
    return [Finding(rule="dscr_floor", severity="warn",
                    message=f"DSCR {value:.2f} is below the common lender floor of {MIN_DSCR}")]


def check_unit_count(rent_roll_units: int, record_units: int | None) -> list[Finding]:
    """Rent roll unit count must match the public building record when we have one."""
    if record_units is None or rent_roll_units == record_units:
        return []
    return [Finding(rule="unit_count_mismatch", severity="block",
                    message=f"rent roll lists {rent_roll_units} units, building record says "
                            f"{record_units}")]
