"""
Checks of the two published files against the paper, market history and each other.
"""

import numpy as np
import pandas as pd
import pytest

from calc_basis_delivery_adjusted import SAME_TIME_START
from compare_to_papers import SAMPLE, TABLE_1, TENORS, table_1

FILES = ["ftsfr_treasury_sf_basis", "ftsfr_treasury_sf_basis_bbg"]


@pytest.fixture(scope="module")
def parts(data):
    """Implied repo, OIS and holding period of the delivery-adjusted series."""
    names = {
        "repo": "implied_repo_delivery_adjusted",
        "ois": "ois_at_holding_period",
        "days": "holding_period_days",
    }
    return {
        key: pd.read_parquet(data(f"{name}.parquet")).set_index("Date")[TENORS]
        for key, name in names.items()
    }


@pytest.mark.parametrize("name", FILES)
def test_file_format(data, name):
    df = pd.read_parquet(data(f"{name}.parquet"))
    assert list(df.columns) == ["unique_id", "ds", "y"]
    assert set(df["unique_id"]) == {f"Treasury_SF_{t}" for t in TENORS}
    assert df["ds"].dtype.kind == "M" and df["y"].dtype == "float64"
    assert np.isfinite(df["y"]).all()
    assert not df.duplicated(["unique_id", "ds"]).any()
    assert df["ds"].dt.dayofweek.max() <= 4


@pytest.mark.parametrize("name", ["adjusted", "bbg"])
def test_no_year_loses_its_days(basis, name):
    """The cleaning removes a few days, not a period. A year has about 250.

    Placeholder prices are most common in the 30Y and the 2Y: up to 60 and 35 days a year.
    """
    count = basis[name].loc["2009":"2024"].groupby(lambda day: day.year).count()
    enough = {"bbg": (238, 242), "adjusted": (215, 190)}[name]
    assert (count.drop(columns="30Y") >= enough[0]).all().all()
    assert (count.loc[2011:, "30Y"] >= enough[1]).all()
    assert basis[name]["30Y"].first_valid_index() < pd.Timestamp("2010-02-01")


# --- Table 1 of Siriwardane, Sunderam, and Wallen ----------------------------------------


@pytest.mark.parametrize("name", ["adjusted", "bbg"])
@pytest.mark.parametrize("tenor", ["2Y", "5Y", "10Y", "20Y"])
def test_table_1(basis, name, tenor):
    """Mean, median and standard deviation of the absolute basis, 2010 to February 2020.

    We keep the days without volume, so the limit is one standard error of the paper's
    mean, with their autocorrelation: 1.0 to 1.6 bp.
    """
    ours, paper = table_1(basis[name]).loc[tenor], TABLE_1.loc[tenor]
    independent_days = paper["days"] * (1 - paper["ar1"]) / (1 + paper["ar1"])
    error = paper["std"] / np.sqrt(independent_days)
    # 0.5: the paper prints whole basis points
    for column in ["mean", "median", "std"]:
        assert abs(ours[column] - paper[column]) < error + 0.5, column
    assert abs(ours["ar1"] - paper["ar1"]) < 0.05


def test_table_1_ultra_bond(basis):
    """A third of its days have no trade; the paper drops them and we cannot yet.

    They have stale prices, so our mean is too high in the Bloomberg series, which keeps
    them all. Without the placeholder prices it is within the paper's rounding and error.
    """
    bbg, adjusted = (table_1(basis[name]).loc["30Y"] for name in ("bbg", "adjusted"))
    assert 13 < bbg["mean"] < 15 and bbg["days"] > 2_500
    assert abs(adjusted["mean"] - 11) < 1.5
    assert 2_200 < adjusted["days"] < 2_400
    for ours in (bbg, adjusted):
        assert abs(ours["median"] - 9) < 1.5


@pytest.mark.parametrize("name", ["adjusted", "bbg"])
def test_basis_is_near_zero_in_normal_times(basis, name):
    """An arbitrage spread: small against the rate itself, with either sign."""
    assert (basis[name].loc[SAMPLE].mean().abs() < 15).all()
    assert (basis[name].loc[SAMPLE].quantile(0.25) < 0).all()
    assert (basis[name].loc[SAMPLE].quantile(0.75) > 0).all()


# --- Known events -----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["adjusted", "bbg"])
def test_march_2020(basis, name):
    """The dash for cash, March 9 to 20.

    Funds that were long notes and short futures had to sell the notes, so notes became
    cheap to futures: the basis of the 2Y, 5Y and 10Y peaks. The bond contracts have their
    lowest values, as in the authors' series.
    """
    spring = basis[name].loc["2020-02":"2020-04"]
    crisis = spring.loc["2020-03-09":"2020-03-20"]
    for tenor in ["2Y", "5Y", "10Y"]:
        assert crisis[tenor].max() > 50 and crisis[tenor].max() == spring[tenor].max()
    for tenor in ["20Y", "30Y"]:
        assert crisis[tenor].min() < -100 and crisis[tenor].min() == spring[tenor].min()


@pytest.mark.parametrize("name", ["adjusted", "bbg"])
def test_stress_is_larger_than_calm(basis, name):
    """The crisis of 2008 against the quiet year 2014. The Ultra Bond did not exist yet."""
    size = basis[name].drop(columns="30Y").abs()
    assert (size.loc["2008-09":"2009-01"].mean() > 2 * size.loc["2014"].mean()).all()


# --- The timing option ------------------------------------------------------------------


def test_the_two_methods_agree_when_the_short_delivers_late(basis, choice):
    """2010 to 2017: short rates near zero, so waiting is best and the option is worth
    nothing. The methods share only the OIS file and Bloomberg's prices. On 2 to 13% of the
    days (by tenor) another bond is better than Bloomberg's, by 1 to 4 bp in the median."""
    gap = (basis["adjusted"] - basis["bbg"]).loc["2010":"2017"]
    same = (choice["cusip"] == choice["fut_ctd_cusip"]).unstack("tenor").reindex(gap.index)
    same = same[gap.columns].eq(True)
    assert (gap.abs().median() < 0.1).all()
    assert (gap[same].abs().max() < 2).all()
    others = gap[~same].stack()
    assert others.min() > -2 and others.groupby(level=1).median().max() < 5


def test_the_option_pays_when_short_rates_are_above_bond_yields(basis):
    """2023: the 2Y carry was negative all year. Early delivery is better for the short."""
    gain = (basis["adjusted"] - basis["bbg"]).loc["2023"].median()
    assert (gain[["2Y", "5Y", "10Y"]] > 5).all()
    assert gain["2Y"] > gain["20Y"]


def test_a_free_choice_is_never_worse(data, parts):
    """The implied repo is at least Bloomberg's, which fixes the last delivery day.

    One contract (2Y, March 2021) is 1 bp lower: its last delivery day is after Good Friday
    and Bloomberg seems to count one day less.
    """
    df = pd.read_parquet(data("treasury_df.parquet")).dropna(subset=["Implied_Repo_2"])
    df = df[df["Date"] >= SAME_TIME_START]
    bloomberg = df.pivot(index="Date", columns="Tenor", values="Implied_Repo_2") * 100
    gain = parts["repo"] - bloomberg.rename(columns=lambda n: f"{n}Y")[TENORS]
    assert (gain.quantile(0.005) > -1.1).all()
    assert ((gain < -0.5).mean() < 0.01).all()


def test_holding_period_covers_one_quarter_to_two(parts):
    """The deferred contract delivers two to six and a half months ahead."""
    assert parts["days"].min().min() >= 55 and parts["days"].max().max() <= 200


def test_published_basis_is_implied_repo_minus_ois(basis, parts):
    """In basis points, on the same day."""
    built = parts["repo"] - parts["ois"]
    gap = (basis["adjusted"] - built).abs()
    assert gap.count().sum() == basis["adjusted"].count().sum()
    assert gap.max().max() < 1e-9


# --- Prices at the same time --------------------------------------------------------------


@pytest.mark.parametrize("tenor", ["10Y", "20Y"])
def test_early_years_are_not_noisier_than_the_prices_allow(basis, tenor):
    """Before August 2008, PX_LAST with a bond price of another time of the day doubles the
    daily changes. An arbitrage spread should move slowly."""
    early = {
        name: basis[name][tenor].loc["2004-07":"2008-08-22"].dropna()
        for name in ["adjusted", "bbg"]
    }
    change = {name: s.diff().abs().median() for name, s in early.items()}
    assert change["adjusted"] < 0.7 * change["bbg"]
    assert early["adjusted"].autocorr(1) > 0.75
    # The level hardly differs (FUT_PX is 0.01 points higher, worth 3 bp). To 2005, because
    # the timing option is worth nothing until then
    level = {name: s.loc[:"2005"].mean() for name, s in early.items()}
    assert abs(level["adjusted"] - level["bbg"]) < 5
