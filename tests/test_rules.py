"""The worked example in docs/cre-rules.md, as code. If this fails, the doc or the math is wrong."""

from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from tieout.cre import (
    OperatingStatement,
    annual_debt_service,
    cap_rate,
    debt_yield,
    dscr,
    effective_gross_income,
    expense_ratio,
    gross_rent_multiplier,
    net_operating_income,
    price_per_unit,
    value_at_cap_rate,
)


@pytest.fixture
def walkup() -> OperatingStatement:
    # 48 units at $2,000 a month; 3 vacant all year; 1% bad debt; $18,000 laundry and parking.
    gpr = D(48 * 2000 * 12)
    return OperatingStatement(
        gross_potential_rent=gpr,
        vacancy_loss=D(3 * 2000 * 12),
        credit_loss=gpr * D("0.01"),
        other_income=D(18000),
        operating_expenses=D("434592"),
    )


def test_income_waterfall(walkup):
    assert walkup.gross_potential_rent == D(1_152_000)
    assert effective_gross_income(walkup) == D(1_086_480)
    assert net_operating_income(walkup) == D(651_888)
    assert expense_ratio(walkup) == D("0.4")


def test_value_and_cap_rate_are_inverse(walkup):
    noi = net_operating_income(walkup)
    value = value_at_cap_rate(noi, D("0.055"))
    assert round(value, 2) == D("11852509.09")
    assert round(cap_rate(noi, value), 10) == D("0.055")
    assert round(price_per_unit(value, 48), 2) == D("246927.27")
    assert round(gross_rent_multiplier(value, walkup.gross_potential_rent), 4) == D("10.2886")


def test_debt_metrics(walkup):
    noi = net_operating_income(walkup)
    ads = annual_debt_service(D(7_000_000), D("0.065"), 30)
    # $1M at 6.5% over 30 years is $6,320.68 a month, a standard table value.
    assert abs(ads / 12 - D("44244.76")) < D("0.05")
    assert round(dscr(noi, ads), 2) == D("1.23")
    assert round(debt_yield(noi, D(7_000_000)), 4) == D("0.0931")


def test_zero_rate_loan_repays_principal_evenly():
    assert annual_debt_service(D(300_000), D(0), 30) == D(10_000)


def test_noi_can_be_negative():
    s = OperatingStatement(gross_potential_rent=D(100), operating_expenses=D(150))
    assert net_operating_income(s) == D(-50)


@pytest.mark.parametrize(
    "call",
    [
        lambda: cap_rate(D(1), D(0)),
        lambda: value_at_cap_rate(D(1), D(0)),
        lambda: price_per_unit(D(1), 0),
        lambda: dscr(D(1), D(0)),
        lambda: annual_debt_service(D(1), D("0.05"), 0),
    ],
)
def test_impossible_inputs_raise(call):
    with pytest.raises(ValueError):
        call()


def test_losses_cannot_exceed_rent():
    with pytest.raises(ValidationError):
        OperatingStatement(gross_potential_rent=D(100), vacancy_loss=D(80), credit_loss=D(30),
                           operating_expenses=D(0))
