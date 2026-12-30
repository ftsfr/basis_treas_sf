"""
The main series and the other ways to calculate the basis (``calc_basis_versions.py``).

Made-up notes and contracts with known answers first, then the data. Two things matter
most: a note that is not issued yet must not bring in anything from a later day, and it
must remove the jump of the basis when that note is issued.
"""

import numpy as np
import pandas as pd
import pytest

import calc_basis_bloomberg
import calc_basis_delivery_adjusted as adjusted
from calc_basis_versions import (
    COLUMNS,
    MIN_GAIN,
    add_spread,
    add_unissued,
    front_delivery_month,
    on_the_run_yield,
    pick_front,
    unissued_candidates,
    upcoming_notes,
)
from conftest import DATA_DIR
from create_ftsfr_datasets import to_ftsfr_long
from format_bbg_basis_treas_sf import load_ois

DAY = pd.Timestamp("2023-08-10")


def _notes(years, last_days, coupon=4.0, dates=(DAY,), yield_bps=400.0):
    """CRSP rows of notes that mature on ``last_days``, each issued ``years`` before."""
    maturity = pd.to_datetime(last_days)
    notes = pd.DataFrame({"maturity": maturity, "issued": maturity - pd.DateOffset(years=years)})
    notes["cusip"] = [f"{years}Y{day:%Y%m%d}" for day in maturity]
    notes = notes.assign(
        term_at_issue=12 * years, coupon_rate=coupon, reopened=pd.NaT, yield_bps=yield_bps
    )
    return pd.concat([notes.assign(Date=pd.Timestamp(day)) for day in dates], ignore_index=True)


def _futures(contract="DEC 23", tenor="2Y", dates=(DAY,), price=101.5, clean=99.0):
    days = pd.DataFrame(
        {
            "Date": pd.to_datetime(list(dates)),
            "futures_price": price,
            "fut_ctd_cusip": "OLD",
            "clean_price": clean,
            "current_contract_month_yr": contract,
        }
    )
    return adjusted._delivery_dates_from_contract_month(days, tenor)


TWO_YEARS = ["2025-03-31", "2025-04-30", "2025-05-31", "2025-06-30", "2025-07-31"]


# --- Which notes come next ----------------------------------------------------------------


def _next(contract, tenor, bonds, day=DAY):
    days = adjusted.usable_days(_futures(contract, tenor, [day]))
    notes = upcoming_notes(days, bonds, tenor)
    return [] if notes.empty else notes[["issued", "maturity"]].map(lambda d: f"{d:%Y-%m-%d}").values.tolist()


def test_the_next_two_year_notes():
    """One on the last day of each month. September 30 was a Saturday, December 31 a Sunday.

    The December contract takes notes from September 1 to December 31, 2025, so the next
    one, of August 31, is too short.
    """
    assert _next("DEC 23", "2Y", _notes(2, TWO_YEARS)) == [
        ["2023-10-02", "2025-09-30"],
        ["2023-10-31", "2025-10-31"],
        ["2023-11-30", "2025-11-30"],
        ["2024-01-02", "2025-12-31"],
    ]


def test_a_month_without_a_new_note_does_not_change_the_rhythm():
    """The Treasury sometimes sells an old note again; then CRSP has no new one that month."""
    gap = [day for day in TWO_YEARS if day != "2025-06-30"]
    assert len(_next("DEC 23", "2Y", _notes(2, gap))) == 4


def test_the_end_of_february():
    bonds = _notes(2, ["2025-11-30", "2025-12-31"], dates=["2024-01-10"])
    found = _next("MAR 24", "2Y", bonds, pd.Timestamp("2024-01-10"))
    assert found == [["2024-01-31", "2026-01-31"], ["2024-02-29", "2026-02-28"], ["2024-04-01", "2026-03-31"]]


def test_seven_and_ten_year_notes():
    """The 10-year note comes every quarter on the 15th. Until 2023 the 10Y contract took it."""
    day = pd.Timestamp("2022-08-10")
    tens = _notes(10, ["2032-02-15", "2032-05-15"], dates=[day])
    sevens = _notes(7, ["2029-06-30", "2029-07-31"], dates=[day])
    assert _next("DEC 22", "10Y", tens, day) == [["2022-08-15", "2032-08-15"], ["2022-11-15", "2032-11-15"]]
    # The note of December 31 comes after the last delivery day, December 30
    assert [m for _, m in _next("DEC 22", "10Y", sevens, day)] == [
        "2029-08-31", "2029-09-30", "2029-10-31", "2029-11-30",
    ]  # fmt: skip
    tens = _notes(10, ["2033-02-15", "2033-05-15"])
    assert _next("DEC 23", "10Y", tens) == []


def test_a_term_that_is_not_sold_any_more():
    old = _notes(7, ["2000-01-15", "2000-04-15"], dates=["2005-08-10"])
    assert _next("DEC 05", "10Y", old, pd.Timestamp("2005-08-10")) == []
    assert _next("DEC 23", "20Y", _notes(2, TWO_YEARS)) == []


# --- Their price --------------------------------------------------------------------------


def test_yield_on_a_line_between_the_last_issues():
    """The older 2-year note, the note of tomorrow and one from last year do not count."""
    bonds = pd.concat(
        [
            _notes(2, ["2025-06-30"], yield_bps=900.0),
            _notes(2, ["2025-07-31"], yield_bps=480.0),
            _notes(3, ["2026-07-31"], yield_bps=440.0),
            _notes(2, ["2025-08-11"], yield_bps=900.0),
            _notes(5, ["2027-01-31"], yield_bps=900.0),
        ],
        ignore_index=True,
    )
    asked = pd.DataFrame(
        {"Date": DAY, "maturity": pd.to_datetime(["2025-07-31", "2026-01-29", "2026-07-31", "2030-01-01"])}
    )
    found = on_the_run_yield(asked, bonds)
    half = 480 - 40 * 182 / 365
    assert found.tolist() == pytest.approx([480, half, 440, 440])


def _candidates(yields=(480.0, 440.0), named_crsp=99.0, clean=99.0):
    """The 2Y candidates of one day. Bloomberg names OLD, whose dv01 is 0.02."""
    bonds = pd.concat(
        [_notes(2, TWO_YEARS, yield_bps=yields[0]), _notes(3, ["2026-07-31"], yield_bps=yields[1])]
    )
    old = _notes(5, ["2025-11-30"]).assign(cusip="OLD", crsp_price=named_crsp, dv01=0.02)
    bonds = pd.concat([bonds, old], ignore_index=True)
    return unissued_candidates(_futures(clean=clean), bonds, "2Y", pd.Series(dtype=float))


def test_coupon_price_and_delivery_window():
    """At a flat 4.80% the auction sets 4.75%, so the note is worth a little less than 100.

    Coupon and yield decide the price: 0.05 a year for two years is 0.095 of present value.
    """
    notes = _candidates((480.0, 480.0)).set_index("maturity")
    assert (notes["coupon_rate"] == 4.75).all()
    assert notes["clean_price"].between(99.88, 99.90).all()
    # (4.75 / 2) at 6% for 22 months, from the table of the exchange
    assert notes.loc["2025-10-31", "factor"] == pytest.approx(0.9785, abs=2e-4)
    first = notes["fut_dlv_dt_first"].dt.strftime("%Y-%m-%d").tolist()
    # The contract opens on December 1; the last note cannot be delivered before its issue
    assert first == ["2023-12-01"] * 3 + ["2024-01-02"]
    assert notes["cusip"].isna().all()


def test_the_gap_between_bloomberg_and_crsp_moves_the_yield():
    """Bloomberg 0.2 points above CRSP is 10 bps of yield at a dv01 of 0.02."""
    plain, moved = _candidates(), _candidates(clean=99.2)
    assert (plain["yield_bps"] - moved["yield_bps"]).tolist() == pytest.approx([10] * len(plain))
    assert (moved["clean_price"] > plain["clean_price"] - 0.2).all()


def test_a_low_yield_has_a_coupon_of_one_eighth():
    assert (_candidates((10.0, 10.0))["coupon_rate"] == 0.125).all()


# --- When it counts -----------------------------------------------------------------------


def test_only_a_clear_gain_counts():
    days = pd.date_range("2023-08-07", periods=4)
    index = pd.MultiIndex.from_product([days, ["2Y"]], names=["Date", "tenor"])
    first, last = pd.Timestamp("2023-12-01"), pd.Timestamp("2024-01-03")

    def choice(spread, delivery, days):
        columns = {"implied_repo_bps": 500 + spread, "ois": 500.0, "futures_price": 101.5}
        return pd.DataFrame({"spread": spread, "optimal_delivery_date": delivery, **columns}, days)

    observed = choice(-20.0, last, index).assign(cusip="OLD")
    unissued = choice(-20 + np.array([MIN_GAIN, MIN_GAIN + 0.1, -50]), first, index[:3])
    out = add_unissued(observed, unissued)
    assert out["uses_unissued"].tolist() == [False, True, False, False]
    assert out["basis"].tolist() == pytest.approx([-20, MIN_GAIN - 19.9, -20, -20])
    # Nobody knows the CUSIP of a note before its announcement
    assert out["ctd_cusip"].isna().tolist() == [False, True, False, False]
    # All inputs are those of the same bond
    assert out["delivery_date"].tolist() == [last, first, last, last]
    assert (out["implied_repo"] - out["ois"]).tolist() == pytest.approx(out["basis"].tolist())


def test_the_ftsfr_file_takes_the_main_series():
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2023-08-08", "2023-08-07", "2023-08-07"]),
            "tenor": [2, 2, 30],
            "basis": [1.0, np.nan, 3.0],
            "basis_issued_only": [-9.0, -9.0, -9.0],
        }
    )
    out = to_ftsfr_long(df)
    assert list(out.columns) == ["unique_id", "ds", "y"]
    assert out["unique_id"].tolist() == ["Treasury_SF_2Y", "Treasury_SF_30Y"]
    assert out["y"].tolist() == [1.0, 3.0] and out["ds"][0] == pd.Timestamp("2023-08-08")


# --- The front contract and the net basis -------------------------------------------------


@pytest.mark.parametrize(
    "last_day, next_day, month",
    [
        ("2024-02-22", "2024-02-23", "2024-03-01"),
        # Memorial Day is in between
        ("2024-05-23", "2024-05-24", "2024-06-01"),
        # Sunday, and then Labor Day: the first delivery day is September 3
        ("2024-08-23", "2024-08-26", "2024-09-01"),
        # Thanksgiving, and December 1 is a Sunday
        ("2024-11-21", "2024-11-22", "2024-12-01"),
    ],
)
def test_roll_five_business_days_before_the_delivery_month(last_day, next_day, month):
    found = front_delivery_month(pd.DatetimeIndex([last_day, next_day]))
    following = pd.Timestamp(month) + pd.DateOffset(months=3)
    assert found.tolist() == [pd.Timestamp(month), following]


def test_front_contract_has_gaps_and_no_substitutes():
    """A day without a price of the front contract stays empty; so does a bond holiday."""
    dates = pd.to_datetime(["2024-02-20", "2024-02-21", "2024-02-22", "2024-02-23"])

    def rows(month, days, spread):
        index = pd.MultiIndex.from_product([days, ["2Y"]], names=["Date", "tenor"])
        return pd.DataFrame({"delivery_month": pd.Timestamp(month), "spread": spread}, index=index)

    near = rows("2024-03-01", dates[[0, 2, 3]], 1.0)
    deferred = rows("2024-06-01", dates, 2.0)
    front = pick_front(near, deferred, dates)
    assert front["spread"].droplevel("tenor").to_dict() == {dates[0]: 1, dates[2]: 1, dates[3]: 2}
    assert len(pick_front(near, deferred, dates[1:])) == 2


def test_net_basis_by_hand(tmp_path):
    """A 6% note at par, factor 1, futures 99, delivery after 90 days, OIS 2%.

    From May 15 to August 13 the note earns 6 / 2 * 90 / 184 and costs 2% * 90 / 360 of
    100: a carry of 0.9674. The gross basis is one point, so the net basis is 0.0326
    points, or 1.0435 of 32nds. The trade earns that much less than OIS.
    """
    trade, settlement = pd.Timestamp("2023-05-12"), pd.Timestamp("2023-05-15")
    curve = {"USSOA CMPN Curncy": 2.0, "USSOF CMPN Curncy": 2.0}
    pd.DataFrame({"Date": [trade], **curve}).to_parquet(tmp_path / "ois.parquet")
    delivery = settlement + pd.Timedelta(days=90)
    m = 3 * 90 / 184
    choice = pd.DataFrame(
        {
            "tenor": "2Y", "implied_repo_bps": (99 + m - 100) / (100 * 90 / 360) * 10_000,
            "holding_period_days": 90, "optimal_delivery_date": delivery, "clean_price": 100.0,
            "futures_price": 99.0, "factor": 1.0, "coupon_rate": 6.0,
            "maturity": pd.Timestamp("2025-05-15"), "settlement_date": settlement,
        },
        index=pd.DatetimeIndex([trade], name="Date"),
    )  # fmt: skip
    out = add_spread(choice, tmp_path).iloc[0]
    assert out["net_basis_32nds"] == pytest.approx(32 * (1 - m + 0.5), abs=1e-9)
    assert out["net_basis_32nds"] == pytest.approx(1.0435, abs=1e-3)
    # The same loss as a rate on 100 for 90 days
    assert out["spread"] == pytest.approx(-(1 - m + 0.5) / 100 * 4 * 10_000)


# --- The data -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def versions(data):
    return pd.read_parquet(data("treasury_sf_basis.parquet"))


def test_the_ftsfr_file_is_the_main_series(data, versions):
    """The same days and the same values, to the last digit."""
    published = pd.read_parquet(data("ftsfr_treasury_sf_basis.parquet"))
    ours = versions.dropna(subset=["basis"])
    names = "Treasury_SF_" + ours["tenor"].astype(str) + "Y"
    ours = pd.Series(ours["basis"].to_numpy(), [names, ours["date"]]).sort_index()
    published = published.set_index(["unique_id", "ds"])["y"].sort_index()
    assert len(ours) == len(published)
    assert (ours.index == published.index).all() and (ours == published).all()


# The file ftsfr_treasury_sf_basis_bbg.parquet as it was published until December 2026, with
# the days on which the contract did not trade. By tenor: days, sum of the values, sum of
# their squares, and sum of value times days since 2000
OLD_BLOOMBERG_FILE = {
    2: (5235, -154649.16212222, 17275948.03774270, -614384939.57874441),
    5: (5231, -73384.86695556, 10116139.04662105, -200343891.35493886),
    10: (5220, -144419.91326667, 17731714.30690834, -472102559.50004447),
    20: (5233, -121748.63420000, 8574856.84175775, -677228830.12867212),
    30: (3835, -72733.54645000, 14151553.36662242, -640259096.98891664),
}


def test_the_bloomberg_column_is_the_old_file_without_the_days_without_a_trade(data, versions):
    """The column has the values of the file ftsfr_treasury_sf_basis_bbg, which is gone."""
    futures = pd.read_parquet(data("treasury_df.parquet"))
    futures = futures[futures["Date"] <= "2025-05-30"]
    # With an unknown volume no day goes
    inputs = [load_ois(DATA_DIR), pd.read_parquet(data("last_day.parquet"))]
    old = calc_basis_bloomberg.calc_treasury_bbg(futures.assign(Vol_2=np.nan), *inputs)
    old = old.set_index("Date").rename(columns=lambda c: int(c[len("Treasury_SF_") : -1]))
    old.columns.name = "tenor"
    old = old.stack().dropna()
    for tenor, known in OLD_BLOOMBERG_FILE.items():
        one = old.xs(tenor, level="tenor")
        days = (one.index - pd.Timestamp("2000-01-01")).days
        found = [len(one), one.sum(), (one**2).sum(), (one * days).sum()]
        assert found == pytest.approx(known, rel=1e-9), tenor

    new = versions.set_index(["date", "tenor"])["basis_bloomberg"].dropna().sort_index()
    new = new.loc[:"2025-05-30"]
    assert new.index.isin(old.index).all()
    assert (new == old.reindex(new.index)).all()
    volume = futures.set_index(["Date", "Tenor"])["Vol_2"].rename_axis(["date", "tenor"])
    gone = old.index.difference(new.index)
    assert len(gone) == 2444 and (volume.reindex(gone) == 0).all()


def test_one_row_per_day_and_tenor(versions):
    assert list(versions.columns) == COLUMNS
    assert not versions.duplicated(["date", "tenor"]).any()
    assert versions["tenor"].unique().tolist() == [2, 5, 10, 20, 30]
    values = versions[[c for c in COLUMNS if c.startswith("basis")]]
    assert values.notna().any(axis=1).all() and (values.count() > 20_000).all()
    assert versions["delivery_month"].notna().all()
    left = (versions["delivery_month"] - versions["date"]).dt.days
    assert left.between(55, 185).all()


def test_a_user_can_follow_a_number(versions, choice):
    """The basis is the implied repo minus OIS, and the inputs are there on the same days."""
    has = versions["basis"].notna()
    assert ((versions["implied_repo"] - versions["ois"] - versions["basis"])[has] == 0).all()
    for column in ["implied_repo", "ois", "delivery_date", "futures_price"]:
        assert versions[column].notna().equals(has), column
    assert versions["ctd_cusip"].notna().equals(has & ~versions["uses_unissued"])
    assert not versions[~has]["uses_unissued"].any()
    # Never a day without a trade
    assert (versions[has]["volume"] != 0).all() and versions[has]["volume"].isna().sum() < 15
    days = versions[has].assign(tenor=versions["tenor"].astype(str) + "Y").set_index(["tenor", "date"])
    same = choice.reindex(days.index)
    assert (days["futures_price"] == same["futures_price"]).all()
    assert (days["delivery_month"] == same["delivery_month"]).all()
    issued = ~days["uses_unissued"]
    assert (days["ctd_cusip"] == same["cusip"])[issued].all()
    assert (days["delivery_date"] == same["optimal_delivery_date"])[issued].all()
    late = (days["delivery_date"] - days["delivery_month"]).dt.days
    assert late.between(0, 36).all()


def test_unissued_notes_only_raise_the_basis_and_only_where_they_say_so(versions):
    used = versions["uses_unissued"]
    both = versions.dropna(subset=["basis", "basis_issued_only"])
    gain = both["basis"] - both["basis_issued_only"]
    assert (gain[~both["uses_unissued"]] == 0).all() and (gain[both["uses_unissued"]] > MIN_GAIN).all()
    # Each of the two has its own outliers, on a few days
    alone = versions["basis"].notna() != versions["basis_issued_only"].notna()
    assert 0 < alone.sum() < 30
    assert set(versions[used]["tenor"]) == {2, 10}


@pytest.fixture(scope="module")
def both_contracts(versions, choice):
    """The days of the main series with ``issued_bond``, the best bond that is issued."""
    df = versions.dropna(subset=["basis"]).copy()
    df["tenor"] = df["tenor"].astype(str) + "Y"
    bond = choice["cusip"].rename("issued_bond").rename_axis(["tenor", "date"])
    return df.set_index(["tenor", "date"]).join(bond).reset_index()


def _front_month(df):
    return df["date"].map(front_delivery_month(pd.DatetimeIndex(df["date"].unique())))


def test_the_two_year_contract_of_2004_and_2005_is_priced_from_a_future_note(both_contracts):
    """On nearly every day."""
    early = both_contracts[both_contracts["date"].dt.year.isin([2004, 2005])]
    early = early[early["tenor"] == "2Y"]
    assert early["uses_unissued"].mean() > 0.95
    assert early["basis_issued_only"].median() < -140 and early["basis"].median() > -50


@pytest.mark.parametrize("tenor", ["2Y", "10Y"])
def test_with_the_unissued_note_the_basis_is_closer_to_the_nearer_contract(both_contracts, tenor):
    """The nearer contract has another basket and does not need that note, so it is a second
    opinion on the level of the basis."""
    df = both_contracts[both_contracts["uses_unissued"] & (both_contracts["tenor"] == tenor)]
    df = df[_front_month(df) < df["delivery_month"]]
    assert len(df) > 100
    distance = df[["basis_issued_only", "basis"]].sub(df["basis_front_contract"], axis=0).median()
    assert distance["basis_issued_only"] < -35 and abs(distance["basis"]) < 20


def test_the_basis_jumps_less_when_a_new_note_becomes_the_cheapest(versions, both_contracts, real_bonds):
    """The same contract, the median of three days before and three days from that day on.

    With issued notes only, the basis jumps by 18 (10Y) and 40 bps (2Y) in the median.
    """
    issued = real_bonds.drop_duplicates("cusip").set_index("cusip")["issued"]
    # After the roll, the contract goes on in the column of the front contract
    front = versions.dropna(subset=["basis_front_contract"])
    later = pd.DataFrame(
        {
            "tenor": front["tenor"].astype(str) + "Y",
            "date": front["date"],
            "delivery_month": _front_month(front),
            "value": front["basis_front_contract"],
        }
    )
    first = both_contracts.assign(value=both_contracts["basis_issued_only"])[later.columns]
    life = pd.concat([first, later])
    life = life.drop_duplicates(["tenor", "delivery_month", "date"]).sort_values("date")
    jumps = []
    for (tenor, contract), one in both_contracts.groupby(["tenor", "delivery_month"]):
        one = one.sort_values("date").reset_index(drop=True)
        same = life[(life["tenor"] == tenor) & (life["delivery_month"] == contract)]
        bond, before = one["issued_bond"], one["date"].shift()
        for i in np.flatnonzero((bond != bond.shift()) & (bond.map(issued) > before)):
            after = same[same["date"] >= one["date"][i]].head(3)["value"]
            if i >= 3 and len(after) == 3:
                three = one.loc[i - 3 : i - 1]
                change = after.median() - three[["basis_issued_only", "basis"]].median()
                jumps.append([tenor, three["uses_unissued"].any(), *change])
    jumps = pd.DataFrame(jumps, columns=["tenor", "used", "issued_only", "main"])
    jumps = jumps.set_index("tenor")
    assert (jumps.groupby("tenor").size()[["2Y", "10Y"]] >= [15, 45]).all()
    size = jumps[["issued_only", "main"]].abs().groupby("tenor").median()
    assert size.loc["10Y", "main"] < 0.6 * size.loc["10Y", "issued_only"], size
    assert size.loc["2Y", "main"] < 0.4 * size.loc["2Y", "issued_only"], size
    # The largest one, in December 2023, is gone
    assert jumps["issued_only"].max() > 240 and jumps["main"].abs().max() < 45
    # The estimate is a little too high in the 10Y, so the basis falls somewhat
    assert -15 < jumps[jumps["used"]].loc["10Y", "main"].median() < 0


@pytest.fixture(scope="module")
def two_contracts(data, real_bonds):
    """Futures inputs and the price gap of the other contracts."""
    for years in (2, 5, 10, 20, 30):
        data(f"treasury_{years}y_2.parquet")
    return adjusted.load_futures_and_gaps(real_bonds)


@pytest.mark.parametrize("tenor, day", [("2Y", "2005-05-16"), ("10Y", "2018-02-08"), ("10Y", "2023-03-27")])
def test_nothing_from_a_later_day(real_bonds, two_contracts, tenor, day):
    """The value of a day is the same if every later price, coupon and issue is missing, or wrong."""
    futures, gap = two_contracts[tenor]
    day = pd.Timestamp(day)
    today = futures[futures["Date"] == day]
    full = unissued_candidates(today, real_bonds, tenor, gap)
    assert len(full) > 2

    known = real_bonds[(real_bonds["Date"] <= day) & (real_bonds["issued"] <= day)]
    pd.testing.assert_frame_equal(full, unissued_candidates(today, known, tenor, gap))

    wrong = real_bonds.copy()
    late = (wrong["Date"] > day) | (wrong["issued"] > day)
    wrong.loc[late, ["yield_bps", "coupon_rate", "crsp_price"]] *= 3
    pd.testing.assert_frame_equal(full, unissued_candidates(today, wrong, tenor, gap))


def test_the_schedule_is_the_one_that_came(real_bonds, two_contracts):
    """Of the expected notes, 96% came. The others were sold as an old note once more."""
    real = real_bonds.drop_duplicates("cusip")
    for tenor, years in (("2Y", 2), ("10Y", 7)):
        days = adjusted.usable_days(two_contracts[tenor][0])
        notes = upcoming_notes(days[days["Date"] >= "2009-06-01"], real_bonds, tenor)
        expected = set(notes.loc[notes["term_at_issue"] == 12 * years, "maturity"])
        came = real[real["term_at_issue"] == 12 * years]
        assert len(expected) > 180
        assert len(expected - set(came["maturity"])) <= 0.05 * len(expected)
        between = came[(came["issued"] > "2010-01-01") & (came["issued"] < "2025-05-30")]
        assert set(between["maturity"]) <= expected


def test_the_yield_is_that_of_the_market_before_the_issue_day(data, two_contracts, real_bonds):
    """CRSP has some quotes from the days between auction and issue. We do not use them."""
    quotes = pd.read_parquet(data("crsp_treasury_notes_bonds.parquet"))
    quotes = quotes[quotes["caldt"] < quotes["tdatdt"]]
    quotes = quotes.rename(columns={"caldt": "Date", "tmatdt": "maturity", "clean_price": "crsp_price"})
    quotes = quotes[["Date", "maturity", "crsp_price", "coupon_rate"]]
    quotes = quotes.astype({"crsp_price": float, "coupon_rate": float})
    for tenor in ("2Y", "10Y"):
        futures, other = two_contracts[tenor]
        ours = unissued_candidates(futures, real_bonds, tenor, other)
        gap = adjusted.price_gap(futures, real_bonds)
        ours["ours"] = ours["yield_bps"] + ours["Date"].map(gap)
        ours = ours[["Date", "maturity", "ours"]].dropna()
        both = ours.merge(quotes, on=["Date", "maturity"]).drop_duplicates(["Date", "maturity"])
        error = both["ours"] - adjusted.add_yields(both.reset_index(drop=True))["yield_bps"].to_numpy()
        assert len(error) > 150
        assert abs(error.median()) < 0.5 and error.abs().median() < 1.2


def test_front_contract(versions):
    """Its net basis has the opposite sign of the spread, also where the main series has no value."""
    front = versions.dropna(subset=["basis_front_contract"])
    assert (front.groupby("tenor").size() > [5_200, 5_200, 5_200, 5_200, 3_800]).all()
    assert versions["net_basis_32nds"].notna().equals(versions["basis_front_contract"].notna())
    clear = front[front["basis_front_contract"].abs() > 1]
    assert (np.sign(clear["net_basis_32nds"]) == -np.sign(clear["basis_front_contract"])).all()
    # After the roll it is the contract of the main series
    same = front[_front_month(front) == front["delivery_month"]].dropna(subset=["basis_issued_only"])
    assert len(same) > 1_000
    assert (same["basis_front_contract"] == same["basis_issued_only"]).all()
    # Bond holidays with open futures
    closed = versions["date"].isin(pd.to_datetime(["2011-10-10", "2011-11-11"]))
    assert versions[closed]["basis_front_contract"].isna().all()
