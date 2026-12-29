"""
The basket of bonds that the short can deliver, and the conversion factors.

The first part has made-up bonds next to each limit of the rules. The second part compares
with Bloomberg, which names one bond and its factor for each contract and day.
"""

import numpy as np
import pandas as pd
import pytest

from calc_basis_delivery_adjusted import TENOR_YEARS, _settlement_date, load_futures_inputs
from deliverable_bonds import (
    conversion_factor,
    deliverable_bonds,
    is_deliverable,
    load_bonds,
    reopened_on,
)


def _ok(tenor, delivery_month, maturity, term_at_issue=360, cusip="X", reopened=None, day=None):
    month = pd.Timestamp(delivery_month)
    bond = pd.DataFrame(
        {
            "Date": [pd.Timestamp(day) if day else month - pd.DateOffset(months=4)],
            "delivery_month": [month],
            "maturity": [pd.Timestamp(maturity)],
            "term_at_issue": [term_at_issue],
            "cusip": [cusip],
            "reopened": [pd.Timestamp(reopened) if reopened else pd.NaT],
        }
    )
    return bool(is_deliverable(bond, tenor).iloc[0])


# --- The rules, for the March 2024 contract -------------------------------------------------


@pytest.mark.parametrize(
    "tenor, term, inside, outside",
    [
        ("2Y", 24, ["2025-12-01", "2026-03-31"], ["2025-11-30", "2026-04-15"]),
        ("5Y", 60, ["2028-05-01", "2029-02-28"], ["2028-04-30"]),
        ("10Y", 84, ["2030-09-01", "2032-02-29"], ["2030-08-31", "2032-03-01"]),
        ("20Y", 360, ["2039-03-01", "2049-02-15"], ["2039-02-15", "2049-03-01"]),
        ("30Y", 360, ["2049-03-01", "2054-02-15"], ["2049-02-15"]),
    ],
)
def test_limits_of_the_remaining_term(tenor, term, inside, outside):
    assert all(_ok(tenor, "2024-03-01", end, term) for end in inside)
    assert not any(_ok(tenor, "2024-03-01", end, term) for end in outside)


def test_the_upper_limits_are_newer_than_the_contracts():
    """Ten years for the 10Y before June 2023, and none for the 20Y before March 2011."""
    assert _ok("10Y", "2023-03-01", "2033-02-15", 120)
    assert not _ok("10Y", "2023-06-01", "2033-02-15", 120)
    assert _ok("20Y", "2010-12-01", "2040-11-15")
    assert not _ok("20Y", "2011-03-01", "2040-11-15")


def test_a_long_note_with_a_short_rest_is_not_accepted():
    """A 7-year note with two years left is not in the 2Y contract."""
    assert _ok("2Y", "2024-03-01", "2026-01-31", term_at_issue=60)
    assert not _ok("2Y", "2024-03-01", "2026-01-31", term_at_issue=84)
    assert not _ok("10Y", "2024-03-01", "2031-02-15", term_at_issue=360)


def test_a_note_that_was_sold_again_counts_from_that_day_on():
    note = dict(maturity="2027-01-31", term_at_issue=84, reopened="2022-01-31")
    assert not _ok("5Y", "2022-06-01", day="2022-01-28", **note)
    assert _ok("5Y", "2022-06-01", day="2022-01-31", **note)


def test_the_bond_of_february_2031_was_taken_out_of_three_contracts():
    for month, ok in [("2015-03-01", True), ("2015-06-01", False), ("2015-09-01", False), ("2015-12-01", False)]:
        assert _ok("20Y", month, "2031-02-15", cusip="912810FP") == ok
        assert _ok("20Y", month, "2031-02-15", cusip="912810FT")


def test_a_bond_counts_when_the_trade_settles_on_its_issue_day_or_later():
    dates = pd.to_datetime(["2024-01-29", "2024-01-30", "2024-01-31"])
    days = pd.DataFrame(
        {
            "Date": dates,
            "delivery_month": pd.Timestamp("2024-06-01"),
            "settlement_date": _settlement_date(pd.Series(dates)),
        }
    )
    bonds = pd.DataFrame(
        {
            "Date": dates, "cusip": "X", "coupon_rate": 4.0, "crsp_price": 100.0,
            "maturity": pd.Timestamp("2029-01-31"), "issued": pd.Timestamp("2024-01-31"),
            "term_at_issue": 60, "reopened": pd.NaT,
        }
    )  # fmt: skip
    out = deliverable_bonds(days, bonds, "5Y")
    assert list(out["Date"]) == list(dates[1:])


def test_a_second_sale_shows_in_the_amount_outstanding():
    """OLD doubles five years before maturity. SMALL grows by a fifth. OTHER doubles at
    another time. FIVE is a 5-year note from the start."""
    dates = pd.bdate_range("2021-11-01", "2022-05-31")
    maturity = pd.Timestamp("2027-01-31")

    def note(cusip, after, day="2022-01-31", term=84, end=maturity):
        amount = np.where(dates > pd.Timestamp(day) + pd.Timedelta(days=7), after, 35.0)
        return pd.DataFrame(
            {"Date": dates, "cusip": cusip, "outstanding": amount, "maturity": end, "term_at_issue": term}
        )

    other = note("OTHER", 98, end=pd.Timestamp("2028-09-30"))
    df = pd.concat([note("OLD", 98), note("SMALL", 42), other, note("FIVE", 98, term=60)])
    assert reopened_on(df).to_dict() == {"OLD": pd.Timestamp("2022-01-31")}


def test_conversion_factor_by_hand():
    """A 6% bond is worth par at 6%. Without coupon it is the discount factor."""
    assert conversion_factor(6.0, 240, 3) == 1.0
    assert conversion_factor(0.0, 24, 1) == round(1.03**-4, 4)
    # Ten years and five months count as ten years and one quarter for the 10Y ...
    assert conversion_factor(4.0, 125, 3) == conversion_factor(4.0, 123, 3)
    # ... and in full for the 2Y and 5Y
    assert conversion_factor(4.0, 53, 1) > conversion_factor(4.0, 54, 1)


# --- Against Bloomberg ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def all_bonds(data):
    data("crsp_treasury_notes_bonds.parquet")
    return load_bonds()


def test_the_treasury_sold_twelve_old_notes_again(all_bonds):
    """By the auction results of TreasuryDirect: eight as 5-year notes, one as a 3-year and
    three as 2-year notes, up to 2025."""
    found = all_bonds.dropna(subset=["reopened"]).drop_duplicates("cusip").set_index("cusip")
    years = found["maturity"].dt.year - found["reopened"].dt.year
    assert years.to_dict() == {
        "912828RE": 5, "912828RH": 5, "912828M8": 5, "912828N3": 5, "912828W7": 5,
        "912828XT": 5, "912828Z7": 5, "91282CGQ": 5, "912828TY": 3,
        "912828ST": 2, "912828C5": 2, "912828WG": 2,
    }  # fmt: skip


@pytest.mark.parametrize("tenor", list(TENOR_YEARS))
def test_bloombergs_bond_is_in_the_basket_with_the_same_factor(data, all_bonds, tenor):
    """On every day with a CRSP price of that bond, but for one note (the next test)."""
    data(f"treasury_{TENOR_YEARS[tenor]}y_2.parquet")
    days = load_futures_inputs(tenor).dropna(subset=["fut_ctd_cusip", "fut_dlv_dt_first"])
    days = days.assign(
        delivery_month=days["fut_dlv_dt_first"].dt.to_period("M").dt.to_timestamp(),
        settlement_date=_settlement_date(days["Date"]),
    )
    priced = days.merge(
        all_bonds[["Date", "cusip"]], left_on=["Date", "fut_ctd_cusip"], right_on=["Date", "cusip"]
    )
    basket = deliverable_bonds(days, all_bonds, tenor)
    named = basket[basket["cusip"] == basket["fut_ctd_cusip"]]
    assert len(days) - len(priced) <= 5
    missing = priced[~priced["Date"].isin(named["Date"])]
    assert set(missing["cusip"]) == ({"912828FN"} if tenor == "5Y" else set())
    assert (named["factor"] - named["fut_cnvs_factor"]).abs().max() < 1e-9
    size = basket.groupby("Date").size()
    assert size.median() >= 6


def test_the_one_bond_that_bloomberg_should_not_have_named(raw, all_bonds):
    """912828FN (July 31, 2011) for the June 2007 5Y contract: four years and two months
    from June 1, 2007 is August 1, 2011.

    In the delivery month, futures price times factor came to the price of the next note
    (August 2011). If FN had been accepted, buying it and delivering it would have made
    a sure gain on almost every day of the month.
    """
    futures = raw[5, 1].loc["2007-06-01":"2007-06-29", "FUT_PX"]
    over = {}
    for cusip, months in {"912828FN": 49, "912828FS": 50}.items():
        bond = all_bonds[all_bonds["cusip"] == cusip].set_index("Date")
        factor = conversion_factor(bond["coupon_rate"].iloc[0], months, 1)
        over[cusip] = (bond["crsp_price"] - futures * factor).dropna()
    assert (over["912828FN"] < 0).mean() > 0.9 and over["912828FN"].mean() < -0.06
    assert abs(over["912828FS"].mean()) < 0.03
