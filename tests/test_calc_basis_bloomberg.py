"""
Unit tests for the Bloomberg-method basis calculation: contract parsing,
OIS interpolation, the authors' outlier rule, the volume filter, and the
maturity of a contract month that is not over in the data.
"""

import numpy as np
import pandas as pd
import pytest

from calc_basis_bloomberg import (
    calc_treasury_bbg,
    interpolate_ois,
    parse_contract_date,
    rolling_outlier_flag,
)
from format_bbg_basis_treas_sf import (
    build_last_day_mapping_from_dates,
    combine_treasury_futures_data,
)


def test_parse_contract_date_quarterly_cycle():
    """'DEC 21' parses to (12, 2021); invalid input returns (None, None) or NaN."""
    assert parse_contract_date("DEC 21") == (12, 2021)
    assert parse_contract_date("MAR 25") == (3, 2025)
    month, year = parse_contract_date("ABC 25")
    assert np.isnan(month)
    assert parse_contract_date(None) == (None, None)


def test_interpolate_ois_at_nodes_and_midpoints():
    """Interpolation matches the curve at nodes and is linear in between."""
    # 1W=1.0, 1M=2.0, 3M=3.0, 6M=4.0, 1Y=5.0
    args = (1.0, 2.0, 3.0, 4.0, 5.0)
    assert np.isclose(interpolate_ois(7, *args), 1.0)
    assert np.isclose(interpolate_ois(30, *args), 2.0)
    assert np.isclose(interpolate_ois(90, *args), 3.0)
    assert np.isclose(interpolate_ois(180, *args), 4.0)
    assert np.isclose(interpolate_ois(360, *args), 5.0)
    # midpoint of 30-90 day segment
    assert np.isclose(interpolate_ois(60, *args), 2.5)


def test_rolling_outlier_flag_flags_isolated_spike():
    """A 100x spike inside a flat window is flagged; flat values are not."""
    dates = pd.bdate_range("2024-01-01", periods=60)
    vals = np.random.RandomState(0).normal(10.0, 0.5, size=60)
    vals[30] = 1000.0  # spike
    df = pd.DataFrame({"Date": dates, "Tenor": 10, "arb": vals})

    out = rolling_outlier_flag(
        df, group_col="Tenor", date_col="Date", value_col="arb",
        window_days=45, threshold=10,
    )
    assert out.loc[out["Date"] == dates[30], "bad_price"].iloc[0]
    assert out["bad_price"].sum() == 1


def _flags_by_definition(dates, values, own_median=True, days=45):
    """The rule written out day by day, with the threshold of 10.

    With ``own_median=False`` a neighbor's distance is measured from the
    median of the day under test, which is not the authors' rule.
    """
    x = pd.Series(values, index=dates).dropna()

    def others(day):
        near = abs(x.index - day) <= pd.Timedelta(days=days)
        return x[near & (x.index != day)]

    median = pd.Series({day: others(day).median() for day in x.index})
    flags = []
    for day in x.index:
        near = others(day)
        center = median[near.index] if own_median else median[day]
        if abs(x[day] - median[day]) >= 10 * (near - center).abs().mean():
            flags.append(day)
    return flags


def test_outlier_rule_measures_each_day_from_its_own_median():
    """A jump of 20 bps on a steady trend: only the authors' rule sees it.

    On a trend the neighbors are far from one common median but close to
    their own ones.
    """
    dates = pd.date_range("2024-01-01", periods=300)
    values = np.arange(300.0)
    values[150] += 20
    values[100] = np.nan
    df = pd.DataFrame({"Date": dates, "Tenor": 10, "arb": values})
    out = rolling_outlier_flag(df, "Tenor", "Date", "arb").set_index("Date")
    flagged = list(out.index[out["bad_price"]])
    assert flagged == [dates[150]]
    assert flagged == _flags_by_definition(dates, values)
    assert _flags_by_definition(dates, values, own_median=False) == []


def test_outlier_rule_equals_its_definition_on_noisy_data():
    """Per tenor, with a window of exactly 45 days on each side."""
    dates = pd.date_range("2024-01-01", periods=250)
    noise = np.random.default_rng(3).standard_t(1.5, (5, 250))
    values = dict(zip([2, 5, 10, 20, 30], noise))
    long = pd.concat(
        [pd.DataFrame({"Date": dates, "Tenor": t, "arb": v}) for t, v in values.items()],
        ignore_index=True,
    )
    out = rolling_outlier_flag(long, "Tenor", "Date", "arb")
    bad = out[out["bad_price"]].groupby("Tenor")["Date"].apply(list).to_dict()

    def by_definition(days):
        flags = {t: _flags_by_definition(dates, v, days=days) for t, v in values.items()}
        return {t: f for t, f in flags.items() if f}

    assert bad == by_definition(45)
    assert bad != by_definition(44) and bad != by_definition(46)


def _bloomberg_inputs(volume, repo=None):
    """Ten days of a flat 5% implied repo on SEP 25, missing on the fifth day."""
    dates = pd.bdate_range("2025-04-01", periods=10)
    if repo is None:
        repo = [5.0] * 4 + [np.nan] + [5.0] * 5
    futures = pd.DataFrame(
        {
            "Date": dates, "Tenor": 10, "Contract_1": "JUN 25", "Contract_2": "SEP 25",
            "Implied_Repo_1": 5.0, "Implied_Repo_2": repo, "Vol_1": 1.0, "Vol_2": volume,
        }
    )
    ois = pd.DataFrame({"Date": dates}).assign(
        OIS_1W=4.0, OIS_1M=4.0, OIS_3M=4.0, OIS_6M=4.0, OIS_1Y=4.0
    )
    last_day = pd.DataFrame({"Mat_Month": [6], "Mat_Year": [2025], "Mat_Day": [30]})
    return futures, ois, last_day


def test_missing_days_stay_missing_and_volume_filter_applies():
    """No forward fill; days without volume in the deferred contract are dropped."""
    volume = [np.nan, 3.0, 0.0] + [5.0] * 7
    out = calc_treasury_bbg(*_bloomberg_inputs(volume))
    kept = out.dropna()["Date"]
    dates = pd.bdate_range("2025-04-01", periods=10)
    assert list(kept) == list(dates[[1, 3, 5, 6, 7, 8, 9]])
    assert np.allclose(out["Treasury_SF_10Y"].dropna(), 100.0)


def test_outliers_are_judged_before_untraded_days_are_dropped():
    """The untraded days still count as neighbors, as in the authors' code."""
    # Traded days: 5.00 or 5.01, and 5.60 on the last. Untraded days: 4 or 6.
    repo = [5.00, 6.0, 5.01, 4.0, 5.00, 6.0, 5.01, 4.0, 5.00, 5.60]
    volume = [1.0, 0.0] * 4 + [1.0, 1.0]
    out = calc_treasury_bbg(*_bloomberg_inputs(volume, repo)).set_index("Date")
    assert np.isclose(out["Treasury_SF_10Y"].iloc[-1], 160.0)
    assert out["Treasury_SF_10Y"].count() == 6

    # Without the untraded days the 5.60 would be an outlier
    futures, ois, last_day = _bloomberg_inputs(1.0, repo)
    traded = futures[np.array(volume) > 0]
    out = calc_treasury_bbg(traded, ois, last_day).set_index("Date")
    assert np.isnan(out["Treasury_SF_10Y"].iloc[-1])


def test_last_day_mapping_leaves_out_the_final_month():
    dates = pd.to_datetime(["2025-01-02", "2025-01-31", "2025-02-14"])
    out = build_last_day_mapping_from_dates(pd.Series(dates))
    assert out[["Mat_Year", "Mat_Month", "Mat_Day"]].values.tolist() == [[2025, 1, 31]]


@pytest.mark.parametrize("cut", ["2018-02-20", "2018-03-14", "2018-06-14"])
def test_values_do_not_change_when_the_contract_month_is_over(cut):
    """Data that stop before or inside the contract month give the final values.

    March 2018 ended on Thursday the 29th, before Good Friday.
    """
    dates = pd.bdate_range("2018-01-02", "2018-07-20").drop("2018-03-30")
    contract = np.select(
        [dates < "2018-03-20", dates < "2018-06-20"], ["MAR 18", "JUN 18"], "SEP 18"
    )
    futures = pd.DataFrame(
        {
            "Date": dates, "Tenor": 10, "Contract_1": contract, "Contract_2": contract,
            "Implied_Repo_1": 5.0, "Implied_Repo_2": 5.0, "Vol_1": 1.0, "Vol_2": 1.0,
        }
    )
    # A steep curve: one day more or less to maturity changes the basis
    ois = pd.DataFrame({"Date": dates}).assign(
        OIS_1W=1.0, OIS_1M=2.0, OIS_3M=3.0, OIS_6M=4.0, OIS_1Y=5.0
    )

    def basis(futures):
        last_day = build_last_day_mapping_from_dates(futures["Date"])
        return calc_treasury_bbg(futures, ois, last_day).set_index("Date")

    full = basis(futures).loc[:cut]
    assert full.notna().all().all()
    pd.testing.assert_frame_equal(basis(futures[futures["Date"] <= cut]), full)


def test_without_volume_data_all_days_are_kept_with_a_warning():
    with pytest.warns(UserWarning, match="NO VOLUME FILTER for 10Y"):
        out = calc_treasury_bbg(*_bloomberg_inputs(np.nan))
    assert out["Treasury_SF_10Y"].count() == 9


@pytest.mark.parametrize("pulled", [True, False])
def test_volume_column_is_the_volume_of_the_contract_itself(tmp_path, pulled):
    """Vol_2 comes from PX_VOLUME, never from the aggregate FUT_AGGTE_VOL."""
    raw = pd.DataFrame(
        {
            "Date": pd.bdate_range("2025-04-01", periods=2),
            "PX_LAST": 110.0,
            "CURRENT_CONTRACT_MONTH_YR": "SEP 25",
            "FUT_IMPLIED_REPO_RT": 4.0,
            "FUT_AGGTE_VOL": 1_000_000.0,
        }
    )
    for leg in (1, 2):
        one = raw.assign(PX_VOLUME=[7.0, np.nan]) if pulled else raw
        one.to_parquet(tmp_path / f"treasury_10y_{leg}.parquet", index=False)
    out = combine_treasury_futures_data(tmp_path)
    assert out["Vol_2"].notna().tolist() == [pulled, False]
