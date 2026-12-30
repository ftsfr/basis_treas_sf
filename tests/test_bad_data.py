"""
The days that are taken out of the delivery-adjusted series.

As in the paper: days without a trade, and outliers by the authors' rule. Then the days
without a market price. The first part has made-up prices with known answers. The second
part looks at days in the real data that we examined one by one.
"""

import numpy as np
import pandas as pd
import pytest

from calc_basis_delivery_adjusted import (
    SAME_TIME_START,
    TENOR_YEARS,
    is_outlier,
    placeholder_days,
)
from compare_to_papers import TENORS

DAYS = pd.bdate_range("2017-03-20", periods=8)


def _prices(distance, days=DAYS, contracts=None):
    """Two days of the old contract, then six of the new one. The front price rises daily."""
    front = 120 + np.arange(len(days)) / 4
    deferred = front - np.array(distance)
    return pd.DataFrame(
        {
            "deferred_contract": contracts or ["JUN 17"] * 2 + ["SEP 17"] * 6,
            "deferred_PX_LAST": deferred,
            "deferred_FUT_PX": deferred,
            "front_contract": (["MAR 17"] * 2 + ["JUN 17"] * 6)[: len(days)],
            "front_PX_LAST": front,
            "front_FUT_PX": front,
        },
        index=days,
    )


# --- Placeholder prices -------------------------------------------------------------------


def test_a_copy_of_the_front_price_is_a_placeholder():
    """From the roll until the price is another one for the first time, not later."""
    out = placeholder_days(_prices([1, 1, 0, 0, 0.3, 0, 0, 0.3]))
    assert out.tolist() == [False, False, True, True] + [False] * 4


def test_a_fixed_distance_is_no_placeholder():
    """The distance between two traded contracts can stay the same for weeks (20Y, 2015)."""
    assert not placeholder_days(_prices([1, 1, 0.5, 0.5, 0.5, 0.7, 0.5, 0.5])).any()


def test_a_placeholder_is_known_on_the_day():
    prices = _prices([1, 1, 0, 0, 0.3, 0, 0, 0.3])
    full = placeholder_days(prices)
    for n in range(1, len(prices)):
        assert placeholder_days(prices.iloc[:n]).tolist() == full.iloc[:n].tolist()


def test_no_placeholder_check_when_fut_px_is_the_price():
    """Before August 25, 2008 the futures price is FUT_PX, a trade."""
    days = pd.bdate_range(SAME_TIME_START - pd.offsets.BDay(4), periods=8)
    out = placeholder_days(_prices([0] * 8, days=days, contracts=["DEC 08"] * 8))
    assert out.tolist() == [False] * 4 + [True] * 4


# --- The authors' outlier rule --------------------------------------------------------------


def test_a_value_far_from_those_around_it_is_an_outlier():
    """Ten times the usual distance, by Date. The rule itself is tested with the paper's method."""
    days = pd.bdate_range("2017-03-20", periods=30)
    spread = pd.Series(10 + np.arange(30) % 3, days, dtype=float)
    assert not is_outlier(spread).any()
    spread.iloc[15] = 60
    assert list(days[is_outlier(spread)]) == [days[15]]


# --- Days in the data that we looked at one by one ----------------------------------------


def _reason(left_out, tenor, day):
    row = left_out[(left_out["tenor"] == tenor) & (left_out["Date"] == day)]
    return None if row.empty else row["reason"].iloc[0]


@pytest.mark.parametrize(
    "tenor, day, reason",
    [
        # The deferred contract did not trade
        ("2Y", "2018-04-02", "no trade"),
        ("5Y", "2022-01-12", "no trade"),
        ("10Y", "2013-12-20", "no trade"),
        ("30Y", "2012-03-26", "no trade"),
        ("30Y", "2017-03-23", "no trade"),
        ("30Y", "2023-07-10", "no trade"),
        # It traded, but the closing price is the one of the front contract
        ("2Y", "2009-01-07", "placeholder"),
        ("10Y", "2020-09-22", "placeholder"),
        ("10Y", "2020-09-23", "placeholder"),
        ("30Y", "2023-07-06", "placeholder"),
        # Futures and bonds were closed for the funeral of President Reagan
        ("5Y", "2004-06-11", "bond market closed"),
        ("10Y", "2004-06-11", "bond market closed"),
        ("20Y", "2004-06-11", "bond market closed"),
        # First price 1.1 points off, against the front contract on the next day
        ("20Y", "2014-03-24", "outlier"),
        ("20Y", "2021-09-22", "outlier"),
        ("30Y", "2024-12-20", "outlier"),
        # FUT_PX 0.7 and 0.8 points above PX_LAST while the front contract did not move
        ("5Y", "2005-03-22", "outlier"),
        ("20Y", "2006-07-03", "outlier"),
        # A wrong price in CRSP: all bonds but Bloomberg's look cheap, or a single one
        ("30Y", "2022-03-21", "outlier"),
        ("20Y", "2024-04-22", "outlier"),
        ("20Y", "2024-04-29", "outlier"),
        ("2Y", "2011-08-02", "outlier"),
    ],
)
def test_bad_days_are_left_out(basis, left_out, tenor, day, reason):
    assert _reason(left_out, tenor, day) == reason
    assert day not in basis["adjusted"][tenor].dropna().index


def _seven_year_note_days(raw):
    """After six rolls of 2022 and 2023 the CTD of the 10Y is an old 7-year note."""
    old_notes = ["912828YB", "912828YS", "912828Z9", "912828ZQ", "91282CAE", "91282CAV", "91282CCB"]
    df = raw[10, 2].loc["2022-06":"2023-12"]
    return df[df["FUT_CTD_CUSIP"].isin(old_notes)]


def test_the_10y_blocks_of_2022_and_2023_are_real(raw, bonds, basis, left_out):
    """100 to 275 bp below zero: the contract traded on each of these days, both futures
    prices agree, and the bond price is CRSP's up to the time of the day. The authors' rule
    takes some of them out of the series with issued bonds only, and none out of the main one,
    where the next note is in the basket."""
    blocks = _seven_year_note_days(raw)
    issued_only = basis["adjusted"]["10Y"].reindex(blocks.index)
    out = left_out[(left_out["tenor"] == "10Y") & (left_out["reason"] == "outlier")]
    assert len(blocks) == 38 and basis["main"]["10Y"].reindex(blocks.index).notna().all()
    assert set(blocks.index[issued_only.isna()]) == set(out["Date"]) and len(out) == 16
    assert issued_only.dropna().between(-275, -100).all() and out["basis"].between(-275, -100).all()
    assert blocks["FUT_PX"].notna().all()
    assert (blocks["FUT_PX"] - blocks["PX_LAST"]).abs().max() < 0.35
    crsp = bonds.set_index(["tcusip", "caldt"])["clean_price"]
    crsp = crsp.reindex(list(zip(blocks["FUT_CTD_CUSIP"], blocks.index))).to_numpy()
    price = blocks["PX_LAST"] * blocks["FUT_CNVS_FACTOR"] + blocks["FUT_CTD_GROSS_BASIS"] / 32
    assert (price - crsp).abs().max() < 0.25


def test_the_blocks_end_with_a_new_bond_and_not_with_a_new_futures_price(raw, choice, ois_at_delivery):
    """When the next 7-year note becomes the CTD, the basis jumps to about zero, but the
    distance between the two contracts moves by less than 0.1 points."""
    blocks = _seven_year_note_days(raw)
    distance = (raw[10, 1]["PX_LAST"] - raw[10, 2]["PX_LAST"]).dropna()
    value = (choice.loc["10Y"]["implied_repo_bps"] - ois_at_delivery["10Y"]).dropna()
    for _, days in blocks.groupby("CURRENT_CONTRACT_MONTH_YR"):
        last = days.index[-1]
        after = value.index[value.index > last][0]
        assert value[after] - value[last] > 100
        assert abs(distance[after] - distance[last]) < 0.1


def test_a_new_two_year_note_is_no_error(raw, basis):
    """March 31, 2005: the CTD changes to the note issued that day and the basis with issued
    bonds only rises by 75 bp, so the authors' rule drops it there. The same bond gives the
    same implied repo on the next days, when the contract is the front one. The main series
    keeps the day."""
    assert "2005-03-31" in basis["main"]["2Y"].dropna().index
    assert "2005-03-31" not in basis["adjusted"]["2Y"].dropna().index
    today = raw[2, 2].loc["2005-03-31"]
    later = raw[2, 1].loc["2005-04-01":"2005-04-06"]
    assert set(later["FUT_CTD_CUSIP"]) == {today["FUT_CTD_CUSIP"]}
    assert (later["FUT_IMPLIED_REPO_RT"] - today["FUT_IMPLIED_REPO_RT"]).abs().max() < 0.1


@pytest.mark.parametrize("tenor", TENORS)
def test_no_placeholder_is_left(basis, raw, tenor):
    """Counted another way: from each roll, walk until the price is not the front one's."""
    front, deferred = raw[TENOR_YEARS[tenor], 1], raw[TENOR_YEARS[tenor], 2]
    deferred = deferred[deferred["CURRENT_CONTRACT_MONTH_YR"].notna()].loc[SAME_TIME_START:]
    kept = set(basis["adjusted"][tenor].dropna().index)
    found = 0
    for _, days in deferred.groupby("CURRENT_CONTRACT_MONTH_YR"):
        for day, price in days["PX_LAST"].items():
            if price != front["PX_LAST"].get(day, np.nan):
                break
            found += 1
            assert day not in kept
    assert found > 0


def test_good_first_prices_stay(basis):
    """Days on which the contract traded and the distance to the front contract was the same
    since the roll. An earlier check took them for placeholders."""
    days = {"2Y": "2020-01-02", "5Y": "2017-07-05", "20Y": "2020-09-22", "30Y": "2018-01-17"}
    for tenor, day in days.items():
        value = basis["adjusted"][tenor].dropna()
        near = value[abs(value.index - pd.Timestamp(day)) <= pd.Timedelta(days=20)]
        assert abs(value[day] - near.median()) < 5


def test_left_out_and_published_days_add_up(basis, left_out, ois_at_delivery, data):
    """Each day with an implied repo and OIS is in one of the two files."""
    repo = pd.read_parquet(data("implied_repo_delivery_adjusted.parquet")).set_index("Date")
    for tenor in TENORS:
        days = (repo[tenor] - ois_at_delivery[tenor]).dropna().index
        out = left_out.loc[left_out["tenor"] == tenor, "Date"]
        assert out.is_unique
        assert set(days) == set(out) ^ set(basis["adjusted"][tenor].dropna().index)
