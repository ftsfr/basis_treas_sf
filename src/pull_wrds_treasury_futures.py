"""
Pull daily settlement prices, volume and open interest of the Treasury futures from WRDS.

Bloomberg's files have no volume of the single contract, only the sum over all of them.
The paper leaves out the days on which the first-deferred contract did not trade
(Internet Appendix A.1.4), so its own volume is needed.

Source: the tables ``wrds_fut_contract`` (one row per contract and day) and
``wrds_contract_info`` (which contract it is) of the library ``tr_ds_fut``, Datastream
futures from LSEG.

Notes:
    - The source repeats many rows exactly. The query and ``load_treasury_futures`` keep one.
    - A day without a trade has the volume 0 and not a missing value.
    - The settlement prices are only a check of Bloomberg's PX_LAST (docs_src/replication_notes.md).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from settings import config

DATA_DIR = Path(config("DATA_DIR"))
WRDS_USERNAME = config("WRDS_USERNAME")
END_DATE = config("END_DATE")

WRDS_FUTURES_FILE = "wrds_treasury_futures.parquet"
FIRST_DAY = "2000-01-01"

# Our tenor label -> the code of the contract in the source (``contrcode``). As in the
# paper, "20Y" is the classic bond contract and "30Y" the Ultra Bond.
CONTRACT_CODES = {"2Y": 3377, "5Y": 2680, "10Y": 2682, "20Y": 3271, "30Y": 2685}


def pull_treasury_futures(
    start_date=FIRST_DAY, end_date=END_DATE, wrds_username=WRDS_USERNAME
) -> pd.DataFrame:
    """One row per contract and day, for the five contracts only."""
    from wrds_once import connection

    query = f"""
    SELECT DISTINCT
        info.contrcode,
        info.contrdate,
        fut.date_,
        fut.settlement,
        fut.volume,
        fut.openinterest
    FROM
        tr_ds_fut.wrds_fut_contract AS fut
    JOIN
        tr_ds_fut.wrds_contract_info AS info
    ON
        fut.futcode = info.futcode
    WHERE
        info.contrcode IN ({", ".join(str(code) for code in CONTRACT_CODES.values())})
        AND fut.date_ BETWEEN '{start_date}' AND '{end_date}'
    """
    db = connection(wrds_username)
    df = db.raw_sql(query, date_cols=["date_"])
    return df.sort_values(["contrcode", "contrdate", "date_"]).reset_index(drop=True)


def load_treasury_futures(data_dir=DATA_DIR) -> pd.DataFrame:
    """One row per tenor, delivery month and Date: settlement, volume, open_interest."""
    path = Path(data_dir) / WRDS_FUTURES_FILE
    if not path.exists():
        raise FileNotFoundError(
            f"Not found: {path}. Run src/pull_wrds_treasury_futures.py (requires WRDS)."
        )
    df = pd.read_parquet(path)
    # contrdate is month and year: "0326" is March 2026
    month = pd.to_datetime(df["contrdate"].astype(str), format="%m%y")
    tenors = {code: tenor for tenor, code in CONTRACT_CODES.items()}
    out = pd.DataFrame(
        {
            "tenor": df["contrcode"].astype(int).map(tenors),
            "delivery_month": month,
            "Date": pd.to_datetime(df["date_"]),
            "settlement": df["settlement"].astype(float),
            "volume": df["volume"].astype(float),
            "open_interest": df["openinterest"].astype(float),
        }
    ).drop_duplicates()
    if out.duplicated(["tenor", "delivery_month", "Date"]).any():
        raise ValueError(f"{path.name} has two different rows for one contract and day.")
    return out.sort_values(["tenor", "delivery_month", "Date"], ignore_index=True)


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df = pull_treasury_futures()
    df.to_parquet(DATA_DIR / WRDS_FUTURES_FILE, index=False)
    print(f">> Saved {WRDS_FUTURES_FILE} ({len(df):,} rows)")


if __name__ == "__main__":
    main()
