"""Every number the generator invents comes from this file, so each one can be questioned.

Building facts (units, square feet, year built, address) are real, from NYC PLUTO.
Rents, expenses and prices are generated within the ranges below. Ranges are rough
2026 NYC multifamily levels chosen for plausibility, not market research; the comps
agent uses real recorded sales, never these.
"""

from decimal import Decimal as D

# Median asking rent per month by borough and bedrooms (0 = studio).
BASE_RENT = {
    "MN": {0: D(3200), 1: D(4000), 2: D(5200), 3: D(6500)},
    "BK": {0: D(2600), 1: D(3200), 2: D(3900), 3: D(4800)},
    "QN": {0: D(2200), 1: D(2600), 2: D(3200), 3: D(3900)},
    "BX": {0: D(1700), 1: D(2000), 2: D(2400), 3: D(2900)},
    "SI": {0: D(1600), 1: D(1900), 2: D(2300), 3: D(2700)},
}
BED_MIX = {0: 0.15, 1: 0.45, 2: 0.30, 3: 0.10}
MARKET_RENT_NOISE = (0.90, 1.10)

# In-place rent as a share of market. Buildings before 1974 are often rent stabilized.
IN_PLACE_SHARE_PRE_1974 = (0.62, 0.90)
IN_PLACE_SHARE_LATER = (0.88, 1.00)

VACANCY_SHARE = (0.02, 0.08)
CREDIT_LOSS_SHARE = (0.005, 0.02)
OTHER_INCOME_PER_UNIT_MONTH = (15, 40)

# Annual operating expenses.
EXPENSE_PER_UNIT_YEAR = {
    "Insurance": (700, 1100),
    "Utilities": (900, 1500),
    "Repairs and Maintenance": (700, 1200),
    "Payroll": (500, 1000),
    "Other": (200, 400),
}
REAL_ESTATE_TAX_SHARE_OF_EGI = (0.16, 0.24)
MANAGEMENT_SHARE_OF_EGI = (0.03, 0.05)

ASKING_CAP_RATE = (0.045, 0.065)
PRICE_ROUNDING = 50_000

PLANTED_ERROR_SHARE = 0.20
