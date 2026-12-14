"""Commercial real estate math, written once and tested.

Every number in a deliverable is computed here or by a workbook formula that mirrors
this code. A language model never does arithmetic: it reads and writes text, and
arithmetic it gets wrong looks exactly like arithmetic it gets right.

All money is Decimal dollars; rates are Decimal fractions (0.055 means 5.5%).
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

ZERO = Decimal("0")


class OperatingStatement(BaseModel):
    """One year of a property's income and expenses, annual dollars.

    gross_potential_rent: rent if every unit were leased at its rent-roll rent all year.
    vacancy_loss: rent not collected because units sat empty.
    credit_loss: rent billed but not collected (bad debt, concessions).
    other_income: laundry, parking, fees.
    operating_expenses: taxes, insurance, utilities, repairs, payroll, management.
        Excludes debt service, capital spending and depreciation, by definition of NOI.
    """

    gross_potential_rent: Decimal = Field(ge=0)
    vacancy_loss: Decimal = Field(default=ZERO, ge=0)
    credit_loss: Decimal = Field(default=ZERO, ge=0)
    other_income: Decimal = Field(default=ZERO, ge=0)
    operating_expenses: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def _losses_fit_inside_rent(self) -> OperatingStatement:
        if self.vacancy_loss + self.credit_loss > self.gross_potential_rent:
            raise ValueError("vacancy and credit loss exceed gross potential rent")
        return self


def effective_gross_income(s: OperatingStatement) -> Decimal:
    """EGI = gross potential rent - vacancy loss - credit loss + other income."""
    return s.gross_potential_rent - s.vacancy_loss - s.credit_loss + s.other_income


def net_operating_income(s: OperatingStatement) -> Decimal:
    """NOI = EGI - operating expenses. Can be negative; that is a fact, not an error."""
    return effective_gross_income(s) - s.operating_expenses


def expense_ratio(s: OperatingStatement) -> Decimal:
    """Operating expenses as a share of EGI."""
    egi = effective_gross_income(s)
    if egi <= 0:
        raise ValueError("expense ratio undefined when EGI is not positive")
    return s.operating_expenses / egi


def cap_rate(noi: Decimal, price: Decimal) -> Decimal:
    """Capitalization rate = NOI / price."""
    if price <= 0:
        raise ValueError("price must be positive")
    return noi / price


def value_at_cap_rate(noi: Decimal, rate: Decimal) -> Decimal:
    """Implied value = NOI / cap rate."""
    if rate <= 0:
        raise ValueError("cap rate must be positive")
    return noi / rate


def price_per_unit(price: Decimal, units: int) -> Decimal:
    if units <= 0:
        raise ValueError("units must be positive")
    return price / Decimal(units)


def gross_rent_multiplier(price: Decimal, gross_potential_rent: Decimal) -> Decimal:
    """GRM = price / gross potential rent."""
    if gross_potential_rent <= 0:
        raise ValueError("gross potential rent must be positive")
    return price / gross_potential_rent


def annual_debt_service(loan: Decimal, annual_rate: Decimal, amortization_years: int) -> Decimal:
    """Twelve level monthly payments on a fully amortizing loan.

    payment = L * r / (1 - (1 + r) ** -n), with r the monthly rate and n the months.
    A zero rate means straight principal repayment.
    """
    if loan < 0 or annual_rate < 0 or amortization_years <= 0:
        raise ValueError("loan and rate must be non-negative, amortization positive")
    n = amortization_years * 12
    if annual_rate == 0:
        return loan / Decimal(amortization_years)
    r = annual_rate / Decimal(12)
    monthly = loan * r / (Decimal(1) - (Decimal(1) + r) ** -n)
    return monthly * Decimal(12)


def dscr(noi: Decimal, debt_service: Decimal) -> Decimal:
    """Debt service coverage ratio = NOI / annual debt service."""
    if debt_service <= 0:
        raise ValueError("debt service must be positive")
    return noi / debt_service


def debt_yield(noi: Decimal, loan: Decimal) -> Decimal:
    """Debt yield = NOI / loan amount."""
    if loan <= 0:
        raise ValueError("loan must be positive")
    return noi / loan
