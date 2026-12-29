"""
Treasury cash-futures basis with the short's choice of bond and delivery day (the
"corrected" method).

This module computes the implied repo rate (IRR) of the cash-and-carry trade
directly from futures and bond prices and then subtracts the USD OIS rate
interpolated to the realized holding period:

    Treasury_SF_{tenor} = IRR - OIS(holding period)   [bps]

Why this matters: the short futures position chooses *which* bond of the basket it
delivers and *when* in the delivery month. When carry is positive (coupon income >
financing cost), delivering on the last delivery day is optimal; when carry is
negative, delivering early can be better. Both choices go together: a bond with a low
coupon can be the cheapest for early delivery and not for late delivery. Bloomberg's
FUT_IMPLIED_REPO_RT (used in ``calc_basis_bloomberg.py``) fixes delivery on the last
delivery day, and its FUT_CTD_CUSIP is the cheapest bond for that day only. So we
maximize the IRR over all bonds that can be delivered and over the delivery days.

The IRR for a candidate delivery date :math:`T_d` is

    IRR = [ F * CF + A_e + I_c - (P + A_b) ] / [ (P + A_b) d_1 - I_c d_2 ]

where F is the futures price, CF the conversion factor, P the CTD clean
price, A_b accrued interest at settlement (trade date + 1 business day),
A_e accrued interest at delivery, I_c any intervening coupon, d_1 the
settlement-to-delivery period (Act/360), and d_2 the coupon-to-delivery
reinvestment period (Act/360). The IRR is maximized over candidate delivery
dates: first delivery day, last delivery day, and (if an intervening coupon
falls in the window) the coupon date and its ex-coupon date.

The bond price and the futures price must be observed at the same time: over
a 100-200 day holding period, a gap of 0.25 points is worth 50-100 bps of
implied repo. P is therefore Bloomberg's own CTD price, recovered from its
gross basis, P = F * CF + FUT_CTD_GROSS_BASIS / 32. With this price and
delivery on the last delivery day the formula reproduces
FUT_IMPLIED_REPO_RT (``implied_repo_on_last_delivery_day`` and its test).
Bloomberg gives this price for one bond. The other bonds get their CRSP price, moved
in yield by the gap between Bloomberg's and CRSP's price of that one bond: CRSP only
says how much cheaper or dearer the others are (``price_gap``, ``bond_candidates``).

Before August 25, 2008 that bond price goes with another futures price,
FUT_PX, and not with the later PX_LAST. F is FUT_PX on those days
(``futures_price_at_bond_quote``; evidence in docs_src/replication_notes.md).

Ported (with vectorization) from the implementation by George Lord and
Max Zhalilo (https://github.com/maxz073/p10_Siriwardane_et_al_2026), file
``src/calc_spread.py``, which itself follows the Treasury spot-futures
appendix of Siriwardane, Sunderam, and Wallen (2023), "Segmented Arbitrage".
Differences from their code are listed in docs_src/replication_notes.md.

Days on which the contract did not trade and days with bad input data are left out
(``find_days_to_leave_out``). The checks look at the inputs, never at the size of the
basis: a large value with good inputs stays.

Inputs (from DATA_DIR):
- ``treasury_{tenor}y_2.parquet``: first-deferred futures contract data
  (price, CTD CUSIP, conversion factor, gross basis, contract month)
- ``wrds_treasury_futures.parquet``: volume of each contract
- ``treasury_{tenor}y_1.parquet``: prices of the front contract, for the checks
- ``crsp_treasury_notes_bonds.parquet``: terms and prices of all notes and bonds
- ``ois.parquet``: USD OIS curve

Outputs (saved under DATA_DIR):
- ``implied_repo_delivery_adjusted.parquet``: IRR by tenor (bps). Like the
  next three files it still has the days with bad data and the untraded days.
- ``bond_and_delivery_day.parquet``: which bond and which day are the best choice,
  next to the bond that Bloomberg names
- ``holding_period_days.parquet``: optimal holding period by tenor (days)
- ``ois_at_holding_period.parquet``: interpolated OIS by tenor (bps)
- ``basis_treas_sf_adj.parquet``: final basis by tenor (bps, wide format),
  without the days that ``find_days_to_leave_out`` finds
- ``basis_days_left_out.parquet``: those days, with the reason and the basis
  that they would have had
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from settings import config
import format_bbg_basis_treas_sf
from deliverable_bonds import deliverable_bonds, is_deliverable, load_bonds
from format_bbg_basis_treas_sf import DELIVERY_DAY, SETTLEMENT_DAY
from pull_crsp_treasury import CRSP_OUTPUT_FILE

DATA_DIR = Path(config("DATA_DIR"))

OUTPUT_FILE = "basis_treas_sf_adj.parquet"
LEFT_OUT_FILE = "basis_days_left_out.parquet"
CHOICE_FILE = "bond_and_delivery_day.parquet"

# Tenor label -> tenor years used in per-tenor futures file names.
# Contracts: TU=2Y, FV=5Y, TY=10Y, US=20Y (classic bond), WN=30Y (Ultra
# Bond), matching Siriwardane et al. and pull_bbg_basis_treas_sf. (Note:
# Lord and Zhalilo's repo swapped the 20Y/30Y tickers; here the mapping
# follows the data files and the paper.)
TENOR_YEARS = {"2Y": 2, "5Y": 5, "10Y": 10, "20Y": 20, "30Y": 30}

# OIS curve points (label -> approximate days) used to interpolate the
# financing benchmark at the holding period. Lord and Zhalilo used the
# 2M-9M points; the full set adds robustness at the edges when available.
OIS_LABEL_DAYS = {
    "OIS_1M": 30,
    "OIS_2M": 61,
    "OIS_3M": 91,
    "OIS_4M": 122,
    "OIS_5M": 152,
    "OIS_6M": 182,
    "OIS_9M": 274,
    "OIS_1Y": 365,
}

# First day on which Bloomberg's CTD price moves with PX_LAST. Before it, the
# bond price is taken at the time of FUT_PX.
SAME_TIME_START = pd.Timestamp("2008-08-25")

# A mistake in an input that moves the implied repo by more than this many bps is
# taken as bad data. In every tenor, 99% of the normal daily changes of the price
# distance between the two contracts are smaller.
MAX_PRICE_ERROR = 40

# A CRSP price is compared with this many earlier days
DAYS_OF_COMPARISON = 5

_MONTH_ABBR = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}  # fmt: skip


def _first_delivery_day(year: int, month: int) -> pd.Timestamp:
    """First business day of the contract month."""
    return DELIVERY_DAY.rollforward(pd.Timestamp(year=year, month=month, day=1))


def _last_delivery_day(year: int, month: int, tenor: str) -> pd.Timestamp:
    """Last delivery day of a contract.

    TY, US, WN: last business day of the contract month. TU and FV: third
    business day of the next month (CME). For FV, Bloomberg's implied repo
    uses that day from the June 2006 contract on, and month-end before.
    """
    month_end = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)
    last_business_day = DELIVERY_DAY.rollback(month_end)
    if tenor == "2Y" or (tenor == "5Y" and (year, month) >= (2006, 6)):
        return last_business_day + 3 * DELIVERY_DAY
    return last_business_day


def _parse_contract_month_yr(s: str) -> tuple[int, int] | None:
    """Parse 'MAR 25' or 'JUN 25' -> (year, month). Returns None if invalid."""
    if pd.isna(s) or not isinstance(s, str):
        return None
    s = str(s).strip().strip('"').strip()
    parts = s.upper().split()
    if len(parts) != 2:
        return None
    abbr, yr = parts[0], parts[1]
    if abbr not in _MONTH_ABBR:
        return None
    try:
        y = int(yr)
        year = 2000 + y if y < 100 else y
        return (year, _MONTH_ABBR[abbr])
    except (ValueError, TypeError):
        return None


def _delivery_dates_from_contract_month(raw: pd.DataFrame, tenor: str) -> pd.DataFrame:
    """Compute fut_dlv_dt_first/fut_dlv_dt_last (first/last delivery day of
    the contract) from ``current_contract_month_yr``."""
    raw = raw.copy()
    first, last = {}, {}
    for val in raw["current_contract_month_yr"].unique():
        parsed = _parse_contract_month_yr(val)
        first[val] = pd.NaT if parsed is None else _first_delivery_day(*parsed)
        last[val] = pd.NaT if parsed is None else _last_delivery_day(*parsed, tenor)
    raw["fut_dlv_dt_first"] = pd.to_datetime(raw["current_contract_month_yr"].map(first))
    raw["fut_dlv_dt_last"] = pd.to_datetime(raw["current_contract_month_yr"].map(last))
    return raw


def _coupon_date(maturity: pd.Series, k: pd.Series) -> pd.Series:
    """The coupon date ``k`` half-years before maturity.

    A bond that matures on the last day of a month pays on the last day of
    the month (May 31 and November 30, not May 30).
    """
    month = maturity.dt.to_period("M") - 6 * k.to_numpy()
    month_start = month.dt.to_timestamp()
    days_in_month = month_start.dt.days_in_month
    day = maturity.dt.day.clip(upper=days_in_month)
    day = day.where(~maturity.dt.is_month_end, days_in_month)
    return month_start + pd.to_timedelta(day - 1, unit="D")


def _last_coupon_number(maturity: pd.Series, on: pd.Series) -> pd.Series:
    """Smallest k such that ``_coupon_date(maturity, k)`` is on or before ``on``."""
    months = (maturity.dt.year - on.dt.year) * 12 + maturity.dt.month - on.dt.month
    k = -(-months // 6)
    return k + (_coupon_date(maturity, k) > on).astype(int)


def accrued_interest(
    coupon_rate: pd.Series, maturity: pd.Series, on: pd.Series
) -> pd.Series:
    """Accrued interest per 100 face on date ``on`` (semiannual, Act/Act)."""
    k = _last_coupon_number(maturity, on)
    previous, following = _coupon_date(maturity, k), _coupon_date(maturity, k - 1)
    return coupon_rate / 2 * (on - previous).dt.days / (following - previous).dt.days


def _price_function(coupon_rate: pd.Series, maturity: pd.Series, settlement: pd.Series):
    """The dirty price as a function of the yield (decimal, semiannual)."""
    n = _last_coupon_number(maturity, settlement)
    previous, following = _coupon_date(maturity, n), _coupon_date(maturity, n - 1)
    days = (following - previous).dt.days
    wait = ((following - settlement).dt.days / days).to_numpy()
    coupon, n = coupon_rate.to_numpy() / 2, n.to_numpy()

    def value(y):
        discount = 1 / (1 + y / 2)
        annuity = (1 - discount**n) / (1 - discount)
        return discount**wait * (coupon * annuity + 100 * discount ** (n - 1))

    return value


def clean_price(
    coupon_rate: pd.Series, maturity: pd.Series, settlement: pd.Series, yield_bps: pd.Series
) -> pd.Series:
    """The clean price at a yield to maturity (not zero)."""
    dirty = _price_function(coupon_rate, maturity, settlement)(yield_bps.to_numpy() / 10_000)
    return dirty - accrued_interest(coupon_rate, maturity, settlement)


def add_yields(df: pd.DataFrame, price: str = "crsp_price") -> pd.DataFrame:
    """Yield to maturity (bps, semiannual) and price value of a basis point (points).

    Newton steps on the standard price formula, for the clean price in column ``price``
    and settlement one business day after ``Date``.
    """
    settlement, maturity = _settlement_date(df["Date"]), df["maturity"]
    value = _price_function(df["coupon_rate"], maturity, settlement)
    dirty = (
        df[price] + accrued_interest(df["coupon_rate"], maturity, settlement)
    ).to_numpy()

    def slope(y):
        return (value(y + 1e-6) - value(y - 1e-6)) / 2e-6

    y = np.full(len(df), 0.03)
    for _ in range(12):
        # Never exactly zero, where the annuity formula has no value
        y = y - np.clip((value(y) - dirty) / slope(y), -0.05, 0.05) + 1e-15
    return df.assign(yield_bps=y * 10_000, dv01=-slope(y) / 10_000)


def _settlement_date(trade_date: pd.Series) -> pd.Series:
    """Trade date plus one business day (T+1)."""
    unique = pd.Series(trade_date.unique())
    settle = dict(zip(unique, [d + SETTLEMENT_DAY for d in unique]))
    return trade_date.map(settle)


def _compute_ae_ic_d1_d2(merged: pd.DataFrame, delivery: pd.Series) -> pd.DataFrame:
    """Accrued interest, intervening coupons, and day-count terms for the IRR.

    Returns Ae (accrued at delivery), Ab (accrued at settlement), Ic (coupons
    paid after settlement and by delivery), d1 (settlement->delivery,
    Act/360), and d2 (coupon->delivery, Act/360; the average if two coupons).
    """
    settlement = merged["settlement_date"]
    coupon, maturity = merged["coupon_rate"], merged["maturity"]
    out = pd.DataFrame(index=merged.index)
    out["Ab"] = accrued_interest(coupon, maturity, settlement)
    out["Ae"] = accrued_interest(coupon, maturity, delivery)
    out["d1"] = (delivery - settlement).dt.days / 360.0

    k_settlement = _last_coupon_number(maturity, settlement)
    n_coupons = k_settlement - _last_coupon_number(maturity, delivery)
    out["Ic"] = coupon / 2 * n_coupons
    days = pd.Series(0.0, index=merged.index)
    for j in range(1, int(n_coupons.max()) + 1):
        paid = _coupon_date(maturity, k_settlement - j)
        days += (delivery - paid).dt.days.where(n_coupons >= j, 0)
    out["d2"] = days / n_coupons.where(n_coupons > 0, 1) / 360.0
    return out


def _irr_series(
    merged: pd.DataFrame,
    m: pd.DataFrame,
    P: pd.Series,
    Ab: pd.Series,
    F: pd.Series,
    CF: pd.Series,
) -> pd.Series:
    """Implied repo rate in bps: numerator/denominator per the IRR formula."""
    num = (F * CF) + m["Ae"] + m["Ic"] - (P + Ab)
    denom = (m["d1"] * (P + Ab)) - (m["Ic"] * m["d2"])
    valid = (denom > 0) & m["d1"].notna() & (m["d1"] > 0)
    out = pd.Series(np.nan, index=merged.index, dtype=float)
    out.loc[valid] = num.loc[valid] * 10_000 / denom.loc[valid]
    return out


def futures_price_at_bond_quote(df: pd.DataFrame) -> pd.Series:
    """The futures price at the time of Bloomberg's CTD price.

    Bloomberg computes the gross basis and the implied repo with PX_LAST. Before
    ``SAME_TIME_START`` the bond price does not move with PX_LAST but with
    FUT_PX, which is up to 1.25 points away (10Y, January 23, 2008).
    """
    early = df["Date"] < SAME_TIME_START
    if not early.any():
        return df["px_last"]
    return df["px_last"].where(~early, pd.to_numeric(df["FUT_PX"], errors="coerce"))


def load_futures_inputs(
    tenor: str, data_dir: Path = DATA_DIR, leg: int = 2
) -> pd.DataFrame:
    """Load and clean futures inputs for one tenor label.

    ``leg``: 2 for the first-deferred contract, 1 for the front contract.
    """
    tenor_years = TENOR_YEARS[tenor]
    path = data_dir / f"treasury_{tenor_years}y_{leg}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"Futures input not found: {path}")
    df = pd.read_parquet(path).rename(
        columns={
            "PX_LAST": "px_last",
            "FUT_CTD_CUSIP": "fut_ctd_cusip",
            "FUT_CTD_GROSS_BASIS": "fut_ctd_gross_basis",
            "FUT_CNVS_FACTOR": "fut_cnvs_factor",
            "CURRENT_CONTRACT_MONTH_YR": "current_contract_month_yr",
        }
    )
    df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None).dt.normalize()
    for col in ["px_last", "fut_cnvs_factor", "fut_ctd_gross_basis"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
    df["fut_ctd_cusip"] = df["fut_ctd_cusip"].astype(str).str.strip().str.strip('"')
    df.loc[df["fut_ctd_cusip"].isin(["", "nan", "None", "NaN", "0"]), "fut_ctd_cusip"] = (
        pd.NA
    )
    # Bloomberg's CTD clean price, observed with the futures price. The gross
    # basis is quoted in 32nds.
    df["clean_price"] = (
        df["px_last"] * df["fut_cnvs_factor"] + df["fut_ctd_gross_basis"] / 32
    )
    df["futures_price"] = futures_price_at_bond_quote(df).astype(float)
    df = _delivery_dates_from_contract_month(df, tenor)
    cols = [
        "Date",
        "px_last",
        "futures_price",
        "fut_ctd_cusip",
        "fut_cnvs_factor",
        "clean_price",
        "current_contract_month_yr",
        "fut_dlv_dt_first",
        "fut_dlv_dt_last",
    ]
    return df[cols]


def bond_terms(bonds: pd.DataFrame) -> pd.DataFrame:
    """One row per bond: coupon rate, maturity, issue date, and term at issue."""
    terms = ["cusip", "coupon_rate", "maturity", "issued", "term_at_issue", "reopened"]
    return bonds[terms].drop_duplicates("cusip")


def _merge_bond_terms(futures_df: pd.DataFrame, bonds: pd.DataFrame) -> pd.DataFrame:
    """Usable futures days joined to the terms of the bond that Bloomberg names."""
    raw = futures_df.dropna(
        subset=["clean_price", "futures_price", "fut_ctd_cusip", "fut_dlv_dt_first", "fut_dlv_dt_last"]
    )
    merged = raw.merge(
        bond_terms(bonds),
        left_on="fut_ctd_cusip",
        right_on="cusip",
        how="inner",
        validate="many_to_one",
    )
    merged["settlement_date"] = _settlement_date(merged["Date"])
    return merged


def _irr_at(
    merged: pd.DataFrame, delivery: pd.Series, price: str = "futures_price"
) -> pd.Series:
    """Implied repo (bps) for delivery on the given dates."""
    m = _compute_ae_ic_d1_d2(merged, delivery)
    return _irr_series(
        merged, m, merged["clean_price"], m["Ab"], merged[price],
        merged["fut_cnvs_factor"],
    )


def implied_repo_on_last_delivery_day(
    futures_df: pd.DataFrame, bonds: pd.DataFrame, price: str = "px_last"
) -> pd.Series:
    """Implied repo (bps, by Date) without the timing option.

    With PX_LAST this is what Bloomberg's FUT_IMPLIED_REPO_RT reports; a check
    on the prices, calendar, coupons, and formula used in this module.
    """
    merged = _merge_bond_terms(futures_df, bonds)
    irr = _irr_at(merged, merged["fut_dlv_dt_last"], price)
    return irr.set_axis(merged["Date"])


def price_gap(futures_df: pd.DataFrame, bonds: pd.DataFrame) -> pd.Series:
    """Bloomberg's minus CRSP's price of the bond that Bloomberg names, by Date.

    In basis points of yield (a positive gap is a lower yield). The two sources quote at
    different times of the day.
    """
    df = futures_df.merge(
        bonds, left_on=["Date", "fut_ctd_cusip"], right_on=["Date", "cusip"]
    )
    gap = (df["clean_price"] - df["crsp_price"]) / df["dv01"]
    return gap.set_axis(df["Date"]).dropna()


def sudden_yield_move(
    df: pd.DataFrame, reference: pd.Series, bonds: pd.DataFrame
) -> pd.Series:
    """How far the yield of a bond moved against the ``reference`` bond (bps).

    Against the median of the last five days on which CRSP has both. A wrong price in
    CRSP, for either bond, shows as a sudden move. Uses no later data.
    """
    used = bonds[bonds["cusip"].isin(set(df["cusip"]) | set(reference.dropna()))]
    table = used.pivot(index="Date", columns="cusip", values="yield_bps")
    day = table.index.get_indexer(df["Date"])
    bond = table.columns.get_indexer(df["cusip"])
    other = table.columns.get_indexer(reference)
    yields = table.to_numpy()

    def distance(days_ago):
        known = (day >= days_ago) & (bond >= 0) & (other >= 0)
        gap = yields[day - days_ago, bond] - yields[day - days_ago, other]
        return np.where(known, gap, np.nan)

    before = [distance(k) for k in range(1, DAYS_OF_COMPARISON + 1)]
    return pd.Series(distance(0) - pd.DataFrame(before).median().to_numpy(), df.index)


def usable_days(futures_df: pd.DataFrame) -> pd.DataFrame:
    """The futures days with all inputs, with delivery month and settlement date."""
    needed = ["clean_price", "futures_price", "fut_ctd_cusip", "fut_dlv_dt_first", "fut_dlv_dt_last"]
    days = futures_df.dropna(subset=needed).sort_values("Date")
    return days.assign(
        delivery_month=days["fut_dlv_dt_first"].dt.to_period("M").dt.to_timestamp(),
        settlement_date=_settlement_date(days["Date"]),
    )


def bond_candidates(
    futures_df: pd.DataFrame,
    bonds: pd.DataFrame,
    tenor: str,
    other_gap: pd.Series | None = None,
) -> pd.DataFrame:
    """Every bond that the short can deliver, with its price: one row per day and bond.

    - The bond that Bloomberg names has Bloomberg's price.
    - The others have CRSP's price plus the day's ``price_gap``. If CRSP has no price of
      Bloomberg's bond (5 days), the gap is ``other_gap``, that of the other contracts.
    - Another bond counts only if its CRSP price can be trusted: against Bloomberg's bond,
      its yield has made no sudden move worth more than ``MAX_PRICE_ERROR`` bps of implied
      repo. (Without CRSP price of Bloomberg's bond: against the one named before.) If
      not, it is no candidate on that day, and the others are.
    """
    days = usable_days(futures_df)
    named = days.merge(bond_terms(bonds), left_on="fut_ctd_cusip", right_on="cusip")
    named = named[is_deliverable(named, tenor)].assign(factor=lambda d: d["fut_cnvs_factor"])

    gap = price_gap(days, bonds)
    contract = days["current_contract_month_yr"]
    days["reference"] = days["fut_ctd_cusip"].where(days["Date"].isin(gap.index))
    days["reference"] = days["reference"].groupby(contract).ffill()
    if other_gap is not None:
        gap = gap.reindex(days["Date"]).fillna(other_gap)
    others = deliverable_bonds(days.drop(columns="clean_price"), bonds, tenor)
    others = others[others["cusip"] != others["fut_ctd_cusip"]]
    move = sudden_yield_move(others, others["reference"], bonds)
    years = (others["fut_dlv_dt_last"] - others["settlement_date"]).dt.days / 360
    price_of_move = move.abs() * others["dv01"] / others["crsp_price"] / years * 10_000
    others["clean_price"] = (
        others["crsp_price"] + others["Date"].map(gap) * others["dv01"]
    ).where(price_of_move <= MAX_PRICE_ERROR)
    both = pd.concat([named, others.dropna(subset=["clean_price"])])
    return both.sort_values("Date", kind="stable").reset_index(drop=True)


def best_choice(candidates: pd.DataFrame, tenor: str) -> pd.DataFrame:
    """The bond and the delivery day with the highest IRR, one row per Date.

    Candidate delivery dates: first delivery day, last delivery day, and (if
    an intervening coupon falls inside the window) the coupon date and its
    ex-coupon date. Each day uses only that day's prices; the series is not smoothed.
    """
    if candidates.empty:
        return pd.DataFrame()
    df = candidates.assign(fut_cnvs_factor=candidates["factor"])
    first_dlv, last_dlv = df["fut_dlv_dt_first"], df["fut_dlv_dt_last"]
    # Latest coupon date by the last delivery day; the only one that can fall
    # inside the delivery window
    maturity = df["maturity"]
    cpn = _coupon_date(maturity, _last_coupon_number(maturity, last_dlv))
    ex_cpn = cpn - pd.offsets.BDay(1)

    # In ascending date order (ties resolve to the earliest day and to Bloomberg's bond)
    delivery = [
        first_dlv,
        ex_cpn.where(ex_cpn >= first_dlv, first_dlv),
        cpn.where(cpn >= first_dlv, first_dlv),
        last_dlv,
    ]
    irr = np.column_stack([_irr_at(df, d).to_numpy() for d in delivery])
    irr = np.where(np.isnan(irr), -np.inf, irr)
    best = irr.argmax(axis=1)
    df["implied_repo_bps"] = irr.max(axis=1)
    df["optimal_delivery_date"] = np.column_stack(
        [d.to_numpy("datetime64[ns]") for d in delivery]
    )[np.arange(len(df)), best]
    df = df[np.isfinite(df["implied_repo_bps"])]
    df["holding_period_days"] = (
        df["optimal_delivery_date"] - df["settlement_date"]
    ).dt.days
    df["tenor"] = tenor
    chosen = df.loc[df.groupby("Date")["implied_repo_bps"].idxmax()].set_index("Date")
    columns = [
        "tenor", "implied_repo_bps", "optimal_delivery_date", "holding_period_days",
        "cusip", "factor", "clean_price", "futures_price", "fut_ctd_cusip",
        "coupon_rate", "maturity", "settlement_date", "delivery_month",
    ]  # fmt: skip
    # What the bond that Bloomberg names would give
    named = df[df["cusip"] == df["fut_ctd_cusip"]].set_index("Date")["implied_repo_bps"]
    return chosen[columns].assign(implied_repo_of_bloombergs_bond=named)


def calc_implied_repo_for_tenor(
    futures_df: pd.DataFrame,
    bonds: pd.DataFrame,
    tenor: str,
    other_gap: pd.Series | None = None,
) -> pd.DataFrame:
    """IRR per date for one tenor, with the best bond and delivery day.

    Days with bad futures prices and untraded days are still in it;
    ``calc_arbitrage_spread`` removes them.
    """
    return best_choice(bond_candidates(futures_df, bonds, tenor, other_gap), tenor)


def load_bonds_with_yields(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """All CRSP notes and bonds with more than 13 months left, with yield and dv01."""
    bonds = load_bonds(data_dir)
    enough = bonds["maturity"] > bonds["Date"] + pd.DateOffset(months=13)
    return add_yields(bonds[enough].reset_index(drop=True))


def load_futures_and_gaps(
    bonds: pd.DataFrame, data_dir: Path = DATA_DIR, leg: int = 2
) -> dict[str, tuple[pd.DataFrame, pd.Series]]:
    """By tenor: the futures inputs, and the median ``price_gap`` of the other contracts."""
    futures = {
        tenor: load_futures_inputs(tenor, data_dir, leg).drop_duplicates("Date")
        for tenor in TENOR_YEARS
    }
    gaps = pd.DataFrame({tenor: price_gap(df, bonds) for tenor, df in futures.items()})
    return {t: (df, gaps.drop(columns=t).median(axis=1)) for t, df in futures.items()}


def calc_choices(
    data_dir: Path = DATA_DIR, leg: int = 2, bonds: pd.DataFrame | None = None
) -> pd.DataFrame:
    """``calc_implied_repo_for_tenor`` for all tenors, one below the other.

    ``leg``: 2 for the first-deferred contract, 1 for the front contract.
    """
    if bonds is None:
        bonds = load_bonds_with_yields(data_dir)
    choices = []
    for tenor, (df, other_gap) in load_futures_and_gaps(bonds, data_dir, leg).items():
        print(f">> Choosing the bond and the delivery day for {tenor}...")
        choices.append(calc_implied_repo_for_tenor(df, bonds, tenor, other_gap))
    return pd.concat(choices)


def calc_irr(
    data_dir: Path = DATA_DIR, choices: pd.DataFrame | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Implied repo and holding period for all tenors.

    Returns (implied_repo_df, holding_period_df), each indexed by Date with
    one column per tenor. Implied repo in bps; holding period in days.
    """
    if choices is None:
        choices = calc_choices(data_dir)
    wide = choices.pivot(columns="tenor", values=["implied_repo_bps", "holding_period_days"])
    tenors = [t for t in TENOR_YEARS if t in choices["tenor"].unique()]
    return wide["implied_repo_bps"][tenors], wide["holding_period_days"][tenors]


def calc_ois_at_holding_period(
    holding_period_df: pd.DataFrame, data_dir: Path = DATA_DIR
) -> pd.DataFrame:
    """OIS rate (bps) linearly interpolated at the holding period per tenor.

    Uses all available OIS curve points (1M-1Y); per date, interpolation uses
    the non-missing points (at least two required). Holding periods outside
    the grid are clipped to the nearest endpoint.
    """
    ois = format_bbg_basis_treas_sf.load_ois(data_dir=data_dir)
    ois["Date"] = pd.to_datetime(ois["Date"]).dt.tz_localize(None).dt.normalize()
    ois = ois.set_index("Date").sort_index()

    labels = [c for c in OIS_LABEL_DAYS if c in ois.columns]
    if len(labels) < 2:
        raise ValueError(
            f"Need at least two OIS curve points from {list(OIS_LABEL_DAYS)}; "
            f"found {labels}."
        )
    node_days = np.array([OIS_LABEL_DAYS[c] for c in labels], dtype=float)

    holding = holding_period_df.copy()
    holding.index = pd.to_datetime(holding.index).normalize()
    common_idx = holding.index.intersection(ois.index).sort_values()
    holding = holding.reindex(common_idx)
    ois_vals = ois.reindex(common_idx)[labels].to_numpy(dtype=float)

    tenors = list(holding.columns)
    out = np.full((len(common_idx), len(tenors)), np.nan)
    for i in range(len(common_idx)):
        row = ois_vals[i]
        good = ~np.isnan(row)
        if good.sum() < 2:
            continue
        days = node_days[good]
        rates = row[good]
        for j in range(len(tenors)):
            h = holding.iloc[i, j]
            if pd.isna(h):
                continue
            rate_pct = np.interp(np.clip(h, days.min(), days.max()), days, rates)
            out[i, j] = rate_pct * 100.0  # percent -> bps
    return pd.DataFrame(out, index=common_idx, columns=tenors)


def load_traded_days(tenor: str, data_dir: Path = DATA_DIR) -> pd.Series:
    """True, by Date, where the first-deferred contract itself traded."""
    df = pd.read_parquet(data_dir / f"treasury_{TENOR_YEARS[tenor]}y_2.parquet")
    df.index = pd.to_datetime(df["Date"]).dt.tz_localize(None).dt.normalize()
    volume = format_bbg_basis_treas_sf.contract_volume(df, tenor, data_dir)
    return format_bbg_basis_treas_sf.deferred_contract_traded(volume)


def bond_market_closed(days: pd.DatetimeIndex, data_dir: Path = DATA_DIR) -> np.ndarray:
    """True on days without any CRSP price, such as June 11, 2004.

    Bloomberg then repeats old prices. Later days than CRSP has are not checked.
    """
    crsp = pd.read_parquet(data_dir / CRSP_OUTPUT_FILE, columns=["caldt"])["caldt"]
    open_days = pd.DatetimeIndex(crsp.unique())
    return ~days.isin(open_days) & (days <= open_days.max())


def load_contract_prices(tenor: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Prices of the deferred and the front contract side by side, by Date."""
    legs = []
    for name, leg in (("deferred", 2), ("front", 1)):
        df = pd.read_parquet(data_dir / f"treasury_{TENOR_YEARS[tenor]}y_{leg}.parquet")
        df.index = pd.to_datetime(df["Date"]).dt.tz_localize(None).dt.normalize()
        out = pd.DataFrame({f"{name}_contract": df["CURRENT_CONTRACT_MONTH_YR"]})
        for column in ["PX_LAST", "FUT_PX"]:
            values = df[column] if column in df else pd.Series(np.nan, df.index)
            out[f"{name}_{column}"] = pd.to_numeric(values, errors="coerce").astype(float)
        legs.append(out)
    both = legs[0].join(legs[1]).sort_index()
    return both.dropna(subset=["deferred_contract", "deferred_PX_LAST"])


def _distance_to_front(prices: pd.DataFrame) -> pd.Series:
    return (prices["front_PX_LAST"] - prices["deferred_PX_LAST"]).round(6)


def placeholder_days(prices: pd.DataFrame) -> pd.Series:
    """True where PX_LAST is a copy of the front contract's price and not a market price.

    After a roll, the new deferred contract often has the price of the front contract, for
    days, until it gets one of its own. Most of these days have no trade and go with the
    volume filter; on a few the contract traded and the closing price still is the copy.
    Uses no later data. Not needed before ``SAME_TIME_START``, when the futures price is
    FUT_PX, a trade.
    """
    is_copy = _distance_to_front(prices) == 0
    since_roll = is_copy.groupby(prices["deferred_contract"]).cummin()
    return since_roll & (prices.index >= SAME_TIME_START)


def corrected_first_prices(
    prices: pd.DataFrame, spread: pd.Series, bps_per_point: pd.Series
) -> pd.Series:
    """True for the first price(s) after a roll if the next one corrects them.

    The distance to the front contract stays the same from the roll on and then
    jumps by more than ``MAX_PRICE_ERROR``, and at least half of the jump goes
    into the basis. (If not, the front price or the bond price made the jump.)
    This is known only on the day of the jump.
    """
    bad = pd.Series(False, index=prices.index)
    df = pd.DataFrame(
        {
            "contract": prices["deferred_contract"],
            "distance": _distance_to_front(prices),
            "spread": spread,
            "bps": bps_per_point,
        }
    ).dropna()
    for _, one in df[df.index >= SAME_TIME_START].groupby("contract"):
        distance = one["distance"].to_numpy()
        moved = np.flatnonzero(distance != distance[0])
        if len(moved) == 0:
            continue
        n = moved[0]
        jump = (distance[n] - distance[0]) * one["bps"].iloc[n - 1]
        change = one["spread"].iloc[n - 1] - one["spread"].iloc[n]
        if abs(jump) > MAX_PRICE_ERROR and change / jump > 0.5:
            bad.loc[one.index[:n]] = True
    return bad


def fut_px_at_another_time(prices: pd.DataFrame, bps_per_point: pd.Series) -> pd.Series:
    """True where FUT_PX of the deferred contract is not at the time of the bond.

    Only before ``SAME_TIME_START``, when FUT_PX is the futures price. From
    FUT_PX to PX_LAST the two contracts should move together. If not, the last
    trade of the deferred contract was at another time. The front contract is a
    good yardstick until the fifth business day of its delivery month; after
    that hardly anybody trades it. Uses no later data.
    """
    move = {
        leg: prices[f"{leg}_FUT_PX"] - prices[f"{leg}_PX_LAST"]
        for leg in ("deferred", "front")
    }
    mismatch = (move["deferred"] - move["front"]) * bps_per_point.reindex(prices.index)
    end = {}
    for contract in prices["front_contract"].unique():
        month = _parse_contract_month_yr(contract)
        end[contract] = (
            pd.NaT if month is None else _first_delivery_day(*month) + 5 * DELIVERY_DAY
        )
    front_trades = prices.index < pd.to_datetime(prices["front_contract"].map(end))
    early = prices.index < SAME_TIME_START
    return (mismatch.abs() > MAX_PRICE_ERROR) & front_trades & early


def bad_data_days(
    tenor: str,
    spread: pd.Series,
    holding_days: pd.Series,
    data_dir: Path = DATA_DIR,
) -> pd.DataFrame:
    """Days with a wrong futures price, one column per reason."""
    futures = load_futures_inputs(tenor, data_dir).drop_duplicates("Date")
    prices = load_contract_prices(tenor, data_dir)
    # What one point of the futures price is worth in the implied repo
    futures_price = futures.set_index("Date")["futures_price"]
    years = holding_days.reindex(futures_price.index) / 360
    bps_per_point = 10_000 / futures_price / years
    reasons = {
        "placeholder": placeholder_days(prices),
        "first price corrected": corrected_first_prices(prices, spread, bps_per_point),
        "FUT_PX at another time": fut_px_at_another_time(prices, bps_per_point),
    }
    return pd.DataFrame(
        {name: flag.reindex(spread.index, fill_value=False) for name, flag in reasons.items()}
    )


def calc_all_days(
    implied_repo_df: pd.DataFrame,
    holding_period_df: pd.DataFrame,
    data_dir: Path = DATA_DIR,
) -> pd.DataFrame:
    """Implied repo minus OIS at the holding period (bps), before any day is removed."""
    ois_df = calc_ois_at_holding_period(holding_period_df, data_dir=data_dir)
    irr_aligned, ois_aligned = implied_repo_df.align(ois_df, join="inner", axis=0)
    return (irr_aligned - ois_aligned[irr_aligned.columns]).sort_index()


def find_days_to_leave_out(
    spread: pd.DataFrame, holding_period_df: pd.DataFrame, data_dir: Path = DATA_DIR
) -> pd.DataFrame:
    """One row per day and tenor that is left out: Date, tenor, reason, basis.

    The reason is the first one that holds: no trade, closed bond market, wrong price.
    """
    rows = []
    for tenor in spread.columns:
        one = spread[tenor].dropna()
        why = bad_data_days(tenor, one, holding_period_df[tenor], data_dir)
        why.insert(0, "bond market closed", bond_market_closed(one.index, data_dir))
        traded = load_traded_days(tenor, data_dir)
        why.insert(0, "no trade", ~traded.reindex(one.index, fill_value=False))
        why = why[why.any(axis=1)]
        rows.append(
            pd.DataFrame(
                {
                    "Date": why.index,
                    "tenor": tenor,
                    "reason": why.idxmax(axis=1).to_numpy(dtype=object),
                    "basis": one.reindex(why.index).to_numpy(),
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


def calc_arbitrage_spread(
    implied_repo_df: pd.DataFrame,
    holding_period_df: pd.DataFrame,
    data_dir: Path = DATA_DIR,
    left_out: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Spread (bps) = delivery-adjusted implied repo - OIS at holding period.

    Without the days in ``left_out`` (found here if not given).
    """
    spread = calc_all_days(implied_repo_df, holding_period_df, data_dir)
    if left_out is None:
        left_out = find_days_to_leave_out(spread, holding_period_df, data_dir)
    for tenor, days in left_out.groupby("tenor")["Date"]:
        spread.loc[days, tenor] = np.nan
    return spread


def load_basis_adj(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Load the saved delivery-adjusted basis output from disk."""
    df = pd.read_parquet(Path(data_dir) / OUTPUT_FILE)
    df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None)
    return df


def main():
    choices = calc_choices(DATA_DIR)
    if choices.empty:
        raise RuntimeError("No implied repo produced; check input data.")
    choices.reset_index().to_parquet(DATA_DIR / CHOICE_FILE, index=False)
    implied_repo_df, holding_period_df = calc_irr(DATA_DIR, choices)

    implied_repo_df.reset_index().to_parquet(
        DATA_DIR / "implied_repo_delivery_adjusted.parquet", index=False
    )
    holding_period_df.reset_index().to_parquet(
        DATA_DIR / "holding_period_days.parquet", index=False
    )

    ois_df = calc_ois_at_holding_period(holding_period_df, data_dir=DATA_DIR)
    ois_df.reset_index().rename(columns={"index": "Date"}).to_parquet(
        DATA_DIR / "ois_at_holding_period.parquet", index=False
    )

    all_days = calc_all_days(implied_repo_df, holding_period_df, DATA_DIR)
    left_out = find_days_to_leave_out(all_days, holding_period_df, DATA_DIR)
    left_out.to_parquet(DATA_DIR / LEFT_OUT_FILE, index=False)
    print(left_out.groupby(["reason", "tenor"]).size().unstack(fill_value=0).to_string())

    spreads = calc_arbitrage_spread(
        implied_repo_df, holding_period_df, DATA_DIR, left_out
    )
    out = spreads.rename(columns={t: f"Treasury_SF_{t}" for t in spreads.columns})
    out.index.name = "Date"
    out.reset_index().to_parquet(DATA_DIR / OUTPUT_FILE, index=False)
    print(f">> Saved {OUTPUT_FILE} ({len(out):,} rows)")
    print(out.tail(5).to_string())


if __name__ == "__main__":
    main()
