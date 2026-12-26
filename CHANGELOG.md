# Changelog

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
| Correlation with Siriwardane et al., now | 0.93 | 0.97 | 0.99 | 1.00 | 1.00 |
| Highest value in March 2020 (bps), before | 119 | 165 | 177 | 274 | 649 |
| Highest value in March 2020 (bps), now | 94 | 91 | 66 | 21 | 82 |
