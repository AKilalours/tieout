# Public data sources

| Dataset | Publisher | Open Data id | Page |
|---|---|---|---|
| NYC Citywide Rolling Calendar Sales | NYC Department of Finance | usep-8jbt | https://data.cityofnewyork.us/City-Government/NYC-Citywide-Rolling-Calendar-Sales/usep-8jbt |
| Primary Land Use Tax Lot Output (PLUTO) | NYC Department of City Planning | 64uk-42ks | https://data.cityofnewyork.us/d/64uk-42ks |

Downloaded by `scripts/fetch_public_data.sh`; the pull time is written to `raw/PULLED_AT`.
Raw files are not committed. The small prepared files in this folder are, so every result can be reproduced.

## Buildings with rent-stabilized units
NYS Homes and Community Renewal building registration file (2025), as published per borough by the NYC Rent Guidelines Board: https://rentguidelinesboard.cityofnewyork.us/resources/rent-stabilized-building-lists/
Downloaded by `scripts/fetch_rent_stabilized.sh`; parsed to `rent_stabilized.csv` (BBL, zip, the list's line). The list names buildings with at least one stabilized unit, not which units.
