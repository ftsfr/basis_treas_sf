"""
Replication tests against the Siriwardane-Sunderam-Wallen reference series
(``treasury_sf_implied_rf.dta`` in the authors' public release,
https://github.com/esiriwardane/arbitrage-spreads-public).

The file is not part of this repository. Point the environment variable
``TREASURY_SF_REFERENCE`` at a copy, or place one in ``data_manual/``; the
tests skip without it. They compare:
1. the Bloomberg-method basis, day by day (within 1 bp)
2. the Bloomberg-method basis with Table 1 of the paper
3. the delivery-adjusted basis, which must equal the reference when the
   timing option is worthless and stay highly correlated with it otherwise
"""

import os
from pathlib import Path

import pandas as pd
import pytest

from settings import config

DATA_DIR = Path(config("DATA_DIR"))
REFERENCE = Path(
    os.environ.get(
        "TREASURY_SF_REFERENCE",
        Path(config("MANUAL_DATA_DIR")) / "treasury_sf_implied_rf.dta",
    )
)

TENORS = [2, 5, 10, 20, 30]
# Table 1, HBS WP 24-030, p. 61: mean ABSOLUTE spread (bps) and number of
# days, January 2010 - February 2020
TABLE_1 = {2: (13, 2347), 5: (12, 2388), 10: (18, 2477), 20: (17, 2494), 30: (11, 1734)}


@pytest.fixture(scope="module")
def reference():
    if not REFERENCE.exists():
        pytest.skip(f"Replication reference data not found: {REFERENCE}")
    df = pd.read_stata(REFERENCE).set_index("date")
    return pd.DataFrame({n: df[f"tfut_{n}_rf"] - df[f"tfut_ois_{n}"] for n in TENORS})


def _load_basis(name: str) -> pd.DataFrame:
    path = DATA_DIR / name
    if not path.exists():
        pytest.skip(f"Pipeline output not found: {path}. Run the pipeline first.")
    df = pd.read_parquet(path).set_index("Date")
    return df.rename(columns={f"Treasury_SF_{n}Y": n for n in TENORS})


@pytest.mark.parametrize("n", TENORS)
def test_bloomberg_basis_equals_reference(reference, n):
    basis = _load_basis("basis_treas_sf_bbg.parquet")
    both = pd.concat([basis[n], reference[n]], axis=1, keys=["ours", "ref"]).dropna()
    assert len(both) > 2_000
    assert (both["ours"] - both["ref"]).abs().max() < 1.0
    # Every reference day is there: the outlier rule flags no other days
    assert len(both) == reference[n].loc[: basis.index.max()].count()


@pytest.mark.parametrize("n", TENORS)
def test_bloomberg_basis_matches_table_1(reference, n):
    """On the days the authors keep (positive deferred volume)."""
    basis = _load_basis("basis_treas_sf_bbg.parquet")[n].reindex(reference.index)
    kept = basis[reference[n].notna()].loc["2010-01":"2020-02"].dropna()
    mean, days = TABLE_1[n]
    assert abs(kept.abs().mean() - mean) < 1.0
    assert abs(len(kept) - days) <= 2


@pytest.mark.parametrize("n", TENORS)
def test_delivery_adjusted_basis_vs_reference(reference, n):
    basis = _load_basis("basis_treas_sf_adj.parquet")
    both = pd.concat([basis[n], reference[n]], axis=1, keys=["ours", "ref"]).dropna()
    assert both["ours"].corr(both["ref"]) > 0.9
    # 2010-2017: rates near zero, last-day delivery is optimal every day
    quiet = both.loc["2010":"2017"]
    assert (quiet["ours"] - quiet["ref"]).abs().median() < 1.0
