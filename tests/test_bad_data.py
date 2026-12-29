"""
The checks that take days out of the delivery-adjusted series.

A check may look only at the inputs: is this a market price, does it go with the bond
price, is this the cheapest bond. The first part has made-up prices with known answers. The
second part looks at days in the real data that we examined one by one.
"""

import numpy as np
import pandas as pd
import pytest

from calc_basis_delivery_adjusted import (
    MAX_PRICE_ERROR,
    SAME_TIME_START,
    TENOR_YEARS,
    _delivery_dates_from_contract_month,
    corrected_first_prices,
    fut_px_at_another_time,
    load_contract_prices,
    placeholder_days,
    wrong_bond_days,
)
from compare_to_papers import REFERENCE, TENORS

DAYS = pd.bdate_range("2017-03-20", periods=8)
NONE = float("nan")


def _prices(distance, fut_px=None, volume=None, days=DAYS, contracts=None):
    """Two days of the old contract, then six of the new one. The front price rises daily."""
    front = 120 + np.arange(len(days)) / 4
    deferred = front - np.array(distance)
    return pd.DataFrame(
        {
            "deferred_contract": contracts or ["JUN 17"] * 2 + ["SEP 17"] * 6,
            "deferred_PX_LAST": deferred,
            "deferred_FUT_PX": deferred if fut_px is None else np.array(fut_px, dtype=float),
            "deferred_PX_VOLUME": NONE if volume is None else np.array(volume, dtype=float),
            "front_contract": (["MAR 17"] * 2 + ["JUN 17"] * 6)[: len(days)],
            "front_PX_LAST": front,
            "front_FUT_PX": front,
        },
        index=days,
    )


# --- Placeholder prices -------------------------------------------------------------------

NO_TRADE = [1, 1] + [NONE] * 6
FIXED = [1, 1, 0.5, 0.5, 0.5, 0.7, 0.5, 0.5]


def test_unmoved_distance_without_a_trade_is_a_placeholder():
    """Until the distance moves for the first time, also if it comes back later."""
    out = placeholder_days(_prices(FIXED, fut_px=NO_TRADE))
    assert out.tolist() == [False, False, True, True, True, False, False, False]


def test_unmoved_distance_with_trades_is_a_price():
    """The distance between two traded contracts can stay the same for weeks (20Y, 2015)."""
    assert not placeholder_days(_prices(FIXED)).any()


def test_a_copy_of_the_front_price_is_a_placeholder_even_with_a_trade():
    out = placeholder_days(_prices([1, 1, 0, 0, 0.3, 0, 0, 0.3]))
    assert out.tolist() == [False, False, True, True] + [False] * 4


def test_volume_decides_once_it_is_there():
    """With PX_VOLUME, a missing FUT_PX does not matter, and an untraded day does."""
    out = placeholder_days(_prices(FIXED, NO_TRADE, volume=[9, 9, 0, 5, NONE, 0, 0, 0]))
    assert out.tolist() == [False, False, True, False, True, False, False, False]


def test_a_placeholder_is_known_on_the_day():
    prices = _prices(FIXED, fut_px=NO_TRADE)
    full = placeholder_days(prices)
    for n in range(1, len(prices)):
        assert placeholder_days(prices.iloc[:n]).tolist() == full.iloc[:n].tolist()


def test_no_placeholder_check_when_fut_px_is_the_price():
    """Before August 25, 2008 the futures price is FUT_PX, a trade."""
    days = pd.bdate_range(SAME_TIME_START - pd.offsets.BDay(4), periods=8)
    out = placeholder_days(_prices([0] * 8, days=days, contracts=["DEC 08"] * 8))
    assert out.tolist() == [False] * 4 + [True] * 4


# --- A first price that the next one corrects ---------------------------------------------


def _corrected(distance, basis, bps=100.0):
    index = DAYS
    return corrected_first_prices(
        _prices(distance), pd.Series(basis, index, dtype=float), pd.Series(bps, index)
    ).tolist()


def test_first_prices_go_when_the_next_one_corrects_them():
    """The futures price is 0.8 points too high for two days, 80 bp of implied repo."""
    distance = [1, 1, 0.2, 0.2, 1, 1, 1, 1]
    basis = [5, 5, 85, 86, 6, 5, 6, 5]
    assert _corrected(distance, basis) == [False, False, True, True] + [False] * 4


def test_a_jump_that_is_not_in_the_basis_is_no_error_of_ours():
    """The front price made the jump: the basis of the deferred contract does not react."""
    assert not any(_corrected([1, 1, 0.2, 1, 1, 1, 1, 1], [5, 5, 6, 6, 5, 5, 6, 5]))


def test_small_corrections_and_later_jumps_stay():
    small = MAX_PRICE_ERROR / 100 - 0.01
    assert not any(_corrected([1, 1, 1 - small, 1, 1, 1, 1, 1], [5, 5, 44, 5, 5, 5, 5, 5]))
    assert not any(_corrected([1, 1, 1, 1.1, 0.2, 1, 1, 1], [5, 5, 5, -5, 85, 5, 5, 5]))


# --- FUT_PX before August 25, 2008 ---------------------------------------------------------


def _early(change, day, front_change=0.0):
    """FUT_PX of the deferred contract differs by ``change`` on one day."""
    days = pd.DatetimeIndex([day])
    df = _prices([0.5], days=days, contracts=["JUN 08"])
    df["front_contract"] = "MAR 08"
    df["deferred_FUT_PX"] += change
    df["front_FUT_PX"] += front_change
    return fut_px_at_another_time(df, pd.Series(100.0, days)).iloc[0]


def test_fut_px_must_move_with_the_front_contract():
    assert _early(0.6, "2008-01-16") and _early(-0.6, "2008-01-16")
    assert not _early(0.3, "2008-01-16")
    # A move of the whole market between the two times of the day is no error
    assert not _early(0.6, "2008-01-16", front_change=0.5)


def test_the_front_contract_is_a_yardstick_until_the_fifth_delivery_day():
    """March 2008: deliveries from Monday the 3rd. From the 10th hardly anybody trades it."""
    assert _early(0.6, "2008-03-07") and not _early(0.6, "2008-03-10")
    assert not _early(0.6, "2008-08-25")


# --- The cheapest bond --------------------------------------------------------------------


def _switch(new_bond_price, crsp_of_new=None, crsp_of_old=99.0, contract="SEP 25"):
    """OLD is the CTD on the first day and NEW on the second. Same coupon and maturity, so
    the cheaper price is the cheaper bond. One point is about 200 bp."""
    futures = pd.DataFrame(
        {
            "Date": pd.to_datetime(["2025-04-07", "2025-04-08"]),
            "px_last": 110.0,
            "futures_price": 110.0,
            "fut_ctd_cusip": ["OLD", "NEW"],
            "fut_cnvs_factor": 0.9,
            "clean_price": [99.0, new_bond_price],
            "current_contract_month_yr": ["SEP 25", contract],
        }
    )
    futures = _delivery_dates_from_contract_month(futures, "10Y")
    bonds = pd.DataFrame(
        {"tcusip": ["OLD", "NEW"], "coupon_rate": 4.0, "maturity": pd.Timestamp("2032-05-31")}
    )
    crsp = pd.DataFrame(
        {
            "tcusip": ["OLD", "NEW"],
            "caldt": pd.Timestamp("2025-04-08"),
            "clean_price": [crsp_of_old, crsp_of_new or new_bond_price],
        }
    )
    return wrong_bond_days(futures, bonds, crsp).tolist()


def test_a_new_bond_must_be_cheaper_than_the_old_one():
    assert _switch(new_bond_price=100.0) == [False, True]
    assert _switch(new_bond_price=98.0) == [False, False]
    # Too close to call
    assert _switch(new_bond_price=99.1) == [False, False]


def test_a_gap_between_the_two_sources_is_no_proof():
    """Bloomberg's price is 1 point above CRSP's for the new bond, so for the old one too."""
    assert _switch(new_bond_price=100.0, crsp_of_new=99.0) == [False, False]


def test_no_bond_check_without_a_price_or_across_a_roll():
    assert _switch(new_bond_price=100.0, crsp_of_old=NONE) == [False, False]
    assert _switch(new_bond_price=100.0, contract="DEC 25") == [False, False]


# --- Days in the data that we looked at one by one ----------------------------------------


def _reason(left_out, tenor, day):
    row = left_out[(left_out["tenor"] == tenor) & (left_out["Date"] == day)]
    return None if row.empty else row["reason"].iloc[0]


@pytest.mark.parametrize(
    "tenor, day, reason",
    [
        # The same price as the front contract
        ("2Y", "2018-04-02", "placeholder"),
        ("10Y", "2020-09-22", "placeholder"),
        ("10Y", "2020-09-23", "placeholder"),
        ("30Y", "2012-03-22", "placeholder"),
        ("30Y", "2012-03-26", "placeholder"),
        ("30Y", "2014-03-25", "placeholder"),
        # First day after a roll without a trade; the distance is 0.8 points higher next day
        ("30Y", "2017-03-23", "placeholder"),
        # First price 0.6 to 1.1 points off, against the front contract on the next day
        ("10Y", "2013-12-20", "first price corrected"),
        ("20Y", "2014-03-24", "first price corrected"),
        ("20Y", "2021-09-22", "first price corrected"),
        ("30Y", "2024-12-20", "first price corrected"),
        # FUT_PX 0.7 and 0.8 points above PX_LAST while the front contract did not move
        ("5Y", "2005-03-22", "FUT_PX at another time"),
        ("20Y", "2006-07-03", "FUT_PX at another time"),
        # The old outlier rule missed this one: +129 bp between days near -110
        ("5Y", "2008-03-04", "FUT_PX at another time"),
        # A bond that was not issued yet, and one that was CTD for a single day
        ("5Y", "2008-02-28", "wrong bond"),
        ("30Y", "2019-05-10", "wrong bond"),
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


def test_the_10y_blocks_of_2022_and_2023_are_there(raw, bonds, basis, left_out):
    """100 to 270 bp below zero, and real: the contract traded on each of these days, both
    futures prices agree, and the bond price is CRSP's up to the time of the day."""
    blocks = _seven_year_note_days(raw)
    value = basis["adjusted"]["10Y"].reindex(blocks.index)
    assert len(blocks) == 38 and value.notna().all()
    assert value.between(-275, -100).all()
    assert blocks["FUT_PX"].notna().all()
    assert (blocks["FUT_PX"] - blocks["PX_LAST"]).abs().max() < 0.35
    crsp = bonds.set_index(["tcusip", "caldt"])["clean_price"]
    crsp = crsp.reindex(list(zip(blocks["FUT_CTD_CUSIP"], blocks.index))).to_numpy()
    price = blocks["PX_LAST"] * blocks["FUT_CNVS_FACTOR"] + blocks["FUT_CTD_GROSS_BASIS"] / 32
    assert (price - crsp).abs().max() < 0.25


def test_the_blocks_end_with_a_new_bond_and_not_with_a_new_futures_price(raw, basis):
    """When the next 7-year note becomes the CTD, the basis jumps to about zero, but the
    distance between the two contracts moves by less than 0.1 points."""
    blocks = _seven_year_note_days(raw)
    distance = (raw[10, 1]["PX_LAST"] - raw[10, 2]["PX_LAST"]).dropna()
    value = basis["adjusted"]["10Y"].dropna()
    for _, days in blocks.groupby("CURRENT_CONTRACT_MONTH_YR"):
        last = days.index[-1]
        after = value.index[value.index > last][0]
        assert value[after] - value[last] > 100
        assert abs(distance[after] - distance[last]) < 0.1


def test_a_new_two_year_note_is_no_error(raw, basis):
    """March 31, 2005: the CTD changes to the note issued that day and the basis rises by 75 bp.
    The same bond gives the same implied repo on the next days, when the contract is the
    front one."""
    assert "2005-03-31" in basis["adjusted"]["2Y"].dropna().index
    today = raw[2, 2].loc["2005-03-31"]
    later = raw[2, 1].loc["2005-04-01":"2005-04-06"]
    assert set(later["FUT_CTD_CUSIP"]) == {today["FUT_CTD_CUSIP"]}
    assert (later["FUT_IMPLIED_REPO_RT"] - today["FUT_IMPLIED_REPO_RT"]).abs().max() < 0.1


@pytest.mark.parametrize("tenor", TENORS)
def test_no_placeholder_is_left(basis, raw, tenor):
    """Counted another way: from each roll, walk until the distance to the front moves."""
    front, deferred = raw[TENOR_YEARS[tenor], 1], raw[TENOR_YEARS[tenor], 2]
    deferred = deferred[deferred["CURRENT_CONTRACT_MONTH_YR"].notna()].loc[SAME_TIME_START:]
    kept = set(basis["adjusted"][tenor].dropna().index)
    found = 0
    for _, days in deferred.groupby("CURRENT_CONTRACT_MONTH_YR"):
        start = None
        for day, row in days.iterrows():
            distance = front["PX_LAST"].get(day, np.nan) - row["PX_LAST"]
            start = distance if start is None else start
            if abs(distance - start) > 1e-6:
                break
            if np.isnan(row["FUT_PX"]) or distance == 0:
                found += 1
                assert day not in kept
    assert found > 30


def test_most_placeholders_did_not_trade():
    """The authors' file has the time to maturity only on days with volume.

    One in seven of the 10Y placeholders had a trade (6 of 41, two of them with exactly the
    price of the front contract), one in twenty or fewer in the other tenors.
    """
    if not REFERENCE.exists():
        pytest.skip(f"Replication reference data not found: {REFERENCE}")
    reference = pd.read_stata(REFERENCE).set_index("date")
    for tenor, limit in zip(TENORS, [0.06, 0.06, 0.2, 0.06, 0.04]):
        prices = load_contract_prices(tenor).loc[: reference.index.max()]
        days = prices.index[placeholder_days(prices)].intersection(reference.index)
        traded = reference.loc[days, f"tfut_{tenor[:-1]}_ttm"].notna()
        assert len(days) > 30 and traded.mean() < limit


def test_left_out_and_published_days_add_up(basis, left_out, data):
    """Each day with an implied repo and OIS is in one of the two files."""
    repo = pd.read_parquet(data("implied_repo_delivery_adjusted.parquet")).set_index("Date")
    ois = pd.read_parquet(data("ois_at_holding_period.parquet")).set_index("Date")
    for tenor in TENORS:
        days = (repo[tenor] - ois[tenor]).dropna().index
        out = left_out.loc[left_out["tenor"] == tenor, "Date"]
        assert out.is_unique
        assert set(days) == set(out) ^ set(basis["adjusted"][tenor].dropna().index)
