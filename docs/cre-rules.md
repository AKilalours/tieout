# Real estate rules

Plain-language definitions first, then the one worked example that `tests/test_rules.py` checks to the cent.

## The income waterfall

Think of a building as a shop. Rent is the price tag, empty units are unsold stock, expenses are what it costs to keep the doors open, and what is left is the profit the building earns before any loan.

| Term | Meaning | Formula |
|---|---|---|
| Gross potential rent (GPR) | Rent if every unit were leased all year | sum of rent-roll rents x 12 |
| Vacancy loss | Rent lost to empty units | rent of vacant units x months vacant |
| Credit loss | Rent billed but never collected | from the operating statement |
| Other income | Laundry, parking, fees | from the operating statement |
| Effective gross income (EGI) | What the building actually takes in | GPR - vacancy - credit loss + other income |
| Operating expenses | Taxes, insurance, utilities, repairs, payroll, management | never includes loan payments, capital projects or depreciation |
| Net operating income (NOI) | The building's yearly profit before debt | EGI - operating expenses |

## Value and debt

| Term | Meaning | Formula |
|---|---|---|
| Cap rate | Yearly return if you paid cash | NOI / price |
| Implied value | Price that matches a market cap rate | NOI / cap rate |
| Price per unit | Price compared across buildings | price / units |
| Gross rent multiplier | Quick price check | price / GPR |
| Expense ratio | Share of income eaten by costs | operating expenses / EGI |
| Annual debt service | Twelve monthly loan payments | L r / (1 - (1 + r)^-n) x 12, r monthly rate, n months |
| DSCR | Can NOI pay the loan? | NOI / annual debt service |
| Debt yield | Lender's return on the loan if they took the building | NOI / loan |

## Worked example: a 48-unit Brooklyn walk-up

| Line | Amount |
|---|---|
| GPR: 48 units x $2,000 x 12 | $1,152,000 |
| Vacancy: 3 units empty all year | -$72,000 |
| Credit loss: 1% of GPR | -$11,520 |
| Other income | +$18,000 |
| **EGI** | **$1,086,480** |
| Operating expenses (40% of EGI) | -$434,592 |
| **NOI** | **$651,888** |
| Value at a 5.5% cap rate | $11,852,509.09 |
| Price per unit | $246,927.27 |
| Loan $7,000,000 at 6.5%, 30 years: debt service | about $530,937 a year |
| DSCR | 1.23 |
| Debt yield | 9.31% |

## Sanity checks a reviewer would make

Flagged for review, never silently changed (`tieout/cre/checks.py`):

- Cap rate outside 2% to 12%
- Expense ratio outside 25% to 65%
- DSCR below 1.25 (one floor in code: `MIN_DSCR` in tieout/cre/checks.py)
- Rent roll unit count differs from the public building record (blocks the deck until resolved)

Ranges are starting points for NYC multifamily and will be reviewed with practicing analysts.
