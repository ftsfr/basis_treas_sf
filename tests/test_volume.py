"""
The futures data from WRDS and the filter for days without a trade.

The first part has made-up files with known answers. The second part compares the WRDS
data with Bloomberg's prices, with the paper, and with the authors' own series.
"""

import numpy as np
import pandas as pd
import pytest

import pull_wrds_treasury_futures as pull
from calc_basis_delivery_adjusted import TENOR_YEARS, bond_market_closed
from calc_basis_versions import front_delivery_month
from compare_to_papers import SAMPLE, TABLE_1, TENORS, load_reference
from format_bbg_basis_treas_sf import (
    combine_treasury_futures_data,
    contract_volume,
    deferred_contract_traded,
    wrong_zeros,
)
from made_up import write_crsp, write_wrds_futures

DAYS = pd.bdate_range("2025-04-01", periods=6)
CODE = pull.CONTRACT_CODES["10Y"]
NONE = float("nan")


def _futures(contract="SEP 25", **columns):
    df = pd.DataFrame({"Date": DAYS, "CURRENT_CONTRACT_MONTH_YR": contract})
    return df.assign(FUT_AGGTE_VOL=1_000_000.0, **columns)


def _traded(folder, volume, open_interest=100, front=9.0):
    contracts = [(CODE, "0625", front, 5_000), (CODE, "0925", volume, open_interest)]
    # Another tenor that trades every day says nothing about this one
    contracts.append((pull.CONTRACT_CODES["5Y"], "0925", 8.0, 100))
    write_wrds_futures(folder, contracts, DAYS)
    return deferred_contract_traded(contract_volume(_futures(), "10Y", folder)).tolist()


# --- Made-up files ------------------------------------------------------------------------


def test_only_the_volume_of_the_contract_itself_counts(tmp_path):
    """The front contract trades every day, and so does the sum over all contracts."""
    assert _traded(tmp_path, [5, 0, 7, 0, 1, 2]) == [True, False, True, False, True, True]


def test_a_missing_volume_is_not_a_zero(tmp_path):
    """Before its first row the contract had not traded yet. A gap later on is unknown."""
    assert _traded(tmp_path, [NONE, NONE, 0, 3, NONE, 0]) == [False, False, False, True, True, False]


def test_a_zero_with_more_open_interest_is_not_believed(tmp_path):
    """Open interest cannot rise without a trade. It can fall, for example by a correction."""
    volume, open_interest = [4, 0, 0, 0, 0, 0], [10, 10, 60, 60, 55, 55]
    assert _traded(tmp_path, volume, open_interest) == [True, False, True, False, False, False]


def test_a_day_with_zero_in_all_contracts_is_not_believed(tmp_path):
    """If the contract has open interest. Without, it cannot have traded."""
    front = [9, 0, 9, 9, 0, 9]
    assert _traded(tmp_path, 0.0, front=front) == [False, True, False, False, True, False]
    assert not any(_traded(tmp_path, 0.0, open_interest=0, front=front))


def test_px_volume_is_the_fallback(tmp_path):
    """Without the WRDS file. Bloomberg has an empty cell on a day without a trade."""
    futures = _futures(PX_VOLUME=[5, NONE, 7, 0, 1, 2])
    traded = deferred_contract_traded(contract_volume(futures, "10Y", tmp_path))
    assert traded.tolist() == [True, False, True, False, True, True]
    write_wrds_futures(tmp_path, [(CODE, "0925", 1.0, 100)], DAYS)
    assert deferred_contract_traded(contract_volume(futures, "10Y", tmp_path)).all()


def test_no_volume_at_all_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="pull_wrds_treasury_futures.py"):
        contract_volume(_futures(), "10Y", tmp_path)


def test_each_leg_has_the_volume_of_its_own_contract(tmp_path):
    for leg, contract in ((1, "JUN 25"), (2, "SEP 25")):
        one = _futures(contract, PX_LAST=110.0, FUT_IMPLIED_REPO_RT=4.0)
        one.to_parquet(tmp_path / f"treasury_10y_{leg}.parquet", index=False)
    other = (pull.CONTRACT_CODES["5Y"], "0925", 77.0, 100)
    write_wrds_futures(tmp_path, [(CODE, "0625", 9.0, 100), (CODE, "0925", 5.0, 100), other], DAYS)
    out = combine_treasury_futures_data(tmp_path)
    assert (out["Vol_1"] == 9).all() and (out["Vol_2"] == 5).all()


def test_days_without_any_bond_price(tmp_path):
    prices = [99.0, NONE, 99.0, 99.0, NONE, NONE]
    write_crsp(tmp_path, [("BOND", 4.0, "2025-01-15", "2032-05-31", prices)], DAYS)
    # The days after the end of the CRSP file are not checked
    assert bond_market_closed(DAYS, tmp_path).tolist() == [False, True, False, False, False, False]


# --- The pull, without WRDS ---------------------------------------------------------------


@pytest.fixture
def one_pull(monkeypatch):
    """The query and its result, with a connection that only pretends."""
    import wrds_once

    queries = []

    class Connection:
        def raw_sql(self, query, date_cols):
            queries.append(query)
            row = {"contrcode": 2682.0, "contrdate": "0925", "date_": DAYS[1], "settlement": 111.0}
            row |= {"volume": 5.0, "openinterest": 9.0}
            return pd.DataFrame([row, row, row | {"date_": DAYS[0]}])

    monkeypatch.setattr(wrds_once, "connection", lambda username: Connection())
    return pull.pull_treasury_futures(wrds_username="nobody"), queries


def test_the_pull_asks_once_and_only_for_the_five_contracts(one_pull):
    _, queries = one_pull
    assert len(queries) == 1
    assert "IN (3377, 2680, 2682, 3271, 2685)" in queries[0]
    assert "SELECT DISTINCT" in queries[0]


def test_repeated_rows_are_dropped(one_pull, tmp_path):
    """The source has many rows several times."""
    one_pull[0].to_parquet(tmp_path / pull.WRDS_FUTURES_FILE)
    out = pull.load_treasury_futures(tmp_path)
    assert out["Date"].tolist() == list(DAYS[:2])
    assert out["delivery_month"].unique() == [pd.Timestamp("2025-09-01")]
    assert set(out["tenor"]) == {"10Y"}


def test_two_different_rows_for_one_day_are_an_error(one_pull, tmp_path):
    df = one_pull[0]
    df.loc[1, "volume"] += 1
    df.to_parquet(tmp_path / pull.WRDS_FUTURES_FILE)
    with pytest.raises(ValueError, match="two different rows"):
        pull.load_treasury_futures(tmp_path)


# --- The data -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def wrds(data):
    data(pull.WRDS_FUTURES_FILE)
    return pull.load_treasury_futures()


def _with_wrds(raw, wrds, tenor, leg):
    """The Bloomberg rows of one file with the WRDS row of the same contract and day."""
    df = raw[TENOR_YEARS[tenor], leg].reset_index()
    df["delivery_month"] = pd.to_datetime(
        df["CURRENT_CONTRACT_MONTH_YR"], format="%b %y", errors="coerce"
    )
    one = wrds[wrds["tenor"] == tenor].drop(columns="tenor")
    return df.dropna(subset=["delivery_month"]).merge(one, on=["Date", "delivery_month"], how="left")


@pytest.mark.parametrize("leg", [1, 2])
@pytest.mark.parametrize("tenor", TENORS)
def test_settlement_is_px_last(raw, wrds, tenor, leg):
    """Two sources, one price. So each contract code belongs to its tenor.

    Where they differ, WRDS is wrong: its price is almost never a multiple of the tick.
    """
    both = _with_wrds(raw, wrds, tenor, leg).dropna(subset=["settlement"])
    gap = (both["settlement"] - both["PX_LAST"]).abs()
    assert len(both) > 3_500
    assert (gap < 1e-3).mean() > (0.95 if tenor == "20Y" else 0.997)
    assert (gap > 1 / 32).sum() <= 3
    ticks = {"2Y": 256, "5Y": 128, "10Y": 64, "20Y": 32, "30Y": 32}[tenor]
    off = {
        name: ((both[name] * ticks - (both[name] * ticks).round()).abs() > 0.02)
        for name in ("settlement", "PX_LAST")
    }
    assert not off["PX_LAST"].any()
    assert ((gap >= 1e-3) & ~off["settlement"]).sum() <= 4


@pytest.mark.parametrize("tenor", TENORS)
def test_the_volume_is_known(raw, wrds, tenor):
    """A zero is a real one on all but a few days."""
    volume = contract_volume(raw[TENOR_YEARS[tenor], 2].reset_index(), tenor, pull.DATA_DIR)
    assert volume.isna().sum() <= 15
    zeros = wrds[(wrds["tenor"] == tenor) & (wrds["Date"] >= "2004-06-23")]
    assert wrong_zeros(wrds)[zeros.index].sum() <= 25


@pytest.mark.parametrize("name", ["adjusted", "bbg"])
@pytest.mark.parametrize("tenor", TENORS)
def test_number_of_days_in_table_1(basis, name, tenor):
    """The paper counts its days after the same filter."""
    days = basis[name][tenor].loc[SAMPLE].count()
    assert abs(days - TABLE_1.loc[tenor, "days"]) <= 3


@pytest.mark.parametrize("tenor", TENORS)
def test_the_same_days_as_the_authors(basis, tenor):
    """Their file has a value only on days with a volume in Bloomberg."""
    reference = load_reference()
    if reference is None:
        pytest.skip("needs the authors' series, see data_manual/README.md")
    theirs = reference[tenor].loc["2004-06-23":].dropna().index
    ours = basis["bbg"][tenor].loc[: theirs.max()].dropna().index
    assert len(theirs.difference(ours)) <= 3
    assert len(ours.difference(theirs)) <= 10


@pytest.mark.parametrize("tenor", TENORS)
def test_the_roll_by_the_calendar_is_the_roll_of_the_market(wrds, tenor):
    """The open interest moves to the next contract within a few days of our roll: on 97% of
    all days the front contract has the highest one."""
    one = wrds[(wrds["tenor"] == tenor) & (wrds["Date"] >= "2004")]
    table = one.pivot(index="Date", columns="delivery_month", values="open_interest").fillna(0)
    market = table.idxmax(axis=1)
    assert (market == front_delivery_month(market.index)).mean() > 0.97
