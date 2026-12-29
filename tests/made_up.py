"""Made-up input files in the format of the pulls."""

import numpy as np
import pandas as pd


def write_crsp(folder, bonds, dates):
    """The CRSP file. ``bonds``: (cusip, coupon, issued, maturity, price) per bond.

    A price is one number or one per date; a missing one has no row.
    """
    rows = []
    for cusip, coupon, issued, maturity, price in bonds:
        prices = np.broadcast_to(np.asarray(price, dtype=float), len(dates))
        rows.append(
            pd.DataFrame(
                {
                    "tcusip": cusip,
                    "caldt": dates,
                    "tdatdt": pd.Timestamp(issued),
                    "tmatdt": pd.Timestamp(maturity),
                    "coupon_rate": float(coupon),
                    "clean_price": prices,
                    "tdtotout": 40_000.0,
                }
            )
        )
    df = pd.concat(rows).dropna(subset=["clean_price"])
    df.to_parquet(folder / "crsp_treasury_notes_bonds.parquet", index=False)


def write_wrds_futures(folder, contracts, dates):
    """The WRDS file. ``contracts``: (code, "MMYY", volume, open interest) per contract.

    Volume and open interest are one number or one per date; a missing volume has no row.
    """
    rows = []
    for code, month, volume, open_interest in contracts:
        volume, open_interest = (
            np.broadcast_to(np.asarray(x, dtype=float), len(dates)) for x in (volume, open_interest)
        )
        rows.append(
            pd.DataFrame(
                {
                    "contrcode": float(code),
                    "contrdate": month,
                    "date_": dates,
                    "settlement": 100.0,
                    "volume": volume,
                    "openinterest": open_interest,
                }
            )
        )
    df = pd.concat(rows).dropna(subset=["volume"])
    df.to_parquet(folder / "wrds_treasury_futures.parquet", index=False)
