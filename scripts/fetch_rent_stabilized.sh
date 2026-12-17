#!/usr/bin/env bash
# Downloads the state's lists of NYC buildings with rent-stabilized units (one PDF per borough,
# published by the NYC Rent Guidelines Board) and turns them into data/public/rent_stabilized.csv.
# If a file name has changed, download it by hand from the page below into data/public/raw/.
#   https://rentguidelinesboard.cityofnewyork.us/resources/rent-stabilized-building-lists/
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/public/raw
BASE=https://rentguidelinesboard.cityofnewyork.us/wp-content/uploads/2026/11
for b in Manhattan Bronx Brooklyn Queens Staten-Island; do
  f="data/public/raw/2025-DHCR-Bldg-File-$b.pdf"
  [ -s "$f" ] && continue
  curl -sfL -o "$f" "$BASE/2025-DHCR-Bldg-File-$b.pdf" || { rm -f "$f"; echo "Could not download $b: get it from the page above."; }
done
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
$PY -m tieout.data.regulation
