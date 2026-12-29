"""
Replication tests against the Siriwardane-Sunderam-Wallen reference series
(``treasury_sf_implied_rf.dta``, an output of the authors' public code,
https://github.com/esiriwardane/arbitrage-spreads-public, which has no data).

The file is not part of this repository. Point the environment variable
``TREASURY_SF_REFERENCE`` at a copy, or place one in ``data_manual/``; the
tests skip without it. They compare:
1. the Bloomberg-method basis, day by day (within 1 bp)
2. the Bloomberg-method basis with Table 1 of the paper
3. the delivery-adjusted basis, which must equal the reference when the
   timing option is worthless and stay highly correlated with it from August
   2008 on (before, we use another futures price; see replication_notes.md)
"""

import pandas as pd
import pytest

from calc_basis_delivery_adjusted import SAME_TIME_START
from compare_to_papers import REFERENCE, SAMPLE, TABLE_1, TENORS, load_reference


@pytest.fixture(scope="module")
def reference():
    series = load_reference()
    if series is None:
        pytest.skip(f"Replication reference data not found: {REFERENCE}")
    return series


def _both(ours, reference):
    return pd.concat([ours, reference], axis=1, keys=["ours", "ref"]).dropna()


@pytest.mark.parametrize("tenor", TENORS)
def test_bloomberg_basis_equals_reference(basis, reference, tenor):
    both = _both(basis["bbg"][tenor], reference[tenor])
    assert len(both) > 2_000
    assert (both["ours"] - both["ref"]).abs().max() < 1.0
    # Every reference day is there, but for 4 on which WRDS has no volume: the outlier rule
    # flags no other days
    assert len(both) >= reference[tenor].loc[: basis["bbg"].index.max()].count() - 3


@pytest.mark.parametrize("tenor", TENORS)
def test_bloomberg_basis_matches_table_1(basis, reference, tenor):
    """On the days that both files have."""
    kept = _both(basis["bbg"][tenor], reference[tenor]).loc[SAMPLE, "ours"]
    assert abs(kept.abs().mean() - TABLE_1.loc[tenor, "mean"]) < 1.0
    assert abs(len(kept) - TABLE_1.loc[tenor, "days"]) <= 2


@pytest.mark.parametrize("tenor", TENORS)
def test_delivery_adjusted_basis_vs_reference(basis, reference, tenor):
    both = _both(basis["adjusted"][tenor], reference[tenor])
    # Before, the authors combine prices of two times of the day. In 2022 and 2023 the
    # option moves the 2Y and 5Y by more than the basis itself varies.
    late = both.loc[SAME_TIME_START:"2021"]
    assert late["ours"].corr(late["ref"]) > 0.95
    # 2010-2017: rates near zero, last-day delivery is optimal every day
    quiet = both.loc["2010":"2017"]
    assert (quiet["ours"] - quiet["ref"]).abs().median() < 1.0
