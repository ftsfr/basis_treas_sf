"""
Compare the basis with table 1 of Siriwardane, Sunderam, and Wallen (2025).

Writes _output/table_1.csv: statistics of the absolute basis, January 2010 to February
2020, for the paper and for each of our two methods.

The authors drop the days on which the contract did not trade. Our Bloomberg files do not
say which days those are, so our columns have more days. With the authors' own series (see
data_manual/README.md) the file also has our numbers on their days.
"""

import os
from pathlib import Path

import pandas as pd

from settings import config

DATA_DIR = Path(config("DATA_DIR"))
OUTPUT_DIR = Path(config("OUTPUT_DIR"))
REFERENCE = Path(
    os.environ.get(
        "TREASURY_SF_REFERENCE",
        Path(config("MANUAL_DATA_DIR")) / "treasury_sf_implied_rf.dta",
    )
)

TENORS = ["2Y", "5Y", "10Y", "20Y", "30Y"]
SAMPLE = slice("2010-01", "2020-02")

# Table 1 (HBS WP 24-030, p. 61). Basis points, except the AR(1) coefficient and the days
TABLE_1 = pd.DataFrame(
    {
        "mean": [13, 12, 18, 17, 11],
        "median": [12, 9, 15, 13, 9],
        "std": [9, 11, 15, 14, 10],
        "max": [62, 58, 113, 79, 180],
        "ar1": [0.930, 0.953, 0.930, 0.898, 0.655],
        "days": [2347, 2388, 2477, 2494, 1734],
    },
    index=TENORS,
)


def load_basis(name, data_dir=DATA_DIR):
    """A published file as a table: days in rows, tenors in columns."""
    df = pd.read_parquet(Path(data_dir) / f"{name}.parquet")
    wide = df.pivot(index="ds", columns="unique_id", values="y")
    return wide[[f"Treasury_SF_{t}" for t in TENORS]].set_axis(TENORS, axis=1)


def load_reference(path=REFERENCE):
    """The basis of the authors, or None without their file."""
    if not Path(path).exists():
        return None
    df = pd.read_stata(path).set_index("date")
    return pd.DataFrame(
        {t: df[f"tfut_{t[:-1]}_rf"] - df[f"tfut_ois_{t[:-1]}"] for t in TENORS}
    )


def table_1(basis):
    """The statistics of table 1, one row per tenor."""
    rows = {}
    for tenor in basis:
        size = basis.loc[SAMPLE, tenor].dropna().abs()
        rows[tenor] = {
            "mean": size.mean(),
            "median": size.median(),
            "std": size.std(),
            "max": size.max(),
            "ar1": size.autocorr(1),
            "days": len(size),
        }
    return pd.DataFrame(rows).T


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pd.options.display.width = 200
    bloomberg = load_basis("ftsfr_treasury_sf_basis_bbg")
    adjusted = load_basis("ftsfr_treasury_sf_basis")
    tables = {
        "paper": TABLE_1,
        "Bloomberg method": table_1(bloomberg),
        "best delivery date": table_1(adjusted),
    }
    reference = load_reference()
    if reference is not None:
        traded = reference.notna().reindex(bloomberg.index, fill_value=False)
        tables["Bloomberg method, days of the authors"] = table_1(bloomberg.where(traded))
    out = pd.concat(tables, names=["source", "tenor"])
    out.round(3).to_csv(OUTPUT_DIR / "table_1.csv")
    print(out.round(3).to_string())


if __name__ == "__main__":
    main()
