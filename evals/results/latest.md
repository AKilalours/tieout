# Eval results (40 deals)

- Extraction accuracy, all fields: **97.9%**
- Workbook math matches the tested formulas: **240/240**
- Decks with every number traced: **40/40**
- Planted errors caught: **8/8**, false alarms: **0**
- Deals where intake reported an unreadable line: **4** (+2 disagreements that follow from it)
- Deals with a wrong value and nothing flagged: **0**
- Median seconds per deal: **0.68**

| Layout | Field accuracy |
|---|---|
| clean | 100.0% |
| extra_tabs_offset | 100.0% |
| merged_headers_subtotals | 100.0% |
| renamed_columns | 100.0% |
| scanned_pdf | 86.1% |
| text_pdf | 100.0% |

## Misses

| Deal | What | Got | Expected |
|---|---|---|---|
| deal_06 | monthly_in_place_total | 119375 | 118975 |
| deal_06 | monthly_market_total | 166874 | 166917 |
| deal_18 | unit_count | 10 | 11 |
| deal_18 | occupied_count | 9 | 10 |
| deal_18 | monthly_in_place_total | 27488 | 30214 |
| deal_18 | monthly_market_total | 40216 | 43872 |
| deal_24 | unit_count | 42 | 45 |
| deal_24 | occupied_count | 39 | 42 |
| deal_24 | monthly_in_place_total | 80326 | 87130 |
| deal_24 | monthly_market_total | 115915 | 123883 |
