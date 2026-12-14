"""Clean the raw NYC downloads into two small committed files.

    data/public/buildings.csv   40 real buildings, stratified by borough, picked by a fixed rule
    data/public/sales.csv       recorded multifamily sales (the comps pool)

Run after scripts/fetch_public_data.sh:  python -m tieout.data.prepare
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

RAW = Path("data/public/raw")
OUT = Path("data/public")
PER_BOROUGH = {"BK": 12, "MN": 8, "QN": 8, "BX": 8, "SI": 4}
SALES_BOROUGH = {"1": "MN", "2": "BX", "3": "BK", "4": "QN", "5": "SI"}


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(r"[,$\s]", "", regex=True), errors="coerce")


def _stable_rank(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def prepare_buildings(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df.columns = [c.lower() for c in df.columns]
    for c in ["unitsres", "resarea", "numfloors", "yearbuilt"]:
        df[c] = _num(df[c])
    df = df[(df.unitsres.between(10, 150)) & (df.resarea > 0) & (df.yearbuilt > 1800)
            & (df.numfloors > 0) & df.address.notna()]
    df["bbl"] = df["bbl"].astype(str).str.replace(r"\.0+$", "", regex=True)
    df["zipcode"] = df["zipcode"].astype(str).str.replace(r"\.0+$", "", regex=True)
    df["rank"] = df["bbl"].map(_stable_rank)
    picks = [df[df.borough == b].sort_values("rank").head(n) for b, n in PER_BOROUGH.items()]
    out = pd.concat(picks)[["bbl", "borough", "address", "zipcode", "bldgclass", "unitsres",
                            "resarea", "yearbuilt", "numfloors"]]
    return out.astype({"unitsres": int, "resarea": int, "yearbuilt": int,
                       "numfloors": int}).reset_index(drop=True)


def prepare_sales(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df.columns = [c.lower().strip().replace(" ", "_") for c in df.columns]
    for c in ["sale_price", "residential_units", "gross_square_feet", "year_built"]:
        df[c] = _num(df[c])
    df["borough"] = df["borough"].astype(str).str.strip().map(SALES_BOROUGH)
    df["sale_date"] = pd.to_datetime(df["sale_date"], errors="coerce").dt.date
    df = df[(df.residential_units >= 5) & (df.sale_price >= 500_000)].copy()
    df["price_per_unit"] = (df.sale_price / df.residential_units).round(0)
    # Transfers between related parties show up as tiny prices; drop them.
    df = df[df.price_per_unit >= 50_000]
    keep = ["borough", "neighborhood", "building_class_category", "address", "zip_code",
            "residential_units", "gross_square_feet", "year_built", "sale_price", "sale_date",
            "price_per_unit"]
    return df[keep].sort_values(["borough", "sale_date"]).reset_index(drop=True)


def main() -> None:
    b = prepare_buildings(pd.read_csv(RAW / "pluto_multifamily.csv", dtype=str))
    s = prepare_sales(pd.read_csv(RAW / "rolling_sales_multifamily.csv", dtype=str))
    b.to_csv(OUT / "buildings.csv", index=False)
    s.to_csv(OUT / "sales.csv", index=False)
    print(f"buildings: {len(b)}  sales: {len(s)}")


if __name__ == "__main__":
    main()
