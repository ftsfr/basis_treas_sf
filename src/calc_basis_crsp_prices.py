"""
The Treasury cash-futures basis without any bond field of Bloomberg, to compare.

The method of ``calc_basis_delivery_adjusted.py`` (best bond and best delivery day), but
the bond prices are plain CRSP mid prices and Bloomberg gives only the futures prices:
no cheapest-to-deliver bond, no conversion factor, no gross basis. So this series

- is a second route to the main one, and
- starts in December 2001 with the OIS curve. Bloomberg's bond fields start in 2004.

It is much noisier: CRSP and the futures market quote at different times of the day, and
0.1 points are worth 20 to 40 bps of implied repo. A single wrong price in CRSP can win
the search for the best bond. Use it for averages, not for single days.

Output (saved under DATA_DIR):
- ``treasury_sf_basis_crsp.parquet``: columns unique_id, ds, y (bps)
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import calc_basis_delivery_adjusted as adjusted
from deliverable_bonds import deliverable_bonds, load_bonds
from settings import config

DATA_DIR = Path(config("DATA_DIR"))
OUTPUT_FILE = "treasury_sf_basis_crsp.parquet"


def calc_choices(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """The best bond and delivery day by tenor and Date, with CRSP prices."""
    bonds = load_bonds(data_dir)
    choices = []
    for tenor in adjusted.TENOR_YEARS:
        futures = adjusted.load_futures_inputs(tenor, data_dir).drop_duplicates("Date")
        days = futures.dropna(subset=["futures_price", "fut_dlv_dt_first"])
        days = days[["Date", "futures_price", "fut_dlv_dt_first", "fut_dlv_dt_last"]]
        days = days.assign(
            delivery_month=days["fut_dlv_dt_first"].dt.to_period("M").dt.to_timestamp(),
            settlement_date=adjusted._settlement_date(days["Date"]),
            fut_ctd_cusip=None,
        )
        candidates = deliverable_bonds(days, bonds, tenor)
        candidates = candidates.rename(columns={"crsp_price": "clean_price"})
        choices.append(adjusted.best_choice(candidates, tenor))
    return pd.concat(choices)


def calc_basis(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """The basis in bps, days in rows and tenors in columns.

    Without the days on which the main method finds a wrong futures price.
    """
    repo, holding = adjusted.calc_irr(data_dir, calc_choices(data_dir))
    return adjusted.calc_arbitrage_spread(repo, holding, data_dir)


def main():
    basis = calc_basis(DATA_DIR)
    basis.index.name = "ds"
    out = basis.rename(columns=lambda tenor: f"Treasury_SF_{tenor}")
    out = out.melt(ignore_index=False, var_name="unique_id", value_name="y").dropna()
    out = out.reset_index()[["unique_id", "ds", "y"]].sort_values(["unique_id", "ds"])
    out.to_parquet(DATA_DIR / OUTPUT_FILE, index=False)
    print(f">> Saved {OUTPUT_FILE} ({len(out):,} rows, from {out['ds'].min():%Y-%m-%d})")


if __name__ == "__main__":
    main()
