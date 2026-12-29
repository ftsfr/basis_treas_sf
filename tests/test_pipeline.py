"""
The whole calculation on synthetic Bloomberg and WRDS files, from the raw files
to the published datasets.

Every tenor has its own prices, so that a swapped contract, a wrong sign, a
wrong unit, or a mix-up of the two methods gives a wrong number.
"""

import numpy as np
import pandas as pd
import pytest

import calc_basis_bloomberg
import calc_basis_crsp_prices
import calc_basis_delivery_adjusted
import calc_basis_versions
import create_ftsfr_datasets
import format_bbg_basis_treas_sf
from deliverable_bonds import GRADE, conversion_factor
from made_up import write_crsp, write_wrds_futures
from pull_wrds_treasury_futures import CONTRACT_CODES

DATES = pd.bdate_range("2025-04-07", periods=10)
# On the fourth day only the front contract trades
TRADED = np.arange(10) != 3
# Tenor: (futures price, gross basis in 32nds, Bloomberg implied repo in %)
MARKET = {
    2: (103.0, -20.0, 4.5),
    5: (108.0, 10.0, 5.0),
    10: (111.0, -40.0, 5.5),
    20: (117.0, 30.0, 6.0),
    30: (121.0, -60.0, 6.5),
}
# Tenor: maturity of the one zero-coupon bond in the basket of the September 2025 contract
MATURITY = {
    2: "2027-07-31", 5: "2029-12-31", 10: "2032-05-31", 20: "2044-05-15", 30: "2054-05-15",
}  # fmt: skip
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
                "CURRENT_CONTRACT_MONTH_YR": "SEP 25",
                "FUT_IMPLIED_REPO_RT": repo,
                "FUT_CNVS_FACTOR": 0.9,
                "FUT_CTD_CUSIP": f"BOND{tenor}",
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
    bonds = [(f"BOND{n}", 0.0, "2025-01-15", end, 90.0) for n, end in MATURITY.items()]
    write_crsp(folder, bonds, DATES)
    contracts = [
        (code, month, volume, 100)
        for code in CONTRACT_CODES.values()
        for month, volume in [("0625", 9.0), ("0925", np.where(TRADED, 5.0, 0.0))]
    ]
    write_wrds_futures(folder, contracts, DATES)

    with pytest.MonkeyPatch.context() as patch:
        for module in [
            format_bbg_basis_treas_sf,
            calc_basis_bloomberg,
            calc_basis_delivery_adjusted,
            calc_basis_crsp_prices,
            calc_basis_versions,
            create_ftsfr_datasets,
        ]:
            patch.setattr(module, "DATA_DIR", folder)
            module.main()

    published = pd.read_parquet(folder / "ftsfr_treasury_sf_basis.parquet")
    assert list(published.columns) == ["unique_id", "ds", "y"]
    versions = pd.read_parquet(folder / "treasury_sf_basis.parquet")
    return published, versions.set_index(["tenor", "date"])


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
    published = datasets[0][datasets[0]["unique_id"] == f"Treasury_SF_{tenor}Y"]
    assert list(published["ds"]) == list(DATES[TRADED])
    assert np.allclose(published["y"], (implied_repo - ois)[TRADED])
    # The same in the other file, with its inputs
    one = datasets[1].loc[tenor]
    traded = one.loc[DATES[TRADED]]
    assert np.allclose(traded["basis"], published["y"])
    assert np.allclose(traded["implied_repo"], implied_repo[TRADED])
    assert np.allclose(traded["ois"], ois[TRADED])
    assert (traded["futures_price"] == price).all() and (traded["volume"] == 5).all()
    assert (traded["delivery_date"] == delivery).all()
    assert (traded["ctd_cusip"] == f"BOND{tenor}").all()
    assert (one["delivery_month"] == "2025-09-01").all()
    # With CRSP's price of the bond, 90, and the factor of the exchange instead of 0.9. In
    # these three it is a gain, or a loss, as above, so the delivery day is the same
    if tenor in (2, 5, 20):
        end, month = pd.Timestamp(MATURITY[tenor]), pd.Timestamp("2025-09-01")
        left = (end.year - month.year) * 12 + end.month - month.month
        step = GRADE[f"{tenor}Y"]["cf_step"]
        factor = float(conversion_factor(0.0, left, step))
        crsp_only = 10_000 * (price * factor - 90) / 90 * 360 / days - ois
        assert np.allclose(traded["basis_crsp_only"], crsp_only[TRADED])
    # The day without a trade has the volume, the contract, and the front contract only
    # (2Y: the bond is too long for that one, so there is no row)
    if tenor == 2:
        assert list(one.index) == list(DATES[TRADED])
        return
    idle = one.loc[DATES[~TRADED][0]]
    assert idle["volume"] == 0
    assert idle[["basis", "basis_issued_only", "basis_bloomberg", "basis_crsp_only"]].isna().all()
    assert one["basis_front_contract"].notna().all()


@pytest.mark.parametrize("tenor", list(MARKET))
def test_bloomberg_basis_in_bps(datasets, tenor):
    """Bloomberg's implied repo minus OIS at the end of the contract month."""
    days = (pd.Timestamp("2025-09-30") - DATES).days.to_numpy()
    # The curve points are placed at 90 and 180 days in this method
    ois_3m, ois_6m = 3 + 91 / 365, 3 + 182 / 365
    ois = ois_3m + (ois_6m - ois_3m) * (days - 90) / 90 + 0.01 * np.arange(10)
    basis = datasets[1].loc[tenor, "basis_bloomberg"].dropna()
    assert list(basis.index) == list(DATES[TRADED])
    assert np.allclose(basis, 100 * (MARKET[tenor][2] - ois)[TRADED])
