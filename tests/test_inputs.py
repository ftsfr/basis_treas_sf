"""
Checks of the Bloomberg and CRSP input files against contract rules and market history.
"""

import numpy as np
import pandas as pd
import pytest

from calc_basis_delivery_adjusted import (
    SAME_TIME_START,
    TENOR_YEARS,
    _delivery_dates_from_contract_month,
    _parse_contract_month_yr,
    _settlement_date,
    load_futures_inputs,
)

YEARS = list(TENOR_YEARS.values())
# Remaining maturity in years that the CME accepts on the first delivery day. It rounds
# down to whole months (2Y, 5Y) or quarters (10Y, 20Y, 30Y), so a bond can be a bit longer.
DELIVERABLE = {2: (1.75, 2.0), 5: (25 / 6, 5.25), 10: (6.5, 10), 20: (15, 25), 30: (25, 30.1)}


def _quarter(month_year):
    year, month = _parse_contract_month_yr(month_year)
    return 4 * year + month // 3


@pytest.fixture(scope="module")
def pairs(raw, bonds):
    """Each pair of a deferred contract and its cheapest-to-deliver bond."""
    frames = []
    for years in YEARS:
        # Three Good Fridays have a bond and no contract month
        df = raw[years, 2].dropna(subset=["FUT_CTD_CUSIP", "CURRENT_CONTRACT_MONTH_YR"])
        df = df[["CURRENT_CONTRACT_MONTH_YR", "FUT_CTD_CUSIP", "FUT_CNVS_FACTOR"]]
        frames.append(df.drop_duplicates().assign(years=years))
    df = pd.concat(frames).rename(columns={"CURRENT_CONTRACT_MONTH_YR": "contract"})
    terms = bonds[["tcusip", "tmatdt", "coupon_rate"]].drop_duplicates()
    df = df.merge(terms, left_on="FUT_CTD_CUSIP", right_on="tcusip", how="left")
    month = df["contract"].map(_parse_contract_month_yr)
    df["first_day"] = [pd.Timestamp(year=y, month=m, day=1) for y, m in month]
    return df


# --- The contracts ---------------------------------------------------------------------


@pytest.mark.parametrize("years, root", zip(YEARS, ["TU", "FV", "TY", "US", "WN"]))
def test_each_file_holds_its_own_contract(raw, years, root):
    """2Y, 5Y, 10Y notes, the classic bond (20Y) and the Ultra Bond (30Y)."""
    for leg in (1, 2):
        assert set(raw[years, leg]["FUT_CUR_GEN_TICKER"].dropna().str[:2]) == {root}


@pytest.mark.parametrize("years", YEARS)
def test_second_file_is_the_next_quarterly_contract(raw, years):
    """The paper uses the first-deferred contract: always one quarter after the front."""
    both = pd.concat(
        [raw[years, leg]["CURRENT_CONTRACT_MONTH_YR"].dropna() for leg in (1, 2)], axis=1
    ).dropna()
    assert set(both.stack().str[:3]) == {"MAR", "JUN", "SEP", "DEC"}
    front, deferred = both.iloc[:, 0].map(_quarter), both.iloc[:, 1].map(_quarter)
    assert (deferred - front == 1).all()
    # The contract changes four times a year and never goes back
    assert set(deferred.diff().dropna()) == {0, 1}


@pytest.mark.parametrize("years", YEARS)
def test_every_trading_day_is_there_once(raw, years):
    """About 250 days a year, no weekends, no hole longer than a long weekend."""
    for leg in (1, 2):
        days = raw[years, leg].index
        assert days.is_unique and days.dayofweek.max() <= 4
        assert days.to_series().diff().dt.days.max() <= 5
        full = pd.Series(1, days).groupby(days.year).sum().drop([2004, 2010, 2025], errors="ignore")
        assert full.between(249, 254).all()


def test_the_ultra_bond_starts_in_january_2010(raw):
    """The CME listed it on January 11, 2010."""
    assert raw[30, 2].index.min() == pd.Timestamp("2010-01-11")


# --- The cheapest-to-deliver bonds ------------------------------------------------------


def test_every_bond_has_a_coupon_and_a_maturity(pairs):
    assert len(pairs) > 600
    assert pairs[["tmatdt", "coupon_rate"]].notna().all().all()


def test_bonds_are_in_the_deliverable_grade(pairs):
    """Remaining maturity on the first day of the contract month."""
    remaining = (pairs["tmatdt"] - pairs["first_day"]).dt.days / 365.25
    low, high = pairs["years"].map(DELIVERABLE).str[0], pairs["years"].map(DELIVERABLE).str[1]
    assert (remaining > low - 0.02).all() and (remaining < high).all()


def test_conversion_factors_follow_the_exchange_formula(pairs):
    """The price at a 6% yield, by the formula of the CME, for every bond and contract.

    One factor that belongs to another bond or another month fails this.
    """
    first, end = pairs["first_day"], pairs["tmatdt"]
    months = (end.dt.year - first.dt.year) * 12 + end.dt.month - first.dt.month
    by_quarter = pairs["years"] >= 10
    months = months.where(~by_quarter, months // 3 * 3)
    n, z = months // 12, months % 12
    v = z.where(z < 7, np.where(by_quarter, 3, z - 6))
    a = 1.03 ** (-v / 6)
    b = pairs["coupon_rate"] / 200 * (6 - v) / 6
    c = 1.03 ** -(2 * n + (z >= 7))
    d = pairs["coupon_rate"] / 6 * (1 - c)
    factor = (a * (pairs["coupon_rate"] / 200 + c + d) - b).round(4)
    assert (factor - pairs["FUT_CNVS_FACTOR"]).abs().max() < 1.5e-4


# --- Prices -----------------------------------------------------------------------------


@pytest.mark.parametrize("tenor, limit", zip(TENOR_YEARS, [0.05, 0.1, 0.15, 0.25, 0.35]))
def test_bond_prices_agree_with_crsp(bonds, tenor, limit):
    """Two sources, both per 100 face, quoted at different times of the day.

    The gap is about the price move of some hours, so it grows with the duration. A gross
    basis read in points and not in 32nds would be wrong by several points.
    """
    ours = load_futures_inputs(tenor).rename(columns={"clean_price": "bloomberg"})
    both = ours.merge(
        bonds, left_on=["fut_ctd_cusip", "Date"], right_on=["tcusip", "caldt"]
    )
    gap = both["bloomberg"] - both["clean_price"]
    assert len(both) > 3_500
    assert abs(gap.mean()) < 0.1
    assert gap.abs().groupby(both["Date"].dt.year).median().max() < limit


@pytest.mark.parametrize("tenor", ["5Y", "10Y", "20Y"])
def test_which_futures_price_goes_with_the_bond_price(raw, bonds, tenor):
    """The reason for SAME_TIME_START.

    CRSP quotes the bond at a fixed time. If Bloomberg's bond price is taken at the time of
    PX_LAST, its gap to CRSP moves with PX_LAST - FUT_PX. It does after August 25, 2008,
    and not at all before.
    """
    futures = raw[TENOR_YEARS[tenor], 2]
    df = load_futures_inputs(tenor).rename(columns={"clean_price": "bloomberg"})
    df = df.merge(bonds, left_on=["fut_ctd_cusip", "Date"], right_on=["tcusip", "caldt"])
    late = df["px_last"] - df["Date"].map(futures["FUT_PX"])
    x, y = late * df["fut_cnvs_factor"], df["bloomberg"] - df["clean_price"]
    # The four weeks after the change have large price moves; clear enough on their own
    before = (df["Date"] < SAME_TIME_START) & x.notna() & (x.abs() < 3)
    after = df["Date"].between(SAME_TIME_START, "2008-09-19") & x.notna()
    assert before.sum() > 900 and after.sum() == 19
    assert abs(np.polyfit(x[before], y[before], 1)[0]) < 0.1
    assert np.polyfit(x[after], y[after], 1)[0] > 0.8


@pytest.mark.parametrize("years", YEARS)
def test_implied_repo_agrees_with_the_net_basis(raw, years):
    """A second route to Bloomberg's implied repo, from its net basis and actual repo.

    The net basis is what the trade loses, in 32nds: (actual - implied repo) x price x days
    / 360. It fixes the sign, the unit and the day count. Bloomberg has the actual repo
    from August 2008 on.
    """
    df = raw[years, 2]
    df = df[df["FUT_ACTUAL_REPO_RT"] > 0]
    days = _delivery_dates_from_contract_month(
        df.rename(columns={"CURRENT_CONTRACT_MONTH_YR": "current_contract_month_yr"}),
        f"{years}Y",
    )["fut_dlv_dt_last"] - _settlement_date(df.index.to_series())
    bond = df["PX_LAST"] * df["FUT_CNVS_FACTOR"] + df["FUT_CTD_GROSS_BASIS"] / 32
    loss = df["FUT_CTD_NET_BASIS"] / 32 / bond * 360 / days.dt.days * 100
    error = (df["FUT_IMPLIED_REPO_RT"] - df["FUT_ACTUAL_REPO_RT"] + loss).dropna().abs()
    assert len(error) > 3_800
    assert error.median() < 0.001 and error.quantile(0.99) < 0.01


# --- OIS --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "day, low, high",
    [
        ("2007-08-01", 5.1, 5.35),  # target 5.25%
        ("2009-06-30", 0.1, 0.4),  # target 0 to 0.25%
        ("2015-12-15", 0.25, 0.4),  # the day before the first rise
        ("2020-02-03", 1.4, 1.65),  # target 1.50 to 1.75%
        ("2020-03-31", 0.0, 0.1),  # target 0 to 0.25%
        ("2023-08-31", 5.25, 5.5),  # target 5.25 to 5.50%
    ],
)
def test_ois_follows_the_policy_rate(ois, day, low, high):
    """In percent, on the right day. The 3-month rate is the expected average fund rate."""
    assert low < ois.loc[day, "OIS_3M"] < high


def test_ois_is_complete_and_smooth(ois):
    points = ["OIS_1W", "OIS_1M", "OIS_3M", "OIS_6M", "OIS_1Y"]
    assert ois.index.is_unique
    assert (ois[points].isna().sum() <= 25).all()
    assert ois[points].min().min() > -0.05 and ois[points].max().max() < 6
    # The largest one-day policy move is 100 bp (March 16, 2020)
    assert ois[points].diff().abs().max().max() < 1.0
