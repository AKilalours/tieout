"""Words people use for the same column. Matching is on normalized text."""

import re

RENT_ROLL_COLUMNS = {
    "unit": ["unit", "apt", "apt #", "apartment", "unit #", "unit no"],
    "beds": ["beds", "br", "bedrooms", "bed", "bd"],
    "baths": ["baths", "ba", "bath", "bathrooms"],
    "sqft": ["sqft", "sf", "size (sf)", "square feet", "size", "sq ft"],
    "status": ["status", "occ.", "occ", "occupancy"],
    "lease_start": ["lease start", "move-in", "move in", "start", "lease from"],
    "lease_end": ["lease end", "lease exp", "expiration", "end", "lease to"],
    "in_place_rent": ["current rent", "contract rent", "in-place rent", "in place rent", "rent",
                      "actual rent"],
    "market_rent": ["market rent", "mkt rent", "market", "asking rent"],
}

T12_LINES = {
    "Gross Potential Rent": ["gross potential rent", "gpr", "rental income", "potential rent"],
    "Vacancy Loss": ["vacancy loss", "vacancy", "less vacancy"],
    "Credit Loss": ["credit loss", "bad debt", "collection loss"],
    "Other Income": ["other income", "misc income", "ancillary income"],
    "Real Estate Taxes": ["real estate taxes", "property taxes", "re taxes", "taxes"],
    "Insurance": ["insurance"],
    "Utilities": ["utilities", "utility"],
    "Repairs and Maintenance": ["repairs and maintenance", "r&m", "repairs", "maintenance"],
    "Payroll": ["payroll", "salaries", "super"],
    "Other": ["other", "other expenses", "general and administrative", "g&a"],
    "Management Fee": ["management fee", "management", "mgmt fee"],
}
T12_REPORTED_TOTALS = {
    "egi": ["effective gross income", "egi", "total income"],
    "opex": ["total operating expenses", "total expenses", "opex"],
    "noi": ["net operating income", "noi"],
}
INCOME_LINES = ["Gross Potential Rent", "Vacancy Loss", "Credit Loss", "Other Income"]


def norm(s: object) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def match(text: object, table: dict[str, list[str]]) -> str | None:
    t = norm(text)
    if not t:
        return None
    for key, words in table.items():
        if t in words:
            return key
    return None
