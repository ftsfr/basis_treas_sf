# Changelog

## December 29, 2026

**Back to the outlier rule of the paper** (all versions but `basis_bloomberg`, which always had it). It replaces our own checks for bad prices, with a
limit of 40 bps that we had chosen ourselves. The mean absolute basis of the main series rises by 0.1 to 0.2 bps in each tenor. 78 days come back,
11 go, and 21 change by more than 10 bps, some of them because of a wrong price in CRSP. The file now has 22,442 rows, before 22,375. See "Outliers" in the
replication notes. The entries below describe the files before this change.

**Two files instead of four, and a new main series.** `ftsfr_treasury_sf_basis` now counts notes that are not issued yet, if they are better
than all issued bonds by more than 25 bps. The futures price already reflects such a note, so without it the basis was far too low
until the issue day. 585 values change, all of them up; the days are the same.

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Days that change | 365 | 0 | 220 | 0 | 0 |
| Median basis 2004 (bps), before | -151.6 | -54.9 | -63.6 | -80.6 | – |
| Median basis 2004 (bps), now | -44.0 | -54.9 | -63.6 | -80.6 | – |
| Median basis 2005 (bps), before | -142.0 | -52.0 | -85.0 | -25.6 | – |
| Median basis 2005 (bps), now | -45.1 | -52.0 | -85.0 | -25.6 | – |
| Median basis 2024 (bps), before | 9.9 | 12.9 | 11.7 | -31.1 | -51.3 |
| Median basis 2024 (bps), now | 9.9 | 12.9 | 13.8 | -31.1 | -51.3 |
| Mean absolute basis (bps), whole sample, before | 28.1 | 24.1 | 36.2 | 28.0 | 30.9 |
| Mean absolute basis (bps), whole sample, now | 20.9 | 24.1 | 34.7 | 28.0 | 30.9 |
| Mean absolute basis (bps), January 2010 to February 2020, before | 14.1 | 12.6 | 18.8 | 16.6 | 10.6 |
| Mean absolute basis (bps), January 2010 to February 2020, now | 14.1 | 12.6 | 18.2 | 16.6 | 10.6 |

All versions are now in one file, `treasury_sf_basis.parquet`, with one row per `date` and `tenor` (2, 5, 10, 20, 30):

| Where the values were | Where they are now |
|---|---|
| `ftsfr_treasury_sf_basis_bbg.parquet`, **published until now** | Column `basis_bloomberg` (without the days without a trade, see below) |
| `ftsfr_treasury_sf_basis.parquet` before this change | Column `basis_issued_only` |
| `treasury_sf_basis_crsp.parquet`, never published | Column `basis_crsp_only` |
| `treasury_sf_basis_versions.parquet`, never published | `with_unissued` is `basis`, `observed` is `basis_issued_only`, `paper` is `basis_bloomberg`, `front_contract` is `basis_front_contract`, `front_net_basis_32nds` is `net_basis_32nds` |

To get the old Bloomberg file:

```python
df = pd.read_parquet("_data/treasury_sf_basis.parquet").dropna(subset=["basis_bloomberg"])
df["unique_id"] = "Treasury_SF_" + df["tenor"].astype(str) + "Y"
df = df.rename(columns={"date": "ds", "basis_bloomberg": "y"})[["unique_id", "ds", "y"]]
```

- All numbers of the four files are in the new one, unchanged. Of the versions file, the columns `ctd_maturity` and `front_delivery_month` are gone.
- The CRSP file is now the new pull, to November 30, 2026. All results are the same as with the stand-in.
- The other files in `_data/` are working files.

**Days without a trade are left out, as in the paper** (both published series). The volume of each contract comes from WRDS
(`src/pull_wrds_treasury_futures.py`), because our Bloomberg files do not have it. No value that is in both files changes.
See "The volume filter" in the replication notes.

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Days, January 2010 to February 2020, paper | 2,347 | 2,388 | 2,477 | 2,494 | 1,734 |
| Main series, before | 2,474 | 2,504 | 2,517 | 2,521 | 2,300 |
| Main series, now | 2,348 | 2,389 | 2,475 | 2,491 | 1,734 |
| Bloomberg series, before | 2,537 | 2,535 | 2,538 | 2,537 | 2,523 |
| Bloomberg series, now | 2,348 | 2,388 | 2,475 | 2,492 | 1,734 |
| Mean absolute basis (bps) in these years, main series, before | 13.9 | 12.5 | 18.8 | 16.6 | 11.9 |
| Mean absolute basis (bps) in these years, main series, now | 14.1 | 12.6 | 18.8 | 16.6 | 10.6 |
| Mean absolute basis (bps) in these years, Bloomberg series, before | 13.0 | 12.3 | 18.7 | 16.7 | 13.7 |
| Mean absolute basis (bps) in these years, Bloomberg series, now | 13.2 | 12.4 | 18.6 | 16.8 | 10.5 |
| Days, whole sample, main series, before | 4,781 | 5,083 | 5,237 | 5,231 | 3,424 |
| Days, whole sample, main series, now | 4,522 | 4,849 | 5,168 | 5,181 | 2,655 |

- The main file has 22,375 rows, before 23,756. The Bloomberg file has 22,310, before 24,754.
- The check for placeholder prices is simpler: with the volume it only looks for copies of the front contract's price. The old one had
  removed 19 days on which the contract traded. They are back in the main series.
- June 11, 2004 is out of the main series. The bond market was closed.
- The settlement prices from WRDS confirm Bloomberg's `PX_LAST`. No price was changed.
- The new pull script has not been run by `doit` yet. Its input here comes from the same WRDS tables, pulled on December 29.
- The entries below describe the files before this change, so some of their counts are now lower.

**Several ways to calculate the basis.** The new file `treasury_sf_basis_versions.parquet` has them side by side, one
row per day and tenor: our main series, the same with notes that are not issued yet, the paper's method, the front
contract, and its net basis in 32nds. The two published files do not change. See "Several ways to calculate the basis" in the
replication notes.

- With the unissued notes, 383 days of the 2Y and 222 of the 10Y change, by more than 25 bps each. The median 2Y basis is
  -44 instead of -152 bps in 2004, and -45 instead of -142 bps in 2005.
- The notes said that 38 days of the 10Y in 2022 and 2023 had this problem. It is 52 days in these years and 222 in the whole sample.
- `bond_and_delivery_day.parquet` has four more columns: coupon rate, maturity, settlement date, and delivery month.

**The bond is chosen together with the delivery date** (delivery-adjusted series only; the Bloomberg series does
not change). Bloomberg names the cheapest bond for delivery on the last day. For early delivery another bond can
be cheaper, mostly in the 2Y since 2023. The series now takes the best pair of bond and date from all bonds that
can be delivered. In the delivery month the futures price meets the price of our bond, within 0.04 points in
nine contracts of 2023 to 2025; Bloomberg's bond is 0.10 to 0.21 points dearer. See "The bond and the delivery
day" in the replication notes.

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Median basis (bps), 2023, before | -43.2 | 8.5 | 9.0 | -64.1 | -105.4 |
| Median basis (bps), 2023, now | 4.6 | 9.2 | 9.1 | -58.4 | -105.4 |
| Median basis (bps), 2024, before | -31.5 | 13.0 | 11.5 | -33.9 | -48.9 |
| Median basis (bps), 2024, now | 9.9 | 13.0 | 11.7 | -31.1 | -45.7 |
| Mean absolute basis (bps), whole sample, before | 31.2 | 24.4 | 36.2 | 28.4 | 29.8 |
| Mean absolute basis (bps), whole sample, now | 28.1 | 24.1 | 36.2 | 28.0 | 29.7 |
| Mean absolute basis (bps), January 2010 to February 2020, before | 13.8 | 12.5 | 18.8 | 16.7 | 11.8 |
| Mean absolute basis (bps), January 2010 to February 2020, now | 13.9 | 12.5 | 18.8 | 16.6 | 11.9 |
| Days that change by more than 5 bps, whole sample | 13% | 3% | 2% | 3% | 4% |

- The 5Y falls by up to 92 bps in the first quarter of 2007. Bloomberg named a note that could not be delivered.
- 5Y on February 28, 2008 and 30Y on May 10, 2019 are back, with the right bond. Two days of the 20Y are now out
  (May 14, 2004 and January 16, 2008). The file still has 23,756 rows.
- The CRSP pull now takes all notes and bonds: `crsp_treasury_notes_bonds.parquet` replaces
  `crsp_treasury_ctd.parquet`. The new query was run on December 29, 2026; the
  script itself has not been run by `doit` yet. For the bonds that were in the old file, all prices are equal.
- New files: `bond_and_delivery_day.parquet` (the bond and date of each day) and
  `treasury_sf_basis_crsp.parquet` (the basis without Bloomberg's bond fields, from December 2001, to compare).

**Bad data instead of outliers** (delivery-adjusted series only; the Bloomberg series does not change).
The authors' outlier rule is gone from the main series. It dropped real days, such as 15 days of the 10Y in 2022-2023,
and missed wrong prices. Checks of the input data take its place: placeholder prices after a roll,
first prices that the next one corrects, and `FUT_PX` of another time of the day (before August 25, 2008).
Of the 48 days that the old rule dropped, 27 are still out and 21 are back, 4 of them with another bond (see
the change above). In this table 2 of these 4 days are still out.
The reasons for each are in the replication notes ("Bad data in the main series").

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Days, whole sample, before | 4,964 | 5,215 | 5,274 | 5,295 | 3,834 |
| Days, whole sample, now | 4,781 | 5,082 | 5,237 | 5,233 | 3,423 |
| Mean absolute basis (bps), whole sample, before | 30.6 | 24.6 | 35.8 | 28.4 | 34.4 |
| Mean absolute basis (bps), whole sample, now | 31.2 | 24.4 | 36.2 | 28.4 | 29.8 |
| Days, January 2010 to February 2020, before | 2,536 | 2,534 | 2,538 | 2,537 | 2,523 |
| Days, January 2010 to February 2020, now | 2,474 | 2,504 | 2,517 | 2,521 | 2,300 |
| Mean absolute basis (bps), January 2010 to February 2020, before | 13.7 | 12.5 | 18.8 | 16.7 | 13.7 |
| Mean absolute basis (bps), January 2010 to February 2020, now | 13.8 | 12.5 | 18.8 | 16.7 | 11.8 |
| Paper, Table 1 | 13 | 12 | 18 | 17 | 11 |

The file has 23,756 rows, before 24,582. No value that is in both files changes. A new file,
`_data/basis_days_left_out.parquet`, lists the days that are left out, with the reason.

## December 28, 2026

**The futures price before August 25, 2008** (delivery-adjusted series only). Bloomberg's
implied repo combined `PX_LAST` with a bond price of another time of the day until August 22,
2008. The series now uses `FUT_PX` on those days, the futures price that goes with the bond price. See
"Where we deviate, and why" in the replication notes. Nothing changes from August 25, 2008 on, and
nothing in the Bloomberg series.

| March 2004 to August 22, 2008 | 2Y | 5Y | 10Y | 20Y |
|---|---|---|---|---|
| Days, before | 1,105 | 1,108 | 1,109 | 1,109 |
| Days, now | 777 | 1,029 | 1,101 | 1,107 |
| Median daily change (bps), before | 7.3 | 11.2 | 14.8 | 21.0 |
| Median daily change (bps), now | 5.8 | 7.5 | 8.8 | 10.5 |
| Highest value (bps), before | 27 | 115 | 101 | 295 |
| Highest value (bps), now | 10 | 129 | -7 | 65 |
| Mean (bps), before | -87 | -49 | -87 | -47 |
| Mean (bps), now | -90 | -49 | -86 | -46 |

The file has 24,582 rows, before 24,999. The correlation with the authors' series, which keeps the old
prices, is now 0.92, 0.95, 0.97, 0.89, and 1.00 over the whole sample.

## December 2026

An earlier version of this repository computed "Treasury yield minus SOFR OIS swap rate," which is a yield
spread, not the cash-futures basis. That implementation has been removed.

Files built before December 2026 differ as follows.

- **CTD price from CRSP, then a 5-day centered median.** The CRSP mid was
  combined with Bloomberg's `PX_LAST`. The daily change of the gross basis was
  about five times as large as with Bloomberg's own bond price (20Y,
  2009–2014: median 0.16 against 0.03 points), which is what two prices taken
  at different times of the day would give. The median hid this noise, but it
  used the two following days and is not part of the paper's method. Both are
  gone.
- **Last delivery day.** All contracts were assumed to end with the contract
  month, which understated the 2Y implied repo by 5 bps on average.
- **Coupon dates** were 1–3 days off for bonds that mature at a month-end.
- **Forward fill.** The Bloomberg series carried the last value over holidays
  and over removed outliers for up to five days.
- **Outlier rule.** The Bloomberg series measured all days of a window from one
  median instead of each from its own: 9 days more are dropped now and 3 fewer.
  The delivery-adjusted series had no outlier rule.
- **Unfinished contract month.** If the data ended inside a contract month, the
  Bloomberg method took the last day in the file as the end of the contract.
  The files on hand end in May, so no published value was affected. One small
  exception remains: the files have an empty row on Good Friday, March 29,
  2024, so that contract month ends one day later than by the calendar (at most
  0.2 bps).
- **Volume filter.** It used `FUT_AGGTE_VOL`, the volume of all listed
  contracts together, and so removed nothing.

| Delivery-adjusted series | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Correlation with Siriwardane et al., before | 0.88 | 0.91 | 0.94 | 0.58 | 0.56 |
| Correlation with Siriwardane et al., after these changes | 0.93 | 0.97 | 0.99 | 1.00 | 1.00 |
| Highest value in March 2020 (bps), before | 119 | 165 | 177 | 274 | 649 |
| Highest value in March 2020 (bps), after | 94 | 91 | 66 | 21 | 82 |
