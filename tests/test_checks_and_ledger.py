from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from tieout.cre.checks import check_cap_rate, check_dscr, check_expense_ratio, check_unit_count
from tieout.ledger import Citation, Fact


def test_normal_values_raise_no_findings():
    assert check_cap_rate(D("0.055")) == []
    assert check_expense_ratio(D("0.40")) == []
    assert check_dscr(D("1.25")) == []
    assert check_unit_count(48, 48) == []
    assert check_unit_count(48, None) == []


def test_odd_values_are_flagged_not_raised():
    assert check_cap_rate(D("0.15"))[0].rule == "cap_rate_range"
    assert check_expense_ratio(D("0.10"))[0].rule == "expense_ratio_range"
    assert check_dscr(D("1.05"))[0].severity == "warn"
    assert check_unit_count(49, 48)[0].severity == "block"


def test_fact_needs_a_real_citation():
    cell = Citation(kind="xlsx", file="rent_roll.xlsx", sheet="Units", cell="H52")
    fact = Fact(key="gross_potential_rent", value=D(1152000), unit="usd_per_year",
                citation=cell, extracted_by="intake", confidence=0.98)
    assert fact.citation.cell == "H52"

    with pytest.raises(ValidationError):
        Citation(kind="xlsx", file="rent_roll.xlsx")          # no sheet or cell
    with pytest.raises(ValidationError):
        Citation(kind="pdf", file="t12.pdf")                  # no page
    with pytest.raises(ValidationError):
        Citation(kind="computed", file="ledger", formula="egi - opex")  # no inputs


def test_fact_keys_are_snake_case():
    c = Citation(kind="email", file="thread.eml", quote="asking $12.5M")
    with pytest.raises(ValidationError):
        Fact(key="Asking Price", value=D(12_500_000), unit="usd", citation=c,
             extracted_by="intake", confidence=0.9)
