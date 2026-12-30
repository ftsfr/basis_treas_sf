"""
The Treasury cash-futures basis: the main series and the other ways to calculate it.

There is no single market convention, so ``treasury_sf_basis.parquet`` has one row per
day and tenor with the versions side by side (see "Several ways to calculate the basis" in
docs_src/replication_notes.md):

- ``basis``: the main series. The best bond and delivery day of the first-deferred
  contract, implied repo minus OIS. The next notes that the Treasury will issue are in the
  basket too. A futures price already reflects a cheap note that can be delivered later,
  so without it the basis can look 100 to 300 bps too low until its issue day.
- ``basis_issued_only``: the same with issued bonds only
  (``calc_basis_delivery_adjusted.py``).
- ``basis_bloomberg``: Bloomberg's implied repo minus OIS, as in Siriwardane, Sunderam, and
  Wallen (``calc_basis_bloomberg.py``).
- ``basis_crsp_only``: like ``basis_issued_only``, without any bond field of Bloomberg
  (``calc_basis_crsp_prices.py``).
- ``basis_front_contract`` and ``net_basis_32nds``: the contract that most people trade,
  as a spread in bps and as the net basis in 32nds, which is how traders quote it.

**The notes that are not issued yet** (``upcoming_notes``). The Treasury sells 2-, 5- and
7-year notes every month and 10-year notes every quarter, so the next ones are known. We
continue the pattern of the notes issued so far. The yield is that of the last issues
on the same day (``on_the_run_yield``), and the coupon is that yield, rounded down to 1/8.
Nothing comes from a later day. The value is an estimate: 1.5 bps of yield are 20 bps
of implied repo in the 10Y. The best of several estimates is a bit too high on average,
so an unissued note counts only if it is better than all issued bonds by more than
``MIN_GAIN`` bps.

**The front contract** is the nearest one until ``ROLL_DAYS`` business days before its
delivery month, and then the next one.

Output (saved under DATA_DIR):
- ``treasury_sf_basis.parquet``
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import calc_basis_bloomberg
import calc_basis_crsp_prices
import calc_basis_delivery_adjusted as adjusted
from calc_basis_delivery_adjusted import DATA_DIR, TENOR_YEARS
from deliverable_bonds import GRADE, _months_between, conversion_factor, is_deliverable
from format_bbg_basis_treas_sf import DELIVERY_DAY, contract_volume

OUTPUT_FILE = "treasury_sf_basis.parquet"
COLUMNS = [
    "date", "tenor", "delivery_month", "basis", "uses_unissued",
    "basis_issued_only", "basis_bloomberg", "basis_crsp_only", "basis_front_contract",
    "net_basis_32nds", "implied_repo", "ois", "ctd_cusip", "delivery_date", "futures_price", "volume",
]  # fmt: skip
# Columns of the file that follow from the chosen bond and day, and their names here
INPUTS = {
    "basis": "spread",
    "implied_repo": "implied_repo_bps",
    "ois": "ois",
    "delivery_date": "optimal_delivery_date",
    "futures_price": "futures_price",
}

# Years to maturity of the notes that can be in the basket on their issue day. The 20Y
# and 30Y contracts are left out: a new bond never is the cheapest there.
UPCOMING = {"2Y": [2], "5Y": [5], "10Y": [7, 10]}
CURVE = [2, 3, 5, 7, 10]
MIN_GAIN = 25
ROLL_DAYS = 5


def _add_months(day: pd.Series, months) -> pd.Series:
    """``day`` some months later. The last day of a month stays the last day."""
    start = (day.dt.to_period("M") + np.asarray(months)).dt.to_timestamp()
    in_month = start.dt.days_in_month
    number = day.dt.day.clip(upper=in_month).where(~day.dt.is_month_end, in_month)
    return start + pd.to_timedelta(number - 1, unit="D")


def upcoming_notes(days: pd.DataFrame, bonds: pd.DataFrame, tenor: str) -> pd.DataFrame:
    """The notes that will be issued before the last delivery day: one row per day and note.

    The next notes of a term follow the last one at the usual distance, one or three
    months (the smallest of the last four). A note has the last day of the month or the
    15th as its day, like the one before, and is issued on the next business day.
    ``days`` is from ``usable_days``. Uses only bonds issued by that day.
    """
    terms = adjusted.bond_terms(bonds)
    out = []
    for years in UPCOMING.get(tenor, []):
        notes = terms[terms["term_at_issue"] == 12 * years].sort_values("issued")
        due = notes["maturity"].dt.year * 12 + notes["maturity"].dt.month
        known = pd.DataFrame(
            {
                "issued": notes["issued"],
                "last_maturity": notes["maturity"],
                "step": due.diff().rolling(4, min_periods=1).min(),
            }
        ).dropna()
        last = pd.merge_asof(
            days.sort_values("Date"), known, left_on="Date", right_on="issued"
        ).dropna(subset=["step"])
        if last.empty:
            continue
        # The last delivery day is less than eight months away
        for ahead in range(1, 9):
            note = last.drop(columns="issued")
            note["maturity"] = _add_months(last["last_maturity"], last["step"].astype(int) * ahead)
            issued = _add_months(note["maturity"], -12 * years)
            note["issued"] = issued.map({d: DELIVERY_DAY.rollforward(d) for d in issued.unique()})
            note["term_at_issue"] = 12 * years
            out.append(note)
    if not out:
        return pd.DataFrame()
    df = pd.concat(out, ignore_index=True).assign(reopened=pd.NaT, cusip=None)
    later = (df["issued"] > df["settlement_date"]) & (df["issued"] <= df["fut_dlv_dt_last"])
    df = df[later & is_deliverable(df, tenor)]
    return df.drop(columns=["last_maturity", "step"]).sort_values("Date").reset_index(drop=True)


def on_the_run_yield(notes: pd.DataFrame, bonds: pd.DataFrame) -> pd.Series:
    """The day's yield (bps) at the maturity of each note.

    On a straight line between the last issues of 2, 3, 5, 7, and 10 years. An issue
    more than a year old does not count (the 7-year note was not sold until 2009).
    """
    months = [12 * years for years in CURVE]
    age = bonds["Date"] - bonds["issued"]
    recent = age.between(pd.Timedelta(0), pd.Timedelta(days=365))
    new = bonds[bonds["term_at_issue"].isin(months) & recent].sort_values("issued")
    new = new.groupby(["Date", "term_at_issue"], as_index=False).last().sort_values(["Date", "maturity"])
    curves = {day: one for day, one in new.groupby("Date")}
    out = pd.Series(np.nan, index=notes.index)
    for day, one in notes.groupby("Date"):
        curve = curves.get(day)
        if curve is not None and len(curve) > 1:
            left, known = ((x["maturity"] - day).dt.days for x in (one, curve))
            out[one.index] = np.interp(left, known, curve["yield_bps"])
    return out


def unissued_candidates(
    futures_df: pd.DataFrame, bonds: pd.DataFrame, tenor: str, other_gap: pd.Series
) -> pd.DataFrame:
    """Like ``bond_candidates``, for the notes that are not issued yet.

    Each one is priced as if it could be bought today: at the yield of the day's curve,
    moved by the day's ``price_gap`` as all CRSP prices are. It can be delivered from its
    issue day on.
    """
    days = adjusted.usable_days(futures_df)
    notes = upcoming_notes(days.drop(columns="clean_price"), bonds, tenor)
    if notes.empty:
        return notes
    gap = adjusted.price_gap(days, bonds).reindex(days["Date"]).fillna(other_gap)
    notes["yield_bps"] = on_the_run_yield(notes, bonds) - notes["Date"].map(gap)
    notes = notes.dropna(subset=["yield_bps"]).reset_index(drop=True)
    # The auction sets the coupon: the yield, rounded down to 1/8, and at least 1/8
    notes["coupon_rate"] = (np.floor(notes["yield_bps"] / 12.5) / 8).clip(lower=0.125)
    notes["clean_price"] = adjusted.clean_price(
        notes["coupon_rate"], notes["maturity"], notes["settlement_date"], notes["yield_bps"]
    )
    months = _months_between(notes["delivery_month"], notes["maturity"])
    notes["factor"] = conversion_factor(notes["coupon_rate"], months, GRADE[tenor]["cf_step"])
    first = notes["fut_dlv_dt_first"]
    notes["fut_dlv_dt_first"] = first.where(first >= notes["issued"], notes["issued"])
    return notes


def calc_unissued_choices(bonds: pd.DataFrame, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """The best unissued note and its best delivery day, by tenor and Date."""
    choices = []
    for tenor, (df, other_gap) in adjusted.load_futures_and_gaps(bonds, data_dir).items():
        candidates = unissued_candidates(df, bonds, tenor, other_gap)
        choices.append(adjusted.best_choice(candidates, tenor))
    return pd.concat(choices)


def add_spread(choices: pd.DataFrame, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Implied repo minus OIS (``spread``, bps) and the net basis (32nds), by tenor and Date.

    The net basis is the price minus futures price times factor, minus the carry to
    the delivery day, financed at OIS. It is the ``spread`` in points of price, with
    the opposite sign: what the short pays for the right to choose, or gets if negative.
    """
    _, holding = adjusted.calc_irr(data_dir, choices)
    ois = adjusted.calc_ois_at_holding_period(holding, data_dir)
    ois = ois.rename_axis(index="Date", columns="tenor").stack().rename("ois")
    df = choices.reset_index().merge(ois.reset_index(), on=["Date", "tenor"], how="inner")
    df["spread"] = df["implied_repo_bps"] - df["ois"]
    m = adjusted._compute_ae_ic_d1_d2(df, df["optimal_delivery_date"])
    rate = df["ois"] / 10_000
    income = m["Ae"] - m["Ab"] + m["Ic"] * (1 + rate * m["d2"])
    cost = (df["clean_price"] + m["Ab"]) * rate * m["d1"]
    gross = df["clean_price"] - df["futures_price"] * df["factor"]
    df["net_basis_32nds"] = 32 * (gross - (income - cost))
    return df.set_index(["Date", "tenor"]).sort_index()


def front_delivery_month(dates: pd.DatetimeIndex) -> pd.Series:
    """The first day of the delivery month of the front contract on each date.

    From ``ROLL_DAYS`` business days before the first delivery day on, it is the next
    contract. Known from the calendar, so a missing price does not change the contract.
    """
    years = range(dates.min().year, dates.max().year + 2)
    months = [pd.Timestamp(year, month, 1) for year in years for month in (3, 6, 9, 12)]
    roll = [
        adjusted._first_delivery_day(m.year, m.month) - ROLL_DAYS * DELIVERY_DAY for m in months
    ]
    position = np.searchsorted(pd.DatetimeIndex(roll), dates, side="right")
    return pd.Series(np.array(months, dtype="datetime64[ns]")[position], index=dates)


def pick_front(near: pd.DataFrame, deferred: pd.DataFrame, open_days) -> pd.DataFrame:
    """The rows of the front contract, from those of the nearest and the next contract.

    Without the days on which the bond market was closed and futures were not, such as
    Columbus Day 2011: Bloomberg then has a new futures price and an old bond price.
    ``open_days``: the days on which CRSP has bond prices.
    """
    both = pd.concat([near, deferred])
    month = front_delivery_month(both.index.get_level_values("Date").unique())
    both = both[both["delivery_month"] == both.index.get_level_values("Date").map(month)]
    both = both[both.index.get_level_values("Date").isin(open_days)]
    return both[~both.index.duplicated()].sort_index()


def add_unissued(observed: pd.DataFrame, unissued: pd.DataFrame) -> pd.DataFrame:
    """The main series and its inputs, by Date and tenor of ``observed``.

    From the unissued note where it is better by more than ``MIN_GAIN``, from the issued
    bond on all other days.
    """
    note = unissued.reindex(observed.index)
    use = (note["spread"] - observed["spread"]) > MIN_GAIN
    out = {name: note[column].where(use, observed[column]) for name, column in INPUTS.items()}
    # Nobody knows the CUSIP of a note before it is announced
    out["ctd_cusip"] = observed["cusip"].where(~use, None)
    return pd.DataFrame({**out, "uses_unissued": use})


def drop_outliers(spreads: pd.Series) -> pd.Series:
    """One version by Date and tenor, without its outliers by the authors' rule."""
    flags = [
        adjusted.is_outlier(one.droplevel("tenor")).to_frame("bad").assign(tenor=tenor)
        for tenor, one in spreads.dropna().groupby(level="tenor")
    ]
    bad = pd.concat(flags).set_index("tenor", append=True)["bad"]
    return spreads.drop(bad.index[bad])


def load_deferred_contract(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Delivery month and volume of the first-deferred contract, by Date and tenor."""
    out = []
    for tenor, years in TENOR_YEARS.items():
        df = pd.read_parquet(Path(data_dir) / f"treasury_{years}y_2.parquet")
        month = pd.to_datetime(df["CURRENT_CONTRACT_MONTH_YR"], format="%b %y", errors="coerce")
        volume = contract_volume(df, tenor, data_dir)
        date = pd.to_datetime(df["Date"]).dt.tz_localize(None).dt.normalize()
        out.append(
            pd.DataFrame({"Date": date, "tenor": tenor, "delivery_month": month, "volume": volume})
        )
    return pd.concat(out).drop_duplicates(["Date", "tenor"]).set_index(["Date", "tenor"])


def _long(wide: pd.DataFrame) -> pd.Series:
    """Date and Treasury_SF_* columns to one value per Date and tenor."""
    df = wide.set_index("Date").rename(columns=lambda c: c.removeprefix("Treasury_SF_"))
    return df.rename_axis(columns="tenor").stack().dropna()


def calc_versions(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """All versions, one row per date and tenor on which at least one of them has a value."""
    bonds = adjusted.load_bonds_with_yields(data_dir)
    deferred = add_spread(adjusted.calc_choices(data_dir, bonds=bonds), data_dir)
    choices = calc_unissued_choices(bonds, data_dir)
    unissued = deferred.iloc[:0] if choices.empty else add_spread(choices, data_dir)
    main = add_unissued(deferred, unissued)
    # The outliers of the main series are its own: a value far off with issued bonds only
    # can be normal with a note that is not issued yet
    left_out = pd.read_parquet(data_dir / adjusted.LEFT_OUT_FILE)
    no_price = left_out[left_out["reason"] != "outlier"]
    kept = drop_outliers(main["basis"]).index
    main = main.loc[kept.difference(pd.MultiIndex.from_frame(no_price[["Date", "tenor"]]))]
    near = add_spread(adjusted.calc_choices(data_dir, leg=1, bonds=bonds), data_dir)
    front = pick_front(near, deferred, bonds["Date"].unique())
    front = front.loc[drop_outliers(front["spread"]).index]
    columns = {
        **main,
        "basis_issued_only": _long(adjusted.load_basis_adj(data_dir)),
        "basis_bloomberg": _long(calc_basis_bloomberg.load_basis_bbg(data_dir)),
        "basis_crsp_only": _long(pd.read_parquet(data_dir / calc_basis_crsp_prices.OUTPUT_FILE)),
        "basis_front_contract": front["spread"],
        "net_basis_32nds": front["net_basis_32nds"],
    }
    df = pd.concat(columns, axis=1)
    df = df[df[[c for c in COLUMNS if c.startswith("basis")]].notna().any(axis=1)]
    df = df.join(load_deferred_contract(data_dir))
    df["uses_unissued"] = df["uses_unissued"].eq(True)
    df = df.rename_axis(["date", "tenor"]).reset_index()
    df["tenor"] = df["tenor"].map(TENOR_YEARS)
    return df.sort_values(["tenor", "date"], ignore_index=True)[COLUMNS]


def load_basis(column: str = "basis", data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """One column of the finished file as a table: days in rows, tenors (2Y, ...) in columns."""
    df = pd.read_parquet(Path(data_dir) / OUTPUT_FILE, columns=["date", "tenor", column])
    wide = df.pivot(index="date", columns="tenor", values=column)
    return wide.rename(columns=lambda years: f"{years}Y").dropna(how="all")


def main():
    df = calc_versions(DATA_DIR)
    df.to_parquet(DATA_DIR / OUTPUT_FILE, index=False)
    print(f">> Saved {OUTPUT_FILE} ({len(df):,} rows)")
    numbers = [c for c in COLUMNS if c.startswith("basis")] + ["net_basis_32nds"]
    print(df.groupby("tenor")[numbers].median().round(1).to_string())
    print(df.groupby("tenor")["uses_unissued"].sum().to_string())


if __name__ == "__main__":
    main()
