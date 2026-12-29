# Replication notes: Treasury cash-futures basis

The method in detail, comparisons with the papers, and limits of the data. For how to get the data, see the [README](../README.md).

## How the Treasury cash-futures basis trade works

### Futures contracts and delivery

CME Treasury futures (TU = 2Y note, FV = 5Y note, TY = 10Y note,
US = classic bond, WN = Ultra Bond) are physically settled: the **short**
chooses *which* bond to deliver from a basket of eligible Treasuries and
*when* to deliver within the delivery month. The long pays the **invoice
price**

$$
\text{Invoice} = F \cdot CF + A_e,
$$

where $F$ is the futures price, $CF$ the bond-specific **conversion factor**
(the price at which the bond would yield 6%, making different coupons
roughly comparable), and $A_e$ accrued interest at delivery. Because
conversion factors are imperfect, one bond — the **cheapest-to-deliver
(CTD)** — is most economical to deliver, and futures prices track the CTD.

### Gross basis, carry, and the implied repo rate

For a deliverable bond with clean price $P$, the **gross basis** is
$B = P - F \cdot CF$. Carrying the bond to delivery earns coupon income and
pays repo financing; gross basis net of this carry is the **net basis**.
The same economics expressed as a rate of return: the **implied repo rate
(IRR)** is the financing rate at which the cash-and-carry trade — buy the
CTD at the dirty price $P + A_b$, deliver it at the invoice price — breaks
even:

$$
\text{IRR}(T_d) =
\frac{F \cdot CF + A_e + I_c - (P + A_b)}{(P + A_b)\, d_1 - I_c\, d_2},
$$

with settlement-to-delivery period $d_1$ (Act/360), intervening coupon
$I_c$ reinvested over $d_2$, and accrued interest $A_b$/$A_e$ at
settlement/delivery. (Full variable definitions and conventions are in the
data dictionaries in `chartbook.toml`.)

### The arbitrage

If the IRR exceeds the actual term financing rate, an arbitrageur can buy
the CTD, finance it in repo, short the futures, and deliver — earning the
spread. The basis spread reported here benchmarks the IRR against OIS:

$$
\text{Basis} = \text{IRR} - \text{OIS} \quad \text{(bps)}.
$$

- **Basis > 0**: futures trade rich; the cash-and-carry (long bond / short
  futures) earns more than OIS. This is the classic hedge-fund "basis
  trade," historically driven by asset managers' demand for long futures
  exposure.
- **Basis < 0**: futures trade cheap; the reverse trade is favorable.

The financing benchmark varies by author — Fleckenstein and Longstaff use
maturity-matched term repo, Barth and Kahn use T-bills maturing at
delivery (assumed on the first delivery date), and Siriwardane, Sunderam,
and Wallen use maturity-matched OIS.
This pipeline follows the OIS convention. Like Siriwardane et al., it uses
the **first-deferred** contract (the second-nearest quarterly expiry) to
avoid delivery-month complications.

In a frictionless market the basis would be ~0. Persistent deviations
reflect intermediary balance-sheet costs (Fleckenstein and Longstaff find a
mean 5Y futures-cash funding basis of 58.7 bps vs term repo over
1991–2018), hedge-fund positioning and repo funding (Barth and Kahn 2021;
hedge fund short Treasury futures reached roughly $1 trillion in 2024–25),
and segmented funding markets (Siriwardane et al., Table 1, report means of
the **absolute** spread vs OIS of 11–18 bps over 2010–Feb 2020; the signed
means here are between about −11 and +8 bps). The basis blew out in
March 2020 when basis-trade unwinds collided with dealer balance-sheet
constraints; futures margins spiked and the Fed bought roughly $1 trillion
of Treasuries in three weeks.

### The delivery timing option — why Bloomberg's basis is biased

The futures short owns several embedded options: the **quality option**
(which bond to deliver), the **timing option** (when in the delivery month
to deliver), and end-of-month/wildcard options. The timing option matters
directly for the IRR:

- **Positive carry** (coupon income > financing cost): every extra day of
  holding earns money, so the short delivers **late** (last delivery day).
- **Negative carry** (financing cost > coupon income; typical when
  short-term rates exceed bond yields): holding costs money, so the short
  delivers **early** (first delivery day).

This is not exotic: it is the stated market convention. CME's own basis
education materials instruct that the prospective delivery date should be
taken as "the contract's first delivery day, if carry to delivery is
negative, or its last delivery day, if carry to delivery is positive." The
papers treat the option differently. Fleckenstein and Longstaff abstract from
it and note that this may slightly understate the basis (p. 5061, fn. 11).
The Fed's basis-trade note (Glicoes, Iorio, Monin, and Petrasek 2024) compares
the marginal financing cost with the carry and picks the first or the last
delivery date. This pipeline takes the date with the highest IRR. The two
rules agree when the IRR is close to the financing rate.

Bloomberg's `FUT_IMPLIED_REPO_RT` instead assumes delivery on the contract's
last delivery day. When early delivery is optimal, that *understates* the
implied repo. The delivery-adjusted method maximizes the IRR over candidate
delivery dates (first delivery day, last delivery day, and the CTD's
coupon/ex-coupon dates when they fall inside the window):

$$
\text{IRR}^* = \max_{T_d \in \mathcal{D}} \text{IRR}(T_d).
$$

What the option is worth in this data, as the average increase of the implied
repo over last-day delivery (bps):

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Whole sample | 6.5 | 4.5 | 3.4 | 0.7 | 1.0 |
| 2004–2005 | 0.0 | 0.1 | 0.0 | 0.0 | – |
| 2006 | 30.9 | 7.2 | 9.4 | 0.1 | – |
| 2007 | 28.9 | 8.4 | 5.2 | 0.0 | – |
| 2008–2017 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| 2018 | 12.3 | 0.2 | 0.1 | 0.0 | 0.0 |
| 2019 | 1.7 | 0.2 | 3.7 | 0.0 | 0.0 |
| 2020 | 0.0 | 1.8 | 0.0 | 0.0 | 0.0 |
| 2021 | 0.0 | 0.1 | 0.0 | 0.0 | 0.0 |
| 2022 | 23.4 | 16.8 | 3.0 | 0.0 | 0.0 |
| 2023 | 41.9 | 33.1 | 27.5 | 8.0 | 7.7 |
| 2024 | 6.9 | 20.4 | 22.5 | 6.9 | 7.2 |
| 2025, to May | 0.3 | 13.9 | 3.3 | 0.0 | 2.4 |

So the option matters in years of negative carry and mostly for the shorter
tenors. The first delivery day is optimal on 24% of days for the 2Y and 7%
for the 20Y. The implied repo itself is never below its last-day value. From
August 25, 2008, when both series use the same prices (see "Where we deviate"),
the two published *basis* series can still differ in either direction, by up to
10 bps downward: early delivery also shortens the OIS horizon, and when the
OIS curve is inverted the shorter rate is higher. The interpolation grids
differ slightly as well.

## Methods summary

| | Delivery-adjusted | Bloomberg |
|---|---|---|
| Implied repo | Computed from Bloomberg futures and CTD prices, maximized over delivery dates | Bloomberg `FUT_IMPLIED_REPO_RT` (last delivery day) |
| Futures price | At the time of the bond price: `FUT_PX` before August 25, 2008, `PX_LAST` from then on | `PX_LAST` |
| Contract | First-deferred generic (TU2, FV2, TY2, US2, WN2) | Same |
| Financing benchmark | OIS interpolated (linear in days) to the *optimal holding period* | OIS interpolated (piecewise linear) to contract month-end |
| Cleaning | Days with bad input data go, large values with good data stay; then the volume filter (see below); no smoothing | The authors' outlier rule, then the volume filter; no filling of missing days |
| Output | `ftsfr_treasury_sf_basis.parquet` | `ftsfr_treasury_sf_basis_bbg.parquet` |

The Bloomberg method follows the authors' public code
([arbitrage-spreads-public](https://github.com/esiriwardane/arbitrage-spreads-public))
and equals their series within 0.2 bps on every common day. Their appendix
(A.1.4, fn. 3) describes the OIS leg as the average of the 3- and 6-month
rates; their code interpolates to the contract's maturity, and so does this
pipeline.

## Comparison with Table 1 of the paper

Absolute basis in basis points, January 2010 to February 2020. "Same days" keeps only the
days of the authors' own series; "all days" is our file, which still has days without
trades (see the volume filter below). The first rows show how close we get to the paper with its
own method; "our series" is the main one.

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Mean, paper | 13 | 12 | 18 | 17 | 11 |
| Mean, Bloomberg method, same days | 13.2 | 12.4 | 18.6 | 16.8 | 10.5 |
| Mean, Bloomberg method, all days | 13.0 | 12.3 | 18.7 | 16.7 | 13.7 |
| Mean, our series, all days | 13.8 | 12.5 | 18.8 | 16.7 | 11.8 |
| Median, paper | 12 | 9 | 15 | 13 | 9 |
| Median, Bloomberg method, same days | 11.8 | 9.0 | 14.8 | 12.5 | 8.2 |
| Standard deviation, paper | 9 | 11 | 15 | 14 | 10 |
| Standard deviation, Bloomberg method, same days | 9.0 | 10.6 | 15.1 | 14.2 | 9.8 |
| Largest, paper | 62 | 58 | 113 | 79 | 180 |
| Largest, Bloomberg method, same days | 58.5 | 54.2 | 113.5 | 79.2 | 179.5 |

`src/compare_to_papers.py` writes the full table, with the AR(1) coefficients, to
`_output/table_1.csv`.

## Where we deviate, and why

The Bloomberg series (`ftsfr_treasury_sf_basis_bbg`) follows the authors and shows that we can get
close to their numbers. The main series (`ftsfr_treasury_sf_basis`) uses the method that we think
is most correct. It differs only where the data show that our choice is better:

| | The authors | Our main series | Why ours is more correct |
|---|---|---|---|
| Delivery date | The last one | The best one for the short | The short chooses the date. When carry is negative, the last day is not the best (see above) |
| Futures price before August 25, 2008 | `PX_LAST` | `FUT_PX` | `PX_LAST` is from another time of the day than the bond price |
| Unusual values | Dropped if far from the values of the 45 days before and after | Dropped only if an input is wrong | A large value can be real, and a wrong price can give a normal value. The authors' rule removes real days and misses wrong ones |
| Days without trades | Dropped | Only the placeholder prices are dropped, until we have the volume | Not a choice: our Bloomberg files lack the field. See "Known open difference" |

What each choice does to the mean absolute basis (bps), one after the other:

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| **June 23, 2004 to May 2025** | | | | | |
| The authors' method | 38.2 | 26.5 | 36.6 | 29.2 | 34.7 |
| with the best delivery date | 32.3 | 24.3 | 35.0 | 28.5 | 34.4 |
| and `FUT_PX` before August 25, 2008 | 29.7 | 24.0 | 34.8 | 27.6 | 34.4 |
| and our checks for bad data | 30.2 | 23.8 | 35.1 | 27.6 | 29.8 |
| **January 2010 to February 2020** | | | | | |
| The authors' method | 13.0 | 12.3 | 18.7 | 16.7 | 13.7 |
| with the best delivery date | 13.7 | 12.5 | 18.8 | 16.7 | 13.7 |
| and `FUT_PX` (no effect in these years) | 13.7 | 12.5 | 18.8 | 16.7 | 13.7 |
| and our checks for bad data | 13.8 | 12.5 | 18.8 | 16.7 | 11.8 |
| Paper, Table 1 | 13 | 12 | 18 | 17 | 11 |

### The futures price before August 25, 2008

Bloomberg computes the implied repo with `PX_LAST`. Until August 22, 2008 it combines that price
with a bond price of another time of the day, so the basis has the market's move between the two
times in it. The evidence:

- The gap between Bloomberg's and CRSP's bond price does not react to the gap between
  `PX_LAST` and `FUT_PX` until August 22, 2008 (slope 0.00 to 0.01 in the 5Y, 10Y, and
  20Y, on about 1,000 days each). In the four weeks from August 25 it moves nearly one for one. The change
  comes at the same time in all contracts.
- With `FUT_PX` the median daily change of the basis falls from 14.8 to 8.6 bps (10Y)
  and from 21.0 to 10.2 bps (20Y). The daily changes of the 10Y and 20Y
  basis had a correlation of 0.89, now 0.35: most of it was one common error.
- Example: on January 23, 2008 the two 10Y futures prices are 1.25 points apart. The basis
  was -187, +101, and -38 bps on January 22, 23, and 24. With `FUT_PX` it is -178, -142, and -164 (January 22
  is now left out by check 3 below).

The mean hardly changes. Days without `FUT_PX` are left out (328 days of the 2Y, 79 of
the 5Y, 8 of the 10Y, 2 of the 20Y); most of the 2Y days have no trade in the authors' data,
but most of the 5Y days do. From August 25, 2008 no value changes, so Table 1 is not affected. The
authors' series and our Bloomberg series still have this noise before that day.

### Bad data in the main series

Four checks look at the inputs of a day, never at the size of its basis
(`bad_data_days` in `src/calc_basis_delivery_adjusted.py`). `basis_days_left_out.parquet` lists the
days with the reason. An input error counts if it moves the implied repo by more than 40 bps. We
chose 40 because 99% of the normal daily changes of the distance between the two contracts are
smaller, in every tenor (19, 18, 21, 37, and 39 bps). With 30 or 50 bps instead, no mean in the period
of Table 1 changes by more than 0.05 bps.

| Days left out, whole sample | 2Y | 5Y | 10Y | 20Y | 30Y | Known on the day? |
|---|---|---|---|---|---|---|
| 1. Placeholder price after a roll | 182 | 104 | 41 | 39 | 418 | Yes |
| 2. First price, corrected by the next one | 2 | 1 | 1 | 4 | 6 | No, on the day of the correction |
| 3. `FUT_PX` of another time than the bond price | 4 | 34 | 13 | 23 | 0 | Yes |
| 4. Wrong bond | 0 | 1 | 0 | 0 | 1 | Yes |

**1. Placeholder price.** After a roll, Bloomberg often has no market price of the new deferred
contract. It shows the price of the front contract, or keeps a fixed distance from it, for days. An
example is June 22 to July 7, 2023, with a 30Y basis of -350 to -400 bps. We drop a day when the distance to
the front contract has not moved since the roll *and* there was no trade that day. `FUT_PX` tells
us about the trade: from 2016 to February 2024 it is empty on every day without volume in the authors' data,
in all five tenors. A distance of exactly zero since the roll is a copy of the other price and also goes.

Until 2015, `FUT_PX` sometimes has a value on days without a trade. So 9, 30, 15, 10, and 90 days (2Y to 30Y)
with an unmoved distance and no trade are still in the series. Their mean absolute basis is not unusual (11 to
22 bps). They go when we have the volume.

The authors' volume data show how often the check hits a day with a trade. The unmoved
distance alone would be a bad check. In the liquid tenors it often stays the same for weeks with
trades every day:

| Share of the flagged days that had a trade, August 2008 to February 2024 | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Distance unmoved since the roll | 13% | 15% | 60% | 77% | 6% |
| Distance unmoved for three days or more | 6% | 10% | 54% | 77% | 6% |
| No `FUT_PX` | 21% | 26% | 28% | 17% | 20% |
| Both | 2% | 5% | 12% | 3% | 1% |
| Our check (both, or a distance of zero) | 3% | 5% | 15% | 3% | 2% |

In the 10Y these are 6 of 41 days, and 2 of the 6 have exactly the price of the front contract
(September 22 and 23, 2020). With both conditions the share is low from the first day on (9%, 5%, 21%,
8%, and 2% on day one), so we ask for no minimum number of days, and the check needs no later data.

**2. First price, corrected by the next one.** The distance to the front contract jumps by more than 40 bps
right after the first price(s), and at least half of the jump goes into the basis. For example, on
September 22, 2021 the 20Y contract (10 trades) was 0.6 points below the front contract, and 1.5 points on each of
the next three days. The basis was 92 bps on that day, -19 the day before, and -8 the day after.

**3. `FUT_PX` of another time.** Before August 25, 2008 `FUT_PX` is the last trade, and a thin contract may have
traded last at another time than the front contract. From `FUT_PX` to `PX_LAST` both should move alike.
Where they do not, the mismatch goes into the basis nearly one for one (median 0.8 to 1.0 by tenor).
After the fifth business day of its delivery month, the front contract is hardly traded and the mismatch says
nothing about ours, so we do not check then.

**4. Wrong bond.** The cheapest bond is the one with the highest implied repo. When Bloomberg changes the bond, we
price the old one with CRSP. On 993 of the 995 changes the old bond is at most 26 bps better, which is
the noise between the two sources. On February 28, 2008 (5Y) it is 377 bps better and on May 10, 2019 (30Y)
152 bps. The 5Y bond of 2008 was issued one day later.

### The days that the authors' rule drops

Until December 28, 2026 the main series used the authors' rule too. It dropped 48 days (5, 7, 18, 4, and
14 by tenor). We looked at the inputs of each one:

| | Days | Evidence |
|---|---|---|
| Still out: placeholder | 19 | 2Y: 2013-01-02, 2018-04-02. 5Y: 2012-04-02, 2018-01-02, 2018-04-02. 10Y: 2020-09-22, 23. 30Y: 12 days after rolls in 2012, 2013, 2014, 2017, and 2020 |
| Still out: first price corrected | 6 | 5Y: 2011-04-01. 10Y: 2013-12-20. 20Y: 2014-03-21, 2014-03-24, 2021-09-22. 30Y: 2024-12-20 |
| Still out: `FUT_PX` of another time | 2 | 5Y: 2005-03-22. 20Y: 2006-07-03 |
| Still out: wrong bond | 2 | 5Y: 2008-02-28. 30Y: 2019-05-10 |
| Back in: real | 16 | 15 days of the 10Y blocks of 2022-2023 (below). 2Y: 2005-03-31, when a new 2-year note became the cheapest bond; it gives the same implied repo on the next days |
| Back in: not clear | 3 | 2Y: 2018-08-31, 2022-12-30. 5Y: 2012-12-31 (below) |

**The 10Y blocks of 2022-2023 are real.** After several quarterly rolls the 10Y basis is 100-270 bps
below zero for some days. Bloomberg's CTD is then an old 7-year note, until the next one is issued
and becomes the CTD. For example, 912828YS gave a basis of about -220 bps from 2022-09-22 until
91282CFL replaced it on 2022-09-29. There are 38 such days, and the authors' rule removes 15 of them. The prices
are good: the contract traded on every day (5 to 978 contracts), `FUT_PX` and `PX_LAST` agree, and the bond
price is within 0.25 points of CRSP's. When a block ends, the bond changes but the distance between
the two contracts does not. A likely reason is that the futures price already reflects the next 7-year note,
which is not issued yet but can be delivered. So these values need not be a profit that somebody missed. They are
the basis by the definition of the paper.

**Days that we keep, but do not trust fully:**

- 2Y, August 31, 2018 (-20 bps). Bloomberg's bond is 19 bps worse than the one of the day before and the day after.
  That is more than usual for the 2Y, but within the noise of the other tenors.
- 2Y, December 30, 2022 (-85 bps). The new bond is the cheapest with delivery on the last day, which is how
  Bloomberg chooses. With early delivery the old bond is about 60 bps better. Our method takes the bond
  from Bloomberg, so it can miss this. The same happens in the 2Y and 5Y in parts of 2023, mostly by 25-50 bps, and
  by 60-120 bps in the 2Y at the ends of March and June 2023. Our basis is then too low. To fix it we would need the
  prices of all deliverable bonds.
- 5Y to 20Y, December 31, 2012 (5Y: 35 bps, normally about 11). The basis is up in the 5Y, 10Y, 20Y, and 30Y together, more
  for longer bonds. The bond market closed early, so futures and bond prices may be of different times. We have no proof.
- Prices without a trade that do move, but not yet to the market: 30Y on June 25 to July 1 and September 23 to 25,
  2013, July 10 to 12, 2023, and April 1, 2025; 5Y on January 12 and 13, 2022. The volume filter
  will drop those without a trade.

### Known open difference: the volume filter

Siriwardane et al. drop the days on which the first-deferred contract itself
did not trade (Internet Appendix A.1.4; Bloomberg field `PX_VOLUME`). The
cached Bloomberg files do not contain that field. **Until the next Bloomberg
pull, no volume filter is applied in either series**, and the build prints a
warning. From the main series, the placeholder prices are already gone. `pull_bbg_basis_treas_sf.py` now requests the field, and the filter
switches on by itself once it is there. Its effect, measured with the
authors' own volume data, January 2010–February 2020, Bloomberg method:

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Days, no filter (current files) | 2,537 | 2,535 | 2,538 | 2,537 | 2,523 |
| Days, with filter | 2,347 | 2,388 | 2,475 | 2,492 | 1,734 |
| Days, paper's Table 1 | 2,347 | 2,388 | 2,477 | 2,494 | 1,734 |
| Mean absolute spread, no filter | 13.0 | 12.3 | 18.7 | 16.7 | 13.7 |
| Mean absolute spread, with filter | 13.2 | 12.4 | 18.6 | 16.8 | 10.5 |
| Mean absolute spread, Table 1 | 13 | 12 | 18 | 17 | 11 |

The outlier rule removes only the largest spikes of the 30Y. On 71 days of
this period the Bloomberg-method 30Y is still more than 50 bps away from its
local median, and on 65 of them the deferred contract did not trade.

In the main series, 131, 118, 44, 30, and 572 days without a trade are left in this period (2Y to 30Y). We do
not drop all days without `FUT_PX`: 17-28% of them had a trade. With the authors' volume data in place
of `PX_VOLUME`, the filter and our checks work together: the main series then has 2,347,
2,389, 2,475, 2,491, and 1,733 days in this period, and the mean absolute 30Y basis is 10.5 bps (paper: 1,734 days, 11 bps).

### Prices in the delivery-adjusted method

The bond and the futures price must be observed at the same time. Over a
holding period of 100–200 days, a gap of 0.25 points between them is worth
50–100 bps of implied repo. The CTD price is therefore Bloomberg's own,
recovered from its gross basis: $P = F \cdot CF + \text{GrossBasis}/32$. With
this price and last-day delivery, the formula reproduces
`FUT_IMPLIED_REPO_RT` with a median error of 0.0003 bps in all five tenors
(`tests/test_calc_basis_delivery_adjusted.py`). CRSP supplies the coupon rate
and the maturity date.

### March 2020

March 2020 deserves care. With Bloomberg's CTD prices the 2Y, 5Y, and 10Y
basis is positive on average that month (30, 34, and 16 bps), while the 20Y
and 30Y basis is negative on most days, as in the authors' series. CRSP prices
of the 20Y and 30Y bonds were lower on about three quarters of the days, by
about 1 point on average, and give a positive basis. Barth and Kahn (2021,
p. 51, Figures 35–36) report a rising implied repo relative to bill yields,
but for 2-, 5-, and 10-year contracts, so they do not settle the sign for the
bond contracts. We cannot tell from this data which bond price was closer to
where trades took place.

Tenor labels follow Siriwardane et al.: 2Y=TU, 5Y=FV, 10Y=TY, **20Y=US
(classic bond)**, **30Y=WN (Ultra Bond)**.

## Tests

`uv run pytest` checks four things. Tests that need the licensed data are skipped if the
files in `_data/` are missing.

- **The code** (`test_calc_basis_*.py`, `test_pipeline.py`): made-up contracts and bonds with
  known answers, from the raw files to the published ones.
- **The checks for bad data** (`test_bad_data.py`): made-up prices with known answers for each check, and the
  days in the data that we looked at one by one, both the ones that go and the ones that stay.
- **The input** (`test_inputs.py`): the right contract in each file, the calendar, the
  deliverable maturities, conversion factors by the exchange's formula, bond prices against
  CRSP, the implied repo against the net basis, and OIS against the policy rate.
- **The output** (`test_outputs.py`, `test_replication.py`): Table 1, March 2020, the timing
  option, and the authors' own series if you have it (see `data_manual/README.md`).

## Attribution and credits

The delivery-adjusted implied repo implementation is ported from the
replication project by **George Lord** ([georgelord0](https://github.com/georgelord0))
and **Max Zhalilo** ([maxz073](https://github.com/maxz073)):

- **Repository:** <https://github.com/maxz073/p10_Siriwardane_et_al_2026>
- Their project replicates the Treasury spot-futures arbitrage spread from
  the appendix of *Segmented Arbitrage* (Siriwardane, Sunderam, and
  Wallen). The paper's appendix takes the implied repo directly from
  Bloomberg; Lord and Zhalilo's contribution is to replace that field with
  an implied repo computed from first principles — the
  candidate-delivery-date maximization, the CRSP/WRDS bond-side pull, and
  the accrued-interest/intervening-coupon handling — after observing that
  Bloomberg's implied repo does not account for the optimal delivery
  decision. The unit tests for the IRR math and
  the replication test design are also theirs.

Changes made in this port: the per-row loops were vectorized; the 20Y/30Y
contract mapping was aligned to the US/WN convention used in the paper and
in this repo's data files (their repo had the two labels swapped); the OIS
interpolation accepts whichever curve points are available (they used the
2M–9M grid); and the data layer was unified with the per-tenor Bloomberg
files used by the old method. The bond price source, the delivery calendar,
the coupon dates, and the smoothing were changed later (see the
[changelog](../CHANGELOG.md)). As with their original
repo, this implementation is research code and its correctness is not guaranteed.

The Bloomberg-method code is ported from the `basis_treas_sf` pipeline in
the ftsfr monorepo.

## References

- **Siriwardane, Emil, Adi Sunderam, and Jonathan Wallen** — "Segmented
  Arbitrage" ([NBER WP 30561](https://www.nber.org/papers/w30561), 29
  spreads; HBS WP 24-030, October 2023, and the *Journal of Finance*, 2025,
  32 spreads). Pages and Table 1 are cited from HBS WP 24-030. The Treasury
  spot-futures spread construction replicated here is from its Internet
  Appendix, section A.1.4:
  implied repo on the first-deferred contract minus maturity-matched OIS,
  for the 2Y/5Y/10Y/20Y/30Y contracts.
- **Fleckenstein, Matthias, and Francis A. Longstaff (2020)** — "Renting
  Balance Sheet Space: Intermediary Balance Sheet Rental Costs and the
  Valuation of Derivatives," *Review of Financial Studies* 33(11),
  5051–5091 ([article](https://academic.oup.com/rfs/article-abstract/33/11/5051/5807620);
  [NBER WP 24224](https://www.nber.org/papers/w24224)). Documents the
  futures-cash funding basis and links it to intermediary balance-sheet
  costs; abstracts from the timing option (p. 5061, fn. 11).
- **Barth, Daniel, and R. Jay Kahn (2021)** — "Hedge Funds and the Treasury
  Cash-Futures Disconnect,"
  [OFR Working Paper 21-01](https://www.financialresearch.gov/working-papers/files/OFRwp-21-01-hedge-funds-and-the-treasury-cash-futures-disconnect.pdf).
  Documents the rise of the hedge-fund basis trade and its repo funding.
- **Glicoes, Jonathan, Benjamin Iorio, Phillip Monin, and Lubomir Petrasek
  (2024)** — ["Quantifying Treasury Cash-Futures Basis
  Trades"](https://www.federalreserve.gov/econres/notes/feds-notes/quantifying-treasury-cash-futures-basis-trades-20240308.html),
  FEDS Notes. Chooses first or last delivery date by comparing the marginal
  financing cost with the carry.
- **Schrimpf, Andreas, Hyun Song Shin, and Vladyslav Sushko (2020)** —
  ["Leverage and margin spirals in fixed income markets during the Covid-19
  crisis"](https://www.bis.org/publ/bisbull02.pdf), BIS Bulletin No. 2.
  The March 2020 basis-trade unwind.
- **Burghardt, Galen, and Terry Belton** — *The Treasury Bond Basis*
  (McGraw-Hill). The standard reference for basis mechanics, carry, implied
  repo, and the short's delivery options. (Choudhry's
  [*The Futures Bond Basis*](http://www.yieldcurve.com/mktresearch/files/futuresbondbasis_part1.pdf)
  reproduces the key formulas, including the intervening-coupon IRR used
  here.)
- **CME Group** — [The Treasury futures delivery
  process](https://www.cmegroup.com/education/courses/introduction-to-treasuries/learn-about-the-treasuries-delivery-process)
  and [The Treasury Futures Delivery Process (PDF)](https://www.cmegroup.com/trading/interest-rates/files/us-treasury-futures-delivery-process.pdf).
  Deliveries can occur on any business day of the contract month. The last
  delivery day is the last business day of the month for TY/US/WN and the
  *third business day of the following month* for TU/FV. This pipeline uses
  these days, with one inference from the data: Bloomberg's implied repo
  uses the later day for FV only from the June 2006 contract on.

  Three calendar rules are inferred from Bloomberg's implied repo, not taken
  from an official calendar: Good Friday is not a settlement day; a Good
  Friday in the first week of April counts as a delivery day (seen in three
  contracts: March 2010, 2015, 2021); and the Friday before a Saturday New
  Year's Day is open. Bloomberg's December 2004 contract does not follow the
  last rule, which leaves an error above 0.5 bps on 64 days in the 5Y, 10Y,
  and 20Y.
