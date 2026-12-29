"""
Pull daily prices of all Treasury notes and bonds from CRSP (WRDS).

Started from the implementation by George Lord and Max Zhalilo
(https://github.com/maxz073/p10_Siriwardane_et_al_2026), file
``src/pull_CRSP.py``.

Reference:
    CRSP US TREASURY DATABASE GUIDE
    https://www.crsp.org/wp-content/uploads/guides/CRSP_US_Treasury_Database_Guide_for_SAS_ASCII_EXCEL_R.pdf

Notes:
    - All nominal, noncallable notes and bonds, not only the bonds that Bloomberg names
      as cheapest to deliver: ``deliverable_bonds.py`` looks for the cheapest one itself.
    - CRSP ``tcusip`` and Bloomberg ``FUT_CTD_CUSIP`` are both 8-character CUSIPs
      (no check digit), so they merge directly.
    - ``tdtotout`` is the amount outstanding in millions. It shows when the Treasury
      sold more of an old note.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from settings import config

DATA_DIR = Path(config("DATA_DIR"))
WRDS_USERNAME = config("WRDS_USERNAME")
END_DATE = config("END_DATE")

CRSP_OUTPUT_FILE = "crsp_treasury_notes_bonds.parquet"
# The OIS curve starts in December 2001. A month more, for the check of the bond prices.
FIRST_DAY = "2001-11-01"


def pull_crsp_treasury(
    start_date=FIRST_DAY, end_date=END_DATE, wrds_username=WRDS_USERNAME
) -> pd.DataFrame:
    """One row per bond and day: terms, bid, ask, their middle, accrued interest."""
    from wrds_once import connection

    query = f"""
    SELECT
        iss.tcusip,
        tfz.caldt,
        iss.tdatdt,
        iss.tmatdt,
        iss.tcouprt AS coupon_rate,
        iss.itype,
        tfz.tdbid,
        tfz.tdask,
        ((tfz.tdbid + tfz.tdask) / 2.0) AS clean_price,
        tfz.tdaccint AS accrued_interest_begin,
        tfz.tdtotout
    FROM
        crspm.tfz_dly AS tfz
    JOIN
        crspm.tfz_iss AS iss
    ON
        tfz.kytreasno = iss.kytreasno
        AND tfz.kycrspid = iss.kycrspid
    WHERE
        tfz.caldt BETWEEN '{start_date}' AND '{end_date}'
        AND iss.itype IN (1, 2)
        AND iss.tcouprt > 0
    """
    db = connection(wrds_username)
    df = db.raw_sql(query, date_cols=["caldt", "tdatdt", "tmatdt"])
    return df.sort_values(["tcusip", "caldt"]).reset_index(drop=True)


def load_crsp_treasury(data_dir=DATA_DIR) -> pd.DataFrame:
    """The pulled file, with plain text, float and date columns."""
    path = Path(data_dir) / CRSP_OUTPUT_FILE
    if not path.exists():
        raise FileNotFoundError(
            f"Not found: {path}. Run src/pull_crsp_treasury.py (requires WRDS)."
        )
    df = pd.read_parquet(path)
    dates = ["caldt", "tdatdt", "tmatdt"]
    numbers = df.columns.difference(["tcusip", *dates])
    types = {**dict.fromkeys(numbers, float), **dict.fromkeys(dates, "datetime64[ns]")}
    df = df.astype({"tcusip": str, **types})
    return df.drop_duplicates(["tcusip", "caldt"])


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df = pull_crsp_treasury()
    df.to_parquet(DATA_DIR / CRSP_OUTPUT_FILE, index=False)
    print(f">> Saved {CRSP_OUTPUT_FILE} ({len(df):,} rows, {df['tcusip'].nunique()} bonds)")


if __name__ == "__main__":
    main()
