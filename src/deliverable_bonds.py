"""
Which Treasuries can be delivered into a futures contract, and at what factor.

The rules are the public ones of the exchange (CBOT rulebook, chapters 18 to 21 and 40).
The remaining term is counted from the first day of the delivery month:

    contract             term at issue   remaining term
    2Y   TU              <= 5y3m         >= 1y9m, and <= 2y from the last day of the month
    5Y   FV              <= 5y3m         >= 4y2m
    10Y  TY              <= 10y          >= 6y6m, < 8y from June 2023 on (before: <= 10y)
    20Y  US (bond)                       >= 15y, < 25y from March 2011 on
    30Y  WN (Ultra Bond)                 >= 25y

Two exceptions:

- The Treasury sometimes sells an old 7- or 10-year note again as a 5-, 3- or 2-year note.
  The exchange then accepts it in the 2Y and 5Y contracts. CRSP has only the first
  issue date, but its amount outstanding doubles at that time (``reopened_on``).
- The exchange took the 5 3/8% bond of February 2031 out of the June, September and
  December 2015 bond contracts (CME Special Executive Report 7191), because no other
  bond of that age exists.

Bloomberg names one bond per contract and day. Each of them is in this list, with one
exception (912828FN, June 2007 5Y contract, see docs_src/replication_notes.md), and the
conversion factors are equal.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import pull_crsp_treasury
from settings import config

DATA_DIR = Path(config("DATA_DIR"))

# In months. cf_step: the conversion factor counts whole months (1) or quarters (3)
GRADE = {
    "2Y": dict(term_at_issue=63, at_least=21, cf_step=1),
    "5Y": dict(term_at_issue=63, at_least=50, cf_step=1),
    "10Y": dict(term_at_issue=120, at_least=78, cf_step=3),
    "20Y": dict(term_at_issue=None, at_least=180, cf_step=3),
    "30Y": dict(term_at_issue=None, at_least=300, cf_step=3),
}
TY_BELOW_8_YEARS_SINCE = pd.Timestamp("2023-06-01")
US_BELOW_25_YEARS_SINCE = pd.Timestamp("2011-03-01")
NOT_ACCEPTED = ("912810FP", ["2015-06-01", "2015-09-01", "2015-12-01"])


def _months_between(start: pd.Series, end: pd.Series) -> pd.Series:
    """Whole months from ``start`` to ``end``."""
    months = (end.dt.year - start.dt.year) * 12 + end.dt.month - start.dt.month
    return months - (end.dt.day < start.dt.day)


def conversion_factor(coupon_rate, months, cf_step: int):
    """The price of one dollar of face value at a yield of 6% (formula of the CME).

    ``months``: from the first day of the delivery month to maturity.
    """
    coupon = np.asarray(coupon_rate, dtype=float) / 100
    months = np.asarray(months) // cf_step * cf_step
    n, z = months // 12, months % 12
    v = np.where(z < 7, z, z - 6 if cf_step == 1 else 3)
    a = 1.03 ** (-v / 6)
    b = coupon / 2 * (6 - v) / 6
    c = 1.03 ** -(2.0 * n + (z >= 7))
    d = coupon / 0.06 * (1 - c)
    return np.round(a * (coupon / 2 + c + d) - b, 4)


def reopened_on(bonds: pd.DataFrame) -> pd.Series:
    """The day on which an old note was sold again as a 2-, 3- or 5-year note, by CUSIP.

    That is 2, 3 or 5 years before maturity. The amount outstanding grows by more than
    half within ten weeks (by 85% to 180% in the 12 cases to 2025; CRSP is up to a month
    late). The auction calendar is public, so the day itself was known at the time.
    """
    old = bonds[bonds["term_at_issue"] > 63].dropna(subset=["outstanding"])
    out = {}
    for years in (5, 3, 2):
        day = old["maturity"] - pd.DateOffset(years=years)
        days = (old["Date"] - day).dt.days
        before = old[days.between(-40, -5)].groupby("cusip")["outstanding"].median()
        after = old[days.between(5, 70)].groupby("cusip")["outstanding"].max()
        growth = (after / before).dropna()
        for cusip in growth.index[growth > 1.5]:
            out[cusip] = day[old["cusip"] == cusip].iloc[0]
    return pd.Series(out, dtype="datetime64[ns]")


def load_bonds(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Prices and terms of all notes and bonds, one row per bond and day."""
    df = pull_crsp_treasury.load_crsp_treasury(data_dir)
    df = df.rename(
        columns={
            "caldt": "Date", "tcusip": "cusip", "tdatdt": "issued", "tmatdt": "maturity",
            "clean_price": "crsp_price", "tdtotout": "outstanding",
        }
    )  # fmt: skip
    df = df.dropna(subset=["crsp_price"])
    df["term_at_issue"] = (
        (df["maturity"].dt.year - df["issued"].dt.year) * 12
        + df["maturity"].dt.month - df["issued"].dt.month
    )  # fmt: skip
    df["reopened"] = df["cusip"].map(reopened_on(df))
    columns = ["Date", "cusip", "crsp_price", "coupon_rate", "maturity", "issued"]
    return df[columns + ["term_at_issue", "reopened"]].reset_index(drop=True)


def is_deliverable(df: pd.DataFrame, tenor: str) -> pd.Series:
    """True where the bond is in the grade of the contract of that row.

    Needs the columns Date, delivery_month (its first day), and the bond's terms.
    """
    grade, month, end = GRADE[tenor], df["delivery_month"], df["maturity"]
    ok = end >= month + pd.DateOffset(months=grade["at_least"])
    if tenor == "2Y":
        ok &= end <= month + pd.offsets.MonthEnd(0) + pd.DateOffset(years=2)
    if tenor == "10Y":
        ok &= end <= month + pd.DateOffset(years=10)
        late = month >= TY_BELOW_8_YEARS_SINCE
        ok &= ~late | (end < month + pd.DateOffset(years=8))
    if tenor == "20Y":
        late = month >= US_BELOW_25_YEARS_SINCE
        ok &= ~late | (end < month + pd.DateOffset(years=25))
        cusip, months = NOT_ACCEPTED
        ok &= ~((df["cusip"] == cusip) & month.isin(pd.to_datetime(months)))
    if grade["term_at_issue"]:
        short = df["term_at_issue"] <= grade["term_at_issue"]
        if tenor in ("2Y", "5Y"):
            short |= df["reopened"] <= df["Date"]
        ok &= short
    return ok


def deliverable_bonds(days: pd.DataFrame, bonds: pd.DataFrame, tenor: str) -> pd.DataFrame:
    """All bonds that can be delivered, one row per day and bond, with ``factor``.

    ``days`` has one row per day, with ``delivery_month`` and ``settlement_date``. A bond
    counts if a trade of that day settles on its issue day or later.
    """
    # Only bonds that can pass, to keep the merge small
    low = GRADE[tenor]["at_least"]
    left = (bonds["maturity"] - bonds["Date"]).dt.days / 30.44
    high = {"2Y": 36, "5Y": 70, "10Y": 132}.get(tenor, 400)
    df = days.merge(bonds[(left > low - 1) & (left < high)], on="Date")
    df = df[is_deliverable(df, tenor) & (df["issued"] <= df["settlement_date"])]
    df = df.reset_index(drop=True)
    months = _months_between(df["delivery_month"], df["maturity"])
    df["factor"] = conversion_factor(df["coupon_rate"], months, GRADE[tenor]["cf_step"])
    return df
