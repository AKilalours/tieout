# Data spec, v1

Two kinds of data, kept apart on purpose.

| Kind | What | Why |
|---|---|---|
| Real, public | NYC Department of Finance rolling sales; NYC PLUTO building records | Real comps and real buildings; anyone can re-download them |
| Generated, with answer keys | Rent rolls, operating statements, seller email threads | Real ones are private. Generating them lets every extraction and calculation be scored exactly |

Exact dataset identifiers and download URLs are recorded in `data/public/SOURCES.md` in Phase 1, with the date pulled.

## Deal pack

One folder per deal under `data/deals/<deal_id>/`:

| File | Contents |
|---|---|
| `rent_roll.xlsx` or `.pdf` | One row per unit: unit, beds, baths, sqft, status (occupied or vacant), lease start, lease end, in-place monthly rent, market monthly rent |
| `t12.xlsx` or `.pdf` | Twelve months of income lines (rent, vacancy, credit loss, other income) and expense lines (taxes, insurance, utilities, repairs, payroll, management, other) |
| `thread.eml` | 3 to 8 emails with the seller: asking price, timing, facts that may contradict the documents |
| `answer_key.json` | Every ledger fact with its true value and true source location, plus the list of planted errors |

Each deal is built on a real PLUTO building (address, units, year built, square feet), so unit counts can be checked against the public record.

## Layouts

Intake must work regardless of template. Every deal uses one of six layouts:

1. Clean table, standard column names
2. Different column names ("Apt", "Contract Rent", "Lease Exp")
3. Merged header cells and a totals row in the middle
4. Extra tabs and notes above the table
5. Text PDF
6. Scanned-style PDF (image only, needs OCR)

## Planted errors

About 20% of deals carry one or two known traps, listed in the answer key:

- A unit listed twice
- An expense from the wrong year in the T-12
- A rent in the email that disagrees with the rent roll
- A vacancy count in the email that disagrees with the rent roll
- Unit count that differs from the building record

The checker's catch rate is measured against this list.

## Firm templates

Two fictional brokerages, each with its own workbook template (different tab names and layout) and deck template (colors, fonts, slide order). Outputs must follow the firm's template, not ours.

## Limits

- Generated documents are cleaner than real ones in ways we cannot fully predict. Results on them are reported as such.
- No real person's data. Buyer lists use public entity names from sales records only, never contact details.
- No third-party offering memos are copied or redistributed.
