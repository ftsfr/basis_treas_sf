"""
The whole calculation on synthetic Bloomberg and CRSP files, from the raw files
to the two published datasets.

Every tenor has its own prices, so that a swapped contract, a wrong sign, a
wrong unit, or a mix-up of the two methods gives a wrong number.
"""

import numpy as np
import pandas as pd
import pytest

import calc_basis_bloomberg
import calc_basis_delivery_adjusted
import create_ftsfr_datasets
import format_bbg_basis_treas_sf

DATES = pd.bdate_range("2025-04-07", periods=10)
# Tenor: (futures price, gross basis in 32nds, Bloomberg implied repo in %)
MARKET = {
    2: (103.0, -20.0, 4.5),
    5: (108.0, 10.0, 5.0),
    10: (111.0, -40.0, 5.5),
    20: (117.0, 30.0, 6.0),
    30: (121.0, -60.0, 6.5),
}
OIS_DAYS = {
    "USSO1Z CMPN Curncy": 7,
    "USSOA CMPN Curncy": 30,
    "USSOC CMPN Curncy": 91,
    "USSOF CMPN Curncy": 182,
    "USSO1 CMPN Curncy": 365,
}


@pytest.fixture(scope="module")
def datasets(tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    for tenor, (price, gross_basis, repo) in MARKET.items():
        second = pd.DataFrame(
            {
                "Date": DATES,
                "PX_LAST": price,
                "PX_VOLUME": 1.0,
                "CURRENT_CONTRACT_MONTH_YR": "SEP 25",
                "FUT_IMPLIED_REPO_RT": repo,
                "FUT_CNVS_FACTOR": 0.9,
                "FUT_CTD_CUSIP": "912810AA",
                "FUT_CTD_GROSS_BASIS": gross_basis,
            }
        )
        second.to_parquet(folder / f"treasury_{tenor}y_2.parquet", index=False)
        first = second.assign(
            CURRENT_CONTRACT_MONTH_YR="JUN 25", FUT_IMPLIED_REPO_RT=1.0, PX_LAST=price + 0.5
        )
        first.to_parquet(folder / f"treasury_{tenor}y_1.parquet", index=False)
    # OIS in percent: 3 + days / 365, and 0.01 more on each later day
    ois = {c: 3 + d / 365 + 0.01 * np.arange(10) for c, d in OIS_DAYS.items()}
    pd.DataFrame({"Date": DATES, **ois}).to_parquet(folder / "ois.parquet", index=False)
    pd.DataFrame(
        {
            "tcusip": ["912810AA"], "caldt": [DATES[0]], "coupon_rate": [0.0],
            "clean_price": [90.0],
            "tmatdt": [pd.Timestamp("2050-05-15")],
        }
    ).to_parquet(folder / "crsp_treasury_ctd.parquet", index=False)

    with pytest.MonkeyPatch.context() as patch:
        for module in [
            format_bbg_basis_treas_sf,
            calc_basis_bloomberg,
            calc_basis_delivery_adjusted,
            create_ftsfr_datasets,
        ]:
            patch.setattr(module, "DATA_DIR", folder)
            module.main()

    def load(name):
        df = pd.read_parquet(folder / name)
        assert list(df.columns) == ["unique_id", "ds", "y"]
        return df.pivot(index="ds", columns="unique_id", values="y")

    return load("ftsfr_treasury_sf_basis.parquet"), load(
        "ftsfr_treasury_sf_basis_bbg.parquet"
    )


@pytest.mark.parametrize("tenor", list(MARKET))
def test_delivery_adjusted_basis_in_bps(datasets, tenor):
    """Implied repo of a zero-coupon CTD minus OIS at the holding period."""
    price, gross_basis, _ = MARKET[tenor]
    # A gain is earned fastest with first-day delivery; a loss is spread over
    # the longest period with last-day delivery (for FV, October 3)
    last = {5: "2025-10-03", 20: "2025-09-30"}
    delivery = pd.Timestamp(last.get(tenor, "2025-09-02"))
    # Trades settle on the next business day; April 18, 2025 was Good Friday
    settlement = DATES + pd.offsets.BDay(1)
    settlement = settlement.where(settlement != "2025-04-18", pd.Timestamp("2025-04-21"))
    days = (delivery - settlement).days.to_numpy()
    bond = price * 0.9 + gross_basis / 32
    implied_repo = 10_000 * (price * 0.9 - bond) / bond * 360 / days
    ois = 100 * (3 + days / 365 + 0.01 * np.arange(10))
    basis = datasets[0][f"Treasury_SF_{tenor}Y"]
    assert np.allclose(basis, implied_repo - ois)


@pytest.mark.parametrize("tenor", list(MARKET))
def test_bloomberg_basis_in_bps(datasets, tenor):
    """Bloomberg's implied repo minus OIS at the end of the contract month."""
    days = (pd.Timestamp("2025-09-30") - DATES).days.to_numpy()
    # The curve points are placed at 90 and 180 days in this method
    ois_3m, ois_6m = 3 + 91 / 365, 3 + 182 / 365
    ois = ois_3m + (ois_6m - ois_3m) * (days - 90) / 90 + 0.01 * np.arange(10)
    basis = datasets[1][f"Treasury_SF_{tenor}Y"]
    assert np.allclose(basis, 100 * (MARKET[tenor][2] - ois))
