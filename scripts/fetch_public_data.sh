#!/usr/bin/env bash
# Downloads the two real public datasets TieOut uses, straight from NYC Open Data.
#   1. NYC Citywide Rolling Calendar Sales (Department of Finance), dataset usep-8jbt
#   2. Primary Land Use Tax Lot Output, PLUTO (Department of City Planning), dataset 64uk-42ks
# Only multifamily rentals are kept: building classes C (walk-up) and D (elevator).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=data/public/raw
mkdir -p "$OUT"
BASE=https://data.cityofnewyork.us/resource

echo "Rolling sales: multifamily rentals, sale price above zero..."
curl -sfG "$BASE/usep-8jbt.csv" \
  --data-urlencode '$limit=50000' \
  --data-urlencode "\$where=(building_class_category like '07%' OR building_class_category like '08%' OR building_class_category like '14%') AND sale_price > 0" \
  -o "$OUT/rolling_sales_multifamily.csv"

echo "PLUTO: walk-up and elevator rentals with 10 to 150 homes..."
curl -sfG "$BASE/64uk-42ks.csv" \
  --data-urlencode '$limit=100000' \
  --data-urlencode '$select=bbl,borough,block,lot,address,zipcode,bldgclass,unitsres,unitstotal,bldgarea,resarea,lotarea,numfloors,yearbuilt,latitude,longitude' \
  --data-urlencode "\$where=(starts_with(bldgclass,'C') OR starts_with(bldgclass,'D')) AND unitsres between 10 and 150" \
  -o "$OUT/pluto_multifamily.csv"

date -u +"%Y-%m-%dT%H:%M:%SZ" > "$OUT/PULLED_AT"
wc -l "$OUT"/*.csv
echo "Done. Next: python -m tieout.data.prepare"
