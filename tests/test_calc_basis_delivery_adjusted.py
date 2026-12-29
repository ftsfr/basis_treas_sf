"""
Unit tests for the delivery-adjusted implied repo calculation.

Adapted from the test suite by George Lord and Max Zhalilo
(https://github.com/maxz073/p10_Siriwardane_et_al_2026): contract date
helpers, the IRR formula, and OIS interpolation; plus the bond calendar, the
coupon schedule, the delivery-timing option, and checks that no value depends
on later data. The checks for bad data, the basket of bonds and the choice among them
have their own files: test_bad_data.py, test_deliverable_bonds.py, test_bond_choice.py.
The last tests use the files in _data and skip without them.
"""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from calc_basis_bloomberg import rolling_outlier_flag
from calc_basis_delivery_adjusted import (
    TENOR_YEARS,
    _coupon_date,
    _delivery_dates_from_contract_month,
    _first_delivery_day,
    _irr_series,
    _last_coupon_number,
    _last_delivery_day,
    _parse_contract_month_yr,
    _settlement_date,
    accrued_interest,
    add_yields,
    calc_arbitrage_spread,
    calc_implied_repo_for_tenor,
    calc_irr,
    calc_ois_at_holding_period,
    implied_repo_on_last_delivery_day,
    load_futures_inputs,
)
from format_bbg_basis_treas_sf import deferred_contract_traded
from made_up import write_crsp
from settings import config

DATA_DIR = Path(config("DATA_DIR"))


def test_parse_contract_month_yr_valid_and_invalid_inputs():
    """Parse 'MAR 25' / 'JUN 2030' to (year, month); None for bad or missing input."""
    assert _parse_contract_month_yr("MAR 25") == (2025, 3)
    assert _parse_contract_month_yr('"jun 2030"') == (2030, 6)
    assert _parse_contract_month_yr("BAD 25") is None
    assert _parse_contract_month_yr(None) is None


def test_first_and_last_delivery_day():
    """Business days of the contract month; TU and FV run into the next month."""
    # Labor Day is no delivery day
    assert _first_delivery_day(2025, 9) == pd.Timestamp("2025-09-02")
    assert _last_delivery_day(2025, 9, "10Y") == pd.Timestamp("2025-09-30")
    # March 29, 2024 was Good Friday
    assert _last_delivery_day(2024, 3, "20Y") == pd.Timestamp("2024-03-28")
    # December 31, 2010 was a business day (New Year's Day fell on a Saturday)
    assert _last_delivery_day(2010, 12, "30Y") == pd.Timestamp("2010-12-31")
    # Third business day of the next month
    assert _last_delivery_day(2025, 9, "2Y") == pd.Timestamp("2025-10-03")
    assert _last_delivery_day(2006, 6, "5Y") == pd.Timestamp("2006-07-06")
    assert _last_delivery_day(2006, 3, "5Y") == pd.Timestamp("2006-03-31")
    # Good Friday, April 2, 2010 counts as a delivery day (employment report)
    assert _last_delivery_day(2010, 3, "2Y") == pd.Timestamp("2010-04-05")


def test_settlement_skips_weekends_and_bond_holidays():
    trade = pd.Series(pd.to_datetime(["2024-08-30", "2024-03-28", "2017-11-09"]))
    expected = pd.to_datetime(["2024-09-03", "2024-04-01", "2017-11-10"])
    assert list(_settlement_date(trade)) == list(expected)


def test_delivery_dates_from_contract_month_maps_to_expected_columns():
    """current_contract_month_yr maps to fut_dlv_dt_first/last; invalid rows get NaT."""
    raw = pd.DataFrame({"current_contract_month_yr": ["MAR 25", "SEP 25", "BAD 25"]})
    out = _delivery_dates_from_contract_month(raw, "10Y")

    assert out.loc[0, "fut_dlv_dt_first"] == pd.Timestamp("2025-03-03")
    assert out.loc[0, "fut_dlv_dt_last"] == pd.Timestamp("2025-03-31")
    assert out.loc[1, "fut_dlv_dt_first"] == pd.Timestamp("2025-09-02")
    assert out.loc[1, "fut_dlv_dt_last"] == pd.Timestamp("2025-09-30")
    assert pd.isna(out.loc[2, "fut_dlv_dt_first"])
    assert pd.isna(out.loc[2, "fut_dlv_dt_last"])


def test_coupon_dates_keep_the_month_end():
    """Month-end maturities pay on month-ends; others keep the day of the month."""
    maturity = pd.Series(pd.to_datetime(["2026-05-31", "2025-08-31", "2030-05-15"]))
    one = _coupon_date(maturity, pd.Series([1, 1, 1]))
    assert list(one) == list(pd.to_datetime(["2025-11-30", "2025-02-28", "2029-11-15"]))
    # June 30 is a month-end, so the coupon before it is on December 31
    june = pd.Series(pd.to_datetime(["2026-06-30"]))
    assert _coupon_date(june, pd.Series([1])).iloc[0] == pd.Timestamp("2025-12-31")
    three = _coupon_date(maturity, pd.Series([2, 3, 2]))
    assert list(three) == list(
        pd.to_datetime(["2025-05-31", "2024-02-29", "2029-05-15"])
    )


def test_last_coupon_number_on_and_around_a_coupon_date():
    maturity = pd.Series(pd.to_datetime(["2026-05-31"] * 3))
    on = pd.Series(pd.to_datetime(["2025-05-30", "2025-05-31", "2025-06-01"]))
    assert list(_last_coupon_number(maturity, on)) == [3, 2, 2]


def test_accrued_interest_by_hand():
    """31 days into a 183-day period, on a 4% note maturing May 31."""
    out = accrued_interest(
        pd.Series([4.0]),
        pd.Series(pd.to_datetime(["2027-05-31"])),
        pd.Series(pd.to_datetime(["2025-07-01"])),
    )
    # The coupon period runs from May 31 to November 30, 2025
    assert np.isclose(out.iloc[0], 2.0 * 31 / 183)


def test_irr_series_applies_formula_and_masks_invalid_rows():
    """_irr_series returns bps where denom > 0 and d1 > 0; NaN otherwise."""
    idx = pd.to_datetime(["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"])
    merged = pd.DataFrame(index=idx)

    m = pd.DataFrame(
        {
            "Ae": [1.0, 1.0, 1.0, 1.0],
            "Ic": [0.0, 0.0, 0.0, 10.0],
            "d1": [0.5, 0.0, 0.5, 0.5],  # row 2 invalid: d1 <= 0
            "d2": [0.0, 0.0, 0.0, 6.0],  # row 4 invalid: denominator <= 0
        },
        index=idx,
    )
    P = pd.Series([100.0, 100.0, 100.0, 100.0], index=idx)
    Ab = pd.Series([1.0, 1.0, 1.0, 1.0], index=idx)
    F = pd.Series([102.0, 102.0, 98.0, 102.0], index=idx)
    CF = pd.Series([1.0, 1.0, 1.0, 1.0], index=idx)

    out = _irr_series(merged=merged, m=m, P=P, Ab=Ab, F=F, CF=CF)

    expected_row_1 = ((102.0 + 1.0 - 101.0) * 10_000) / (0.5 * 101.0)
    expected_row_3 = ((98.0 + 1.0 - 101.0) * 10_000) / (0.5 * 101.0)

    assert np.isclose(out.loc[idx[0]], expected_row_1)
    assert np.isclose(out.loc[idx[2]], expected_row_3)
    assert np.isnan(out.loc[idx[1]])
    assert np.isnan(out.loc[idx[3]])


def _inputs(coupon_rate, futures_price, clean_price=100.0, maturity="2045-11-15", tenor="20Y"):
    """Synthetic single-date futures and bond inputs, with one bond in the basket.

    The contract month is March 2025 (delivery window Mar 3 - Mar 31).
    """
    futures = pd.DataFrame(
        {
            "Date": [pd.Timestamp("2025-02-03")],
            "px_last": [futures_price],
            "futures_price": [futures_price],
            "fut_ctd_cusip": ["912810AA"],
            "fut_cnvs_factor": [0.9],
            "clean_price": [clean_price],
            "current_contract_month_yr": ["MAR 25"],
        }
    )
    futures = _delivery_dates_from_contract_month(futures, tenor)
    bonds = pd.DataFrame(
        {
            "Date": futures["Date"],
            "cusip": "912810AA",
            "crsp_price": clean_price,
            "coupon_rate": coupon_rate,
            "maturity": pd.Timestamp(maturity),
            "issued": pd.Timestamp("2025-01-15"),
            "term_at_issue": 60,
            "reopened": pd.NaT,
        }
    )
    return futures, add_yields(bonds)


def test_futures_price_is_the_one_at_the_time_of_the_bond_price(tmp_path):
    """FUT_PX before August 25, 2008, PX_LAST from then on. The bond price always comes
    from PX_LAST, as in Bloomberg's gross basis."""
    pd.DataFrame(
        {
            "Date": pd.to_datetime(["2008-08-21", "2008-08-22", "2008-08-25"]),
            "PX_LAST": 110.0,
            "FUT_PX": [111.0, np.nan, 111.0],
            "CURRENT_CONTRACT_MONTH_YR": "DEC 08",
            "FUT_CNVS_FACTOR": 0.9,
            "FUT_CTD_CUSIP": "912810AA",
            "FUT_CTD_GROSS_BASIS": 32.0,
        }
    ).to_parquet(tmp_path / "treasury_10y_2.parquet", index=False)
    out = load_futures_inputs("10Y", tmp_path)
    assert np.allclose(out["futures_price"], [111, np.nan, 110], equal_nan=True)
    assert np.allclose(out["clean_price"], 100.0)


def test_optimal_delivery_is_late_when_carry_is_positive():
    """High coupon accrual with futures near fair value -> deliver late."""
    # When the invoice price roughly matches the dirty purchase price, the
    # gain comes from coupon accrual, which grows with the holding period:
    # the optimal delivery date is the LAST delivery day.
    futures, bonds = _inputs(coupon_rate=12.0, futures_price=110.0)
    out = calc_implied_repo_for_tenor(futures, bonds, "20Y")
    assert out["optimal_delivery_date"].iloc[0] == pd.Timestamp("2025-03-31")


def test_optimal_delivery_is_early_when_carry_is_negative():
    """Zero coupon (no accrual income) -> deliver early to stop financing."""
    # With no coupon accrual, the invoice proceeds are fixed while the
    # financing clock keeps running: the per-day return is maximized by
    # delivering on the FIRST delivery day.
    futures, bonds = _inputs(coupon_rate=0.0, futures_price=112.0)
    out = calc_implied_repo_for_tenor(futures, bonds, "20Y")
    assert out["optimal_delivery_date"].iloc[0] == pd.Timestamp("2025-03-03")


def test_intervening_coupon_enters_the_implied_repo():
    """A coupon on Feb 15 is received and reinvested until delivery."""
    futures, bonds = _inputs(6.0, 111.0, maturity="2045-02-15")
    out = implied_repo_on_last_delivery_day(futures, bonds).iloc[0]
    # Settle Feb 4 (173 of 184 days accrued), coupon Feb 15, deliver Mar 31
    # (44 of 181 days accrued, 44 days of reinvestment, 55 days held)
    dirty = 100 + 3 * 173 / 184
    gain = 111 * 0.9 + 3 * 44 / 181 + 3 - dirty
    expected = 10_000 * gain / (dirty * 55 / 360 - 3 * 44 / 360)
    assert np.isclose(out, expected)


def test_implied_repo_is_never_below_the_last_delivery_day_value():
    for coupon in [0.0, 2.0, 5.0, 9.0]:
        for price in [108.0, 110.0, 111.0, 113.0]:
            for maturity, tenor in [("2045-11-15", "20Y"), ("2045-02-15", "20Y"), ("2030-03-31", "5Y")]:
                futures, bonds = _inputs(coupon, price, maturity=maturity, tenor=tenor)
                best = calc_implied_repo_for_tenor(futures, bonds, tenor)
                last = implied_repo_on_last_delivery_day(futures, bonds)
                assert best["implied_repo_bps"].iloc[0] >= last.iloc[0] - 1e-9


# Maturity of a bond in the basket of each September 2025 contract
IN_THE_BASKET = {
    2: "2027-07-31", 5: "2029-12-31", 10: "2032-05-31", 20: "2044-05-15", 30: "2054-05-15",
}  # fmt: skip


def _write_raw_files(folder: Path, dates, volume=None):
    """Raw files as the two pulls save them, with random synthetic prices.

    The front contract moves with the deferred one, at a slightly different distance
    every day, so that no price is a placeholder. Each contract has its own bond.
    """
    n = len(dates)
    rng = np.random.default_rng(0)
    futures = pd.DataFrame(
        {
            "Date": dates,
            "PX_LAST": 110 + rng.normal(0, 1, n).cumsum(),
            "CURRENT_CONTRACT_MONTH_YR": "SEP 25",
            "FUT_AGGTE_VOL": 1_000_000.0,
            "FUT_CNVS_FACTOR": 0.9,
            "FUT_CTD_GROSS_BASIS": rng.normal(10, 3, n),
        }
    )
    if volume is not None:
        futures["PX_VOLUME"] = volume
    futures["FUT_PX"] = futures["PX_LAST"]
    front = futures[["Date", "PX_LAST", "FUT_PX"]].copy()
    front["CURRENT_CONTRACT_MONTH_YR"] = "JUN 25"
    front["PX_LAST"] += 0.5 + 0.01 * (np.arange(n) % 3)
    for years in TENOR_YEARS.values():
        second = futures.assign(FUT_CTD_CUSIP=f"BOND{years}")
        second.to_parquet(folder / f"treasury_{years}y_2.parquet", index=False)
        front.to_parquet(folder / f"treasury_{years}y_1.parquet", index=False)
    bonds = [
        (f"BOND{years}", 4.0, "2025-01-15", maturity, 99.0)
        for years, maturity in IN_THE_BASKET.items()
    ]
    write_crsp(folder, bonds, dates)
    pd.DataFrame(
        {
            "Date": dates,
            "USSOB CMPN Curncy": 4.3 + rng.normal(0, 0.02, n),
            "USSOF CMPN Curncy": 4.1 + rng.normal(0, 0.02, n),
        }
    ).to_parquet(folder / "ois.parquet", index=False)


def _spread(folder: Path) -> pd.DataFrame:
    return calc_arbitrage_spread(*calc_irr(folder), data_dir=folder)


@pytest.mark.filterwarnings("ignore:NO VOLUME FILTER")
def test_no_value_depends_on_later_data(tmp_path):
    """Cutting the input after day t leaves every value up to t unchanged."""

    def before_cleaning():
        implied_repo, holding = calc_irr(tmp_path)
        return implied_repo - calc_ois_at_holding_period(holding, tmp_path)

    dates = pd.bdate_range("2025-03-24", periods=30)
    _write_raw_files(tmp_path, dates)
    full = before_cleaning()
    assert full.notna().all().all() and len(full) == 30
    kept = _spread(tmp_path)
    assert (kept - full).abs().max().max() == 0

    for name in [f"treasury_{y}y_2.parquet" for y in TENOR_YEARS.values()] + [
        "ois.parquet"
    ]:
        df = pd.read_parquet(tmp_path / name)
        df[df["Date"] <= dates[11]].to_parquet(tmp_path / name, index=False)
    pd.testing.assert_frame_equal(before_cleaning(), full.iloc[:12])


def test_days_without_deferred_volume_are_dropped(tmp_path):
    """The contract's own volume decides, not the aggregate volume."""
    dates = pd.bdate_range("2025-03-24", periods=6)
    _write_raw_files(tmp_path, dates, volume=[5.0, np.nan, 7.0, 0.0, 1.0, 2.0])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = _spread(tmp_path)
    assert list(out.dropna().index) == list(dates[[0, 2, 4, 5]])


@pytest.mark.filterwarnings("ignore:NO VOLUME FILTER")
def test_a_large_value_with_good_inputs_stays(tmp_path):
    """The size of the basis is no reason to drop a day; the authors' rule would."""
    dates = pd.bdate_range("2025-03-24", periods=30)
    _write_raw_files(tmp_path, dates)
    for years in TENOR_YEARS.values():
        path = tmp_path / f"treasury_{years}y_2.parquet"
        df = pd.read_parquet(path)
        df["FUT_CTD_GROSS_BASIS"] = 10.0 + 0.1 * (np.arange(30) % 2)
        df.loc[15, "FUT_CTD_GROSS_BASIS"] = 90.0
        df.to_parquet(path, index=False)
    out = _spread(tmp_path)
    assert out.notna().all().all()
    one = pd.DataFrame({"Date": dates, "Tenor": 1, "arb": out["10Y"].to_numpy()})
    flagged = rolling_outlier_flag(one, "Tenor", "Date", "arb")["bad_price"]
    assert list(dates[flagged]) == [dates[15]]


def test_missing_volume_field_keeps_all_days_and_warns():
    df = pd.DataFrame({"FUT_AGGTE_VOL": [1.0, 2.0], "empty": [None, None]})
    for column in ["PX_VOLUME", "empty"]:
        with pytest.warns(UserWarning, match="NO VOLUME FILTER for 30Y"):
            assert deferred_contract_traded(df, column, "30Y").all()


def test_ois_interpolation_at_holding_period(tmp_path):
    """OIS is linearly interpolated at the holding period and reported in bps."""
    dates = pd.to_datetime(["2025-01-02", "2025-01-03"])
    ois = pd.DataFrame(
        {
            "Date": dates,
            "USSOB CMPN Curncy": [2.0, 2.0],  # 2M = 61d
            "USSOC CMPN Curncy": [3.0, 3.0],  # 3M = 91d
            "USSOF CMPN Curncy": [4.0, 4.0],  # 6M = 182d
        }
    )
    ois.to_parquet(tmp_path / "ois.parquet", index=False)

    holding = pd.DataFrame({"10Y": [76.0, 1000.0]}, index=dates)
    out = calc_ois_at_holding_period(holding, data_dir=tmp_path)

    # 76d is midway between 61d and 91d -> 2.5% -> 250 bps
    assert np.isclose(out.loc[dates[0], "10Y"], 250.0)
    # 1000d clips to the longest available node (182d) -> 4% -> 400 bps
    assert np.isclose(out.loc[dates[1], "10Y"], 400.0)


def _need(*names):
    for name in names:
        if not (DATA_DIR / name).exists():
            pytest.skip(f"Not in _data: {name}")


@pytest.mark.filterwarnings("ignore:NO VOLUME FILTER")
@pytest.mark.parametrize("tenor", list(TENOR_YEARS))
def test_reproduces_bloomberg_implied_repo_on_last_delivery_day(real_bonds, tenor):
    """Without the timing option, our IRR is Bloomberg's FUT_IMPLIED_REPO_RT."""
    name = f"treasury_{TENOR_YEARS[tenor]}y_2.parquet"
    _need(name)
    futures, bonds = load_futures_inputs(tenor), real_bonds
    ours = implied_repo_on_last_delivery_day(futures, bonds)
    raw = pd.read_parquet(DATA_DIR / name).set_index("Date")
    bloomberg = raw["FUT_IMPLIED_REPO_RT"].astype(float) * 100
    error = (ours - bloomberg.reindex(ours.index)).abs().dropna()
    assert len(error) > 2_000
    assert error.median() < 0.01
    assert (error > 0.5).mean() < 0.02

    best = calc_implied_repo_for_tenor(futures, bonds, tenor)["implied_repo_of_bloombergs_bond"]
    fixed = implied_repo_on_last_delivery_day(futures, bonds, "futures_price")
    assert (best - fixed).min() > -1e-6


def test_accrued_interest_matches_crsp():
    _need("crsp_treasury_notes_bonds.parquet")
    df = pd.read_parquet(
        DATA_DIR / "crsp_treasury_notes_bonds.parquet",
        columns=["caldt", "tmatdt", "coupon_rate", "accrued_interest_begin"],
    ).astype({"coupon_rate": float, "accrued_interest_begin": float})
    ours = accrued_interest(df["coupon_rate"], df["tmatdt"], df["caldt"])
    wrong = (ours - df["accrued_interest_begin"]).abs() > 1e-4
    assert wrong.mean() < 0.005
