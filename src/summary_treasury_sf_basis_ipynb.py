# ---
# jupyter:
#   jupytext:
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.18.1
#   kernelspec:
#     display_name: Python 3
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Treasury Cash-Futures Basis Summary
#
# The Treasury cash-futures basis trade buys a deliverable Treasury (the
# cheapest-to-deliver, or CTD, bond), finances it in repo, and sells the
# corresponding Treasury futures contract, locking in the futures invoice
# price at delivery. The return earned by carrying the bond to delivery is
# the **implied repo rate (IRR)**. The arbitrage spread compares this
# implied repo to a maturity-matched OIS rate:
#
# $$\text{Basis} = \text{IRR} - \text{OIS} \quad \text{(bps)}$$
#
# `treasury_sf_basis.parquet` has several versions of the basis. This notebook compares two:
#
# 1. **The main series** (`basis`) — computes the IRR from
#    futures and bond prices and *chooses the bond and the delivery date
#    together*, the way the short who owns these options would. Notes that will be
#    issued before delivery count too, because the futures price already reflects them. The choice of
#    the date follows George Lord and Max Zhalilo
#    (https://github.com/maxz073/p10_Siriwardane_et_al_2026).
# 2. **The paper's method** (`basis_bloomberg`) — uses Bloomberg's `FUT_IMPLIED_REPO_RT`, which
#    assumes delivery on the last delivery day of the bond that is cheapest
#    for that day. When carry is negative
#    (financing cost exceeds coupon income), the short can prefer to deliver
#    *early*, and the fixed-date assumption understates the implied repo.
#
# Both series leave out the days on which the deferred contract did not trade, as in the
# paper. The Bloomberg series is also cleaned with the authors' outlier rule. From the
# main series we take out only days with bad input data; large values with
# good data stay (see "Bad data in the main series" in docs_src/replication_notes.md).

# %%
import matplotlib.pyplot as plt
import pandas as pd

from settings import config

DATA_DIR = config("DATA_DIR")
OUTPUT_DIR = config("OUTPUT_DIR")

# %% [markdown]
# ## Data Overview

# %%
from calc_basis_versions import load_basis

tenors = ["2Y", "5Y", "10Y", "20Y", "30Y"]
df = pd.read_parquet(DATA_DIR / "treasury_sf_basis.parquet")
main_wide = load_basis("basis")
bbg_wide = load_basis("basis_bloomberg")

print(f"{len(df):,} rows, {df['date'].min().date()} to {df['date'].max().date()}")
versions = ["basis", "basis_issued_only", "basis_bloomberg", "basis_crsp_only", "basis_front_contract"]
df.groupby("tenor")[versions].count()

# %% [markdown]
# ### All versions: median by year (bps)

# %%
df.groupby(["tenor", df["date"].dt.year.rename("year")])[versions].median().round(1)

# %% [markdown]
# ### Summary Statistics (bps)

# %%
stats = pd.concat(
    {
        "Main series": main_wide.describe().T[["count", "mean", "std", "min", "max"]],
        "Bloomberg": bbg_wide.describe().T[["count", "mean", "std", "min", "max"]],
    },
    axis=1,
)
stats.round(2)

# %% [markdown]
# The table below shows the main series minus the
# Bloomberg-method basis. Before August 25, 2008 it is mostly noise in the
# Bloomberg method, which combines prices of two times of the day (see
# "Where we deviate, and why" in docs_src/replication_notes.md). After that,
# the adjusted IRR is a maximum over bonds and delivery dates and cannot be below
# Bloomberg's, and the difference is large only when early delivery is
# optimal (2022-2024) or when a note that is not issued yet is the cheapest (mostly the
# 2Y in 2004 and 2005, and some weeks of the 10Y). The two
# *basis* series can still differ in either direction, by up to 10 bps
# downward: early delivery also shortens the OIS horizon, and when the OIS
# curve is inverted the shorter rate is higher. The interpolation grids differ
# slightly as well.

# %%
diff = (main_wide - bbg_wide).dropna(how="all")
diff.describe().T[["count", "mean", "std", "min", "max"]].round(2)

# %% [markdown]
# ### Basis Time Series: Both Methods by Tenor

# %%
fig, axes = plt.subplots(len(tenors), 1, figsize=(14, 18), sharex=True)
for ax, tenor in zip(axes, tenors):
    ax.plot(main_wide.index, main_wide[tenor], label="Main series",
            color="C0", linewidth=0.9)
    ax.plot(bbg_wide.index, bbg_wide[tenor], label="Bloomberg implied repo",
            color="C3", linewidth=0.9, alpha=0.7)
    ax.axhline(0, color="black", linestyle="--", alpha=0.5)
    ax.set_title(f"{tenor} tenor")
    ax.set_ylabel("Basis (bps)")
    ax.legend(loc="lower left")
    ax.grid(True, alpha=0.3)
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "treasury_sf_basis_comparison.png", dpi=150,
            bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Optimal Holding Period
#
# The days from the trade date to the best delivery date. Sawtooth jumps between the start and the end of the
# delivery window are the delivery option switching between early delivery
# (negative carry) and late delivery (positive carry).

# %%
df["days"] = (df["delivery_date"] - df["date"]).dt.days
fig, ax = plt.subplots(figsize=(14, 5))
for tenor, one in df.dropna(subset=["days"]).groupby("tenor"):
    ax.plot(one["date"], one["days"], label=f"{tenor}Y", linewidth=0.8)
ax.set_ylabel("Holding period (days)")
ax.set_title("Optimal Holding Period by Tenor (trade date to optimal delivery)")
ax.legend(title="Tenor")
ax.grid(True, alpha=0.3)
plt.tight_layout()
plt.show()

# %% [markdown]
# ### Method Difference: Main Series Minus Bloomberg

# %%
fig, ax = plt.subplots(figsize=(14, 5))
for tenor in tenors:
    ax.plot(diff.index, diff[tenor].rolling(21).mean(), label=tenor, linewidth=0.9)
ax.axhline(0, color="black", linestyle="--", alpha=0.5)
ax.set_ylabel("Difference (bps, 21-day MA)")
ax.set_title("Main Series Minus Bloomberg-Method Basis")
ax.legend(title="Tenor")
ax.grid(True, alpha=0.3)
plt.tight_layout()
plt.show()

# %% [markdown]
# ## Data Definitions
#
# ### ftsfr_treasury_sf_basis
#
# | Variable | Description |
# |----------|-------------|
# | unique_id | Tenor identifier (e.g., Treasury_SF_2Y, Treasury_SF_10Y) |
# | ds | Date |
# | y | Basis spread in basis points (the column `basis` of `treasury_sf_basis`) |
#
# The columns of `treasury_sf_basis` are described in `chartbook.toml`.
#
# ### Series
#
# | Code | Futures contract | Description |
# |------|------------------|-------------|
# | Treasury_SF_2Y | TU (2Y note) | 2-Year cash-futures basis |
# | Treasury_SF_5Y | FV (5Y note) | 5-Year cash-futures basis |
# | Treasury_SF_10Y | TY (10Y note) | 10-Year cash-futures basis |
# | Treasury_SF_20Y | US (classic bond) | 20-Year cash-futures basis |
# | Treasury_SF_30Y | WN (Ultra Bond) | 30-Year cash-futures basis |

# %%
