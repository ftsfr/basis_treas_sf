"""Shared helpers. Tests that need licensed data skip when the files are not there."""

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "_data"
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture(scope="session")
def data():
    """Path of a file in _data. The test is skipped if the file has not been built."""

    def path(name):
        file = DATA_DIR / name
        if not file.exists():
            pytest.skip(f"needs _data/{name}: run `uv run doit` first")
        return file

    return path


@pytest.fixture(scope="session")
def raw(data):
    """The Bloomberg futures files by (tenor in years, leg), from June 23, 2004.

    Bloomberg has an implied repo from that day on.
    """
    text = ["CURRENT_CONTRACT_MONTH_YR", "FUT_CTD_CUSIP", "FUT_CUR_GEN_TICKER"]
    files = {}
    for years in (2, 5, 10, 20, 30):
        for leg in (1, 2):
            df = pd.read_parquet(data(f"treasury_{years}y_{leg}.parquet"))
            df["Date"] = pd.to_datetime(df["Date"])
            df = df.set_index("Date").sort_index().loc["2004-06-23":]
            numbers = df.columns.difference(text + ["CTD_CUSIP_EOD"])
            df[numbers] = df[numbers].apply(pd.to_numeric, errors="coerce")
            files[years, leg] = df[df["PX_LAST"].notna()]
    return files


@pytest.fixture(scope="session")
def bonds(data):
    """Daily CRSP prices, coupon and maturity of all notes and bonds."""
    columns = ["tcusip", "caldt", "tmatdt", "coupon_rate", "clean_price"]
    df = pd.read_parquet(data("crsp_treasury_notes_bonds.parquet"), columns=columns)
    df = df.astype({"coupon_rate": float, "clean_price": float})
    return df.drop_duplicates(["tcusip", "caldt"])


@pytest.fixture(scope="session")
def real_bonds(data):
    """The same bonds as the code uses them: terms, CRSP price, yield."""
    from calc_basis_delivery_adjusted import load_bonds_with_yields

    data("crsp_treasury_notes_bonds.parquet")
    return load_bonds_with_yields(DATA_DIR)


@pytest.fixture(scope="session")
def ois(data):
    """The OIS curve in percent, from 2004."""
    from format_bbg_basis_treas_sf import rename_ois_columns

    df = rename_ois_columns(pd.read_parquet(data("ois.parquet")))
    df["Date"] = pd.to_datetime(df["Date"])
    return df.set_index("Date").sort_index().astype(float).loc["2004":]


@pytest.fixture(scope="session")
def left_out(data):
    """The days that are not in the delivery-adjusted file: Date, tenor, reason, basis."""
    return pd.read_parquet(data("basis_days_left_out.parquet"))


@pytest.fixture(scope="session")
def choice(data):
    """The bond and delivery day of the delivery-adjusted series, by tenor and Date."""
    df = pd.read_parquet(data("bond_and_delivery_day.parquet"))
    return df.set_index(["tenor", "Date"])


@pytest.fixture(scope="session")
def ois_at_delivery(data):
    """OIS (bps) at the delivery day of ``choice``, by Date and tenor."""
    return pd.read_parquet(data("ois_at_holding_period.parquet")).set_index("Date")


@pytest.fixture(scope="session")
def basis(data):
    """Three versions, days in rows and tenors in columns: the main series, the same with
    issued bonds only, and the paper's method."""
    from calc_basis_versions import load_basis

    data("treasury_sf_basis.parquet")
    names = {"main": "basis", "adjusted": "basis_issued_only", "bbg": "basis_bloomberg"}
    return {key: load_basis(name, DATA_DIR) for key, name in names.items()}
