# Changelog

## December 29, 2026

**Bad data instead of outliers** (delivery-adjusted series only; the Bloomberg series does not change).
The authors' outlier rule is gone from the main series. It dropped real days, such as 15 days of the 10Y in 2022-2023,
and missed wrong prices. Four checks of the input data take its place: placeholder prices after a roll,
first prices that the next one corrects, `FUT_PX` of another time of the day (before August 25, 2008),
and a bond that is not the cheapest to deliver. Of the 48 days that the old rule dropped, 29 are still out and 19 are back.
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

An earlier version of this repository computed "Treasury yield minus SOFR OIS swap rate," which is a yield spread, not the cash-futures basis. That implementation has been removed.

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
