"""
The choice of the bond together with the delivery day, and the CRSP prices behind it.

Made-up baskets with known answers first, then the data. A wrong price must not win the
search for the best bond, so most of the made-up cases have one.
"""

import numpy as np
import pandas as pd
import pytest

import calc_basis_delivery_adjusted as adjusted
from calc_basis_delivery_adjusted import (
    MAX_PRICE_ERROR,
    SAME_TIME_START,
    _delivery_dates_from_contract_month,
    add_yields,
    bond_candidates,
    calc_implied_repo_for_tenor,
    load_bonds_with_yields,
    price_gap,
)
from compare_to_papers import TENORS, load_basis
from deliverable_bonds import conversion_factor
from made_up import write_crsp

DATES = pd.bdate_range("2023-07-10", periods=10)
# Two notes of the December 2023 2Y contract. LOW has the lower coupon.
HIGH = ("HIGH", 4.5, "2022-10-31", "2025-10-31")
LOW = ("LOW", 0.25, "2020-09-30", "2025-09-30")


def _price(note, bps):
    """Clean price at a yield, on DATES."""
    _, coupon, _, maturity = note
    start = pd.DataFrame(
        {"Date": DATES, "coupon_rate": coupon, "maturity": pd.Timestamp(maturity), "crsp_price": 95.0}
    )
    y = np.broadcast_to(np.asarray(bps, dtype=float), len(DATES))
    for _ in range(8):
        now = add_yields(start)
        start["crsp_price"] += (now["yield_bps"] - y) * now["dv01"]
    return start["crsp_price"].to_numpy()


def _choose(folder, high, low, bloomberg=None, named="HIGH", futures=101.55, other_gap=None, dates=DATES):
    """The choice for the 2Y. ``high`` and ``low`` are CRSP prices; ``bloomberg`` is its
    price of the bond that it names (the CRSP price if not given). Three days before the
    first one have its prices, so that every day has something to compare with."""
    crsp_days = pd.bdate_range(end=DATES[-1], periods=len(DATES) + 3)
    crsp = [(*note, np.pad(price, (3, 0), "edge")) for note, price in ((HIGH, high), (LOW, low))]
    write_crsp(folder, crsp, crsp_days)
    own = {"HIGH": high, "LOW": low}[named] if bloomberg is None else bloomberg
    coupon, months = {"HIGH": (4.5, 22), "LOW": (0.25, 21)}[named]
    days = pd.DataFrame(
        {
            "Date": DATES,
            "px_last": futures,
            "futures_price": futures,
            "fut_ctd_cusip": named,
            "fut_cnvs_factor": float(conversion_factor(coupon, months, 1)),
            "clean_price": own,
            "current_contract_month_yr": "DEC 23",
        }
    )
    days = _delivery_dates_from_contract_month(days[days["Date"].isin(dates)], "2Y")
    return calc_implied_repo_for_tenor(days, load_bonds_with_yields(folder), "2Y", other_gap)


# --- Yields -------------------------------------------------------------------------------


def test_yield_and_price_value_of_a_basis_point():
    """At a price of 100 on a coupon day, the yield is the coupon. One bp of a 2-year note at
    4% is worth 1.904 cents (sum of the discounted cash flows, times the time to each)."""
    df = pd.DataFrame(
        {"Date": [pd.Timestamp("2023-05-12")], "coupon_rate": 4.0, "maturity": pd.Timestamp("2025-05-15"), "crsp_price": 100.0}
    )
    out = add_yields(df).iloc[0]
    assert out["yield_bps"] == pytest.approx(400, abs=1e-6)
    times = np.arange(1, 5) / 2
    flows = np.array([2, 2, 2, 102]) / 1.02 ** (2 * times)
    assert out["dv01"] == pytest.approx((flows * times).sum() / 1.02 / 10_000, rel=1e-6)


# --- The choice -----------------------------------------------------------------------------


def test_the_low_coupon_note_wins_with_early_delivery(tmp_path):
    """Yields of 4.7% and a futures price below par: carry is negative. For the last day the
    note with the high coupon is better, for the first day the other one. The best is the
    LOW note on the first day; Bloomberg names HIGH, the best one for the last day."""
    out = _choose(tmp_path, _price(HIGH, 470), _price(LOW, 466))
    assert (out["cusip"] == "LOW").all()
    assert (out["optimal_delivery_date"] == "2023-12-01").all()
    assert (out["implied_repo_bps"] > out["implied_repo_of_bloombergs_bond"] + 5).all()
    late = {}
    for cusip, note, bps, months in (("HIGH", HIGH, 470, 22), ("LOW", LOW, 466, 21)):
        frame = pd.DataFrame(
            {
                "Date": DATES, "futures_price": 101.55, "clean_price": _price(note, bps),
                "coupon_rate": note[1], "maturity": pd.Timestamp(note[3]),
                "fut_cnvs_factor": float(conversion_factor(note[1], months, 1)),
                "settlement_date": adjusted._settlement_date(pd.Series(DATES)),
            }
        )  # fmt: skip
        last = pd.Series(pd.Timestamp("2024-01-04"), frame.index)
        late[cusip] = adjusted._irr_at(frame, last)
    assert (late["HIGH"] > late["LOW"]).all()


def test_the_cheaper_bond_wins_and_a_dearer_one_changes_nothing(tmp_path):
    cheap = _choose(tmp_path, _price(HIGH, 470), _price(LOW, 480))
    dear = _choose(tmp_path, _price(HIGH, 470), _price(LOW, 440))
    assert (cheap["cusip"] == "LOW").all() and (dear["cusip"] == "HIGH").all()
    assert np.allclose(dear["implied_repo_bps"], dear["implied_repo_of_bloombergs_bond"])


def test_the_gap_between_the_sources_moves_the_other_bonds_in_yield(tmp_path):
    """Bloomberg quotes HIGH 10 bp higher in yield than CRSP, so LOW goes 10 bp higher too."""
    same = _choose(tmp_path, _price(HIGH, 480), _price(LOW, 490))
    moved = _choose(tmp_path, _price(HIGH, 470), _price(LOW, 480), bloomberg=_price(HIGH, 480))
    assert (moved["cusip"] == "LOW").all()
    assert np.allclose(moved["implied_repo_bps"], same["implied_repo_bps"], atol=0.1)


# --- Wrong CRSP prices ----------------------------------------------------------------------


def _wrong_on_day_6(yields):
    out = np.full(len(DATES), float(yields))
    out[6] += 15
    return out


def test_a_sudden_cheap_price_does_not_win(tmp_path):
    """LOW is 15 bp too cheap in CRSP for one day, worth about 80 bp of implied repo: enough
    to look better than HIGH."""
    good = _choose(tmp_path, _price(HIGH, 470), _price(LOW, 450))
    bad = _choose(tmp_path, _price(HIGH, 470), _price(LOW, _wrong_on_day_6(450)))
    assert (bad["cusip"] == "HIGH").all()
    pd.testing.assert_series_equal(bad["implied_repo_bps"], good["implied_repo_bps"])


def test_a_wrong_crsp_price_of_bloombergs_bond_does_not_make_the_others_cheap(tmp_path):
    """The gap is wrong by 15 bp on that day, so nothing but Bloomberg's own price is left."""
    out = _choose(
        tmp_path, _price(HIGH, 470 - (_wrong_on_day_6(0))), _price(LOW, 450), bloomberg=_price(HIGH, 470)
    )
    assert (out["cusip"] == "HIGH").all()
    assert np.allclose(out["implied_repo_bps"], out["implied_repo_of_bloombergs_bond"])


def test_only_the_doubtful_bond_and_day_go(tmp_path):
    """The bond is back on the next day, and a bond that is always cheap stays."""
    out = _choose(tmp_path, _price(HIGH, 470), _price(LOW, _wrong_on_day_6(470)))
    assert list(out["cusip"]) == ["LOW"] * 6 + ["HIGH"] + ["LOW"] * 3


def test_a_move_that_lasts_is_believed_after_three_days(tmp_path):
    """The comparison is with the median of five days, so a new level counts from the
    fourth day on."""
    yields = np.where(np.arange(len(DATES)) < 5, 450.0, 480.0)
    out = _choose(tmp_path, _price(HIGH, 470), _price(LOW, yields))
    assert list(out["cusip"]) == ["HIGH"] * 8 + ["LOW"] * 2


def test_without_a_crsp_price_of_bloombergs_bond_the_other_contracts_give_the_gap(tmp_path):
    """On the last day CRSP does not have the note that Bloomberg names, at a price 1 point
    too high. The other bond counts, against the bond named before."""
    prices = [(*HIGH, _price(HIGH, 470)), (*LOW, _price(LOW, 476))]
    write_crsp(tmp_path, prices, DATES)
    bonds = load_bonds_with_yields(tmp_path)
    new = bonds[bonds["cusip"] == "HIGH"].assign(cusip="NEW")
    bonds = pd.concat([bonds, new[new["Date"] < DATES[0] + pd.Timedelta(days=1)]])
    days = pd.DataFrame(
        {
            "Date": DATES, "px_last": 101.55, "futures_price": 101.55,
            "fut_ctd_cusip": ["HIGH"] * 9 + ["NEW"],
            "fut_cnvs_factor": float(conversion_factor(4.5, 22, 1)),
            "clean_price": _price(HIGH, 470) + np.array([0.0] * 9 + [1.0]),
            "current_contract_month_yr": "DEC 23",
        }
    )  # fmt: skip
    days = _delivery_dates_from_contract_month(days, "2Y")
    gap = pd.Series(2.0, DATES)
    out = bond_candidates(days, bonds, "2Y", gap)
    last = out[out["Date"] == DATES[-1]].set_index("cusip")
    assert set(last.index) == {"NEW", "HIGH", "LOW"}
    for cusip in ("HIGH", "LOW"):
        bond = bonds[(bonds["cusip"] == cusip) & (bonds["Date"] == DATES[-1])].iloc[0]
        assert last.loc[cusip, "clean_price"] == pytest.approx(bond["crsp_price"] + 2 * bond["dv01"])
    # Without a gap from anywhere, only Bloomberg's own bond is left
    alone = bond_candidates(days, bonds, "2Y")
    assert list(alone.loc[alone["Date"] == DATES[-1], "cusip"]) == ["NEW"]


def test_the_choice_uses_no_later_data(tmp_path):
    noise = np.random.default_rng(1).normal(0, 3, len(DATES))
    args = _price(HIGH, 470), _price(LOW, 460 + noise)
    full = _choose(tmp_path, *args)
    for n in (3, 6, 9):
        part = _choose(tmp_path, *args, dates=DATES[:n])
        pd.testing.assert_frame_equal(part, full.iloc[:n])


# --- The data -------------------------------------------------------------------------------


def test_never_worse_than_bloombergs_bond(choice):
    """The choice includes Bloomberg's bond at Bloomberg's price. The only days without it
    are those of the note that is not in the grade (5Y, first quarter of 2007)."""
    gain = choice["implied_repo_bps"] - choice["implied_repo_of_bloombergs_bond"]
    assert gain.min() >= 0
    same = choice["cusip"] == choice["fut_ctd_cusip"]
    assert (gain[same] == 0).all()
    missing = choice[gain.isna()]
    assert set(missing["fut_ctd_cusip"]) == {"912828FN"} and len(missing) == 56


def test_bloomberg_names_the_best_bond_most_of_the_time(choice):
    """Except for the 2Y since 2023, when early delivery is best."""
    other = choice["cusip"] != choice["fut_ctd_cusip"]
    share = other.groupby("tenor").mean()
    assert (share.drop("2Y") < 0.1).all()
    two_year = other.loc["2Y"]
    assert two_year.loc[:"2021"].mean() < 0.1 and two_year.loc["2023":"2024"].mean() > 0.9


def _in_the_delivery_month(tenor, real_bonds, first, last):
    """Price minus futures price times factor of the front contract, on the first four days
    of its delivery month: the cheapest bond of the basket, and Bloomberg's bond."""
    days = adjusted.load_futures_inputs(tenor, leg=1).drop_duplicates("Date")
    days = days[days["Date"].between(first, last)]
    in_month = days["Date"].dt.to_period("M") == days["fut_dlv_dt_first"].dt.to_period("M")
    days = days[in_month]
    days = days[days.groupby("current_contract_month_yr").cumcount() < 4]
    df = bond_candidates(days, real_bonds, tenor)
    df["over"] = df["clean_price"] - df["futures_price"] * df["factor"]
    contract = df["current_contract_month_yr"]
    cheapest = df.groupby([contract, "Date"])["over"].min().groupby(level=0).mean()
    named = df[df["cusip"] == df["fut_ctd_cusip"]].groupby(contract)["over"].mean()
    return cheapest, named


def test_our_bond_converges_to_the_futures_price_and_bloombergs_does_not(raw, real_bonds):
    """The proof for the 2Y of 2023 to 2025. On the first days of the delivery month, the
    bond that will be delivered costs what the futures contract pays for it. This holds for
    the cheapest bond of our basket in all nine contracts, within 0.04 points. The bond that
    Bloomberg names costs 0.1 to 0.2 points more: nobody would deliver it."""
    cheapest, named = _in_the_delivery_month("2Y", real_bonds, "2023", "2025-03-31")
    assert len(cheapest) == 9
    assert cheapest.abs().max() < 0.04
    assert (named > 0.09).all()


@pytest.mark.parametrize("tenor", ["5Y", "10Y"])
def test_in_the_other_notes_bloombergs_bond_converges_too(raw, real_bonds, tenor):
    cheapest, named = _in_the_delivery_month(tenor, real_bonds, "2023", "2025-03-31")
    assert len(cheapest) == 9 and cheapest.abs().max() < 0.05
    assert (named - cheapest).max() < 0.01


def test_the_2y_is_in_line_with_its_neighbours_since_2023(basis):
    """With Bloomberg's bond its median was 43 and 32 bp below zero in 2023 and 2024, and
    those of the 5Y and 10Y were 9 to 13 bp above."""
    median = basis["adjusted"][["2Y", "5Y", "10Y"]].groupby(lambda day: day.year).median()
    assert median.loc[2023:2025].stack().between(0, 15).all()


@pytest.mark.parametrize(
    "tenor, day",
    [
        # Bloomberg's bond is wrong in CRSP: all others look cheap, by up to 890 bp
        ("30Y", "2022-03-21"),
        ("20Y", "2024-04-22"),
        ("20Y", "2024-04-29"),
        ("10Y", "2009-02-19"),
        # One other bond is wrong: 34 and 42 bp of yield too cheap for one day
        ("10Y", "2020-03-23"),
        ("2Y", "2011-08-02"),
        # Notes that were not issued yet
        ("2Y", "2004-06-24"),
        ("2Y", "2006-03-28"),
    ],
)
def test_known_errors_in_crsp_do_not_win(choice, tenor, day):
    row = choice.loc[(tenor, pd.Timestamp(day))]
    assert row["implied_repo_bps"] - row["implied_repo_of_bloombergs_bond"] < 15


def test_two_days_on_which_bloomberg_named_a_wrong_bond(choice, basis):
    """Both used to be left out. The bond was the CTD for one day only and the bond named
    before and after was better by 380 and 150 bp."""
    for tenor, day in [("5Y", "2008-02-28"), ("30Y", "2019-05-10")]:
        row = choice.loc[(tenor, pd.Timestamp(day))]
        assert row["cusip"] != row["fut_ctd_cusip"]
        assert row["implied_repo_bps"] - row["implied_repo_of_bloombergs_bond"] > 150
        around = basis["adjusted"][tenor].loc[day:].iloc[:4]
        assert abs(around.iloc[0] - around.iloc[1:].median()) < 60


def test_the_checks_of_crsp_leave_most_bonds_in(raw, real_bonds):
    """The limit drops a bond and day, not a tenor. In the 2Y, where the choice matters most,
    less than 2 in 100."""
    days = adjusted.load_futures_inputs("2Y").drop_duplicates("Date")
    days = days[days["Date"] >= "2023"]
    size = bond_candidates(days, real_bonds, "2Y").groupby("Date").size()
    full = (
        adjusted.deliverable_bonds(
            days.assign(
                delivery_month=days["fut_dlv_dt_first"].dt.to_period("M").dt.to_timestamp(),
                settlement_date=adjusted._settlement_date(days["Date"]),
            ).dropna(subset=["fut_dlv_dt_first", "fut_ctd_cusip"]),
            real_bonds,
            "2Y",
        ).groupby("Date").size()
    )
    assert size.sum() > 0.98 * full.sum()
    assert MAX_PRICE_ERROR == 40


def test_price_gap_is_a_few_basis_points(raw, real_bonds):
    """The move of the market between two times of the day. Typically below 1 bp."""
    for tenor in TENORS:
        gap = price_gap(adjusted.load_futures_inputs(tenor).drop_duplicates("Date"), real_bonds)
        assert gap.abs().median() < 1 and gap.abs().quantile(0.99) < 7


# --- The second route, without Bloomberg's bond fields --------------------------------------


@pytest.fixture(scope="module")
def from_crsp(data):
    data("treasury_sf_basis_crsp.parquet")
    return load_basis("treasury_sf_basis_crsp", adjusted.DATA_DIR)


def test_the_series_without_bloombergs_bonds_agrees(basis, from_crsp):
    """Until August 2008 the prices are of the same time of the day and the two are close.
    After it only the level can agree: 0.1 points are 20 to 40 bp of implied repo."""
    gap = from_crsp - basis["adjusted"]
    early, late = gap.loc[: SAME_TIME_START - pd.Timedelta(days=1)], gap.loc[SAME_TIME_START:]
    assert (early.drop(columns="30Y").abs().median() < 4).all()
    limits = pd.Series({"2Y": 5, "5Y": 10, "10Y": 15, "20Y": 25, "30Y": 35})
    assert (late.abs().median() < limits).all()
    assert (late.median().abs() < 8).all()


def test_it_starts_with_the_ois_curve(from_crsp):
    assert from_crsp.index.min() == pd.Timestamp("2001-12-04")
    assert (from_crsp.loc["2002":"2003"].drop(columns="30Y").count() > 150).all()
    assert from_crsp["30Y"].first_valid_index().year == 2010


def test_it_confirms_the_2y_of_2023_and_2024(from_crsp):
    assert from_crsp["2Y"].loc["2023":"2024"].median() > 5
