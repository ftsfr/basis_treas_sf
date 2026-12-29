"""
Create the FTSFR standardized dataset for the Treasury cash-futures basis.

Output (long format: unique_id, ds, y):
- ``ftsfr_treasury_sf_basis.parquet``: the column ``basis`` of ``treasury_sf_basis.parquet``
"""

from pathlib import Path

import pandas as pd

from calc_basis_versions import OUTPUT_FILE as BASIS_FILE
from settings import config

DATA_DIR = Path(config("DATA_DIR"))
OUTPUT_FILE = "ftsfr_treasury_sf_basis.parquet"


def to_ftsfr_long(df: pd.DataFrame) -> pd.DataFrame:
    """The main series in FTSFR long format (unique_id, ds, y), without missing days."""
    df = df.dropna(subset=["basis"])
    out = pd.DataFrame(
        {
            "unique_id": "Treasury_SF_" + df["tenor"].astype(str) + "Y",
            "ds": df["date"],
            "y": df["basis"],
        }
    )
    return out.sort_values(["unique_id", "ds"], ignore_index=True)


def main():
    out = to_ftsfr_long(pd.read_parquet(DATA_DIR / BASIS_FILE))
    out.to_parquet(DATA_DIR / OUTPUT_FILE, index=False)
    print(f">> Saved {OUTPUT_FILE}: {len(out):,} records, {out['unique_id'].nunique()} series")


if __name__ == "__main__":
    main()
