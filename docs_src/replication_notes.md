# Replication notes: Treasury cash-futures basis

The method in detail, comparisons with the papers, and limits of the data. For how to get the data, see the
[README](../README.md).

**The main series** is `ftsfr_treasury_sf_basis`, the same as the column `basis` of `treasury_sf_basis`. All other versions are columns of
that file too. "Issued bonds only" below is the column `basis_issued_only`, and "the Bloomberg method" is `basis_bloomberg`, which follows the
paper.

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
settlement/delivery. ("Definitions and conventions" below has every term.)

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

### The short's options — why Bloomberg's basis is biased

The futures short owns several embedded options: the **quality option**
(which bond to deliver), the **timing option** (when in the delivery month
to deliver), and end-of-month/wildcard options. The first two matter
directly for the IRR. The timing option:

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
implied repo. Its cheapest-to-deliver bond (`FUT_CTD_CUSIP`) is also the cheapest one
for the last day only. For early delivery another bond can be cheaper, so bond and day
must be chosen together. The delivery-adjusted method maximizes the IRR over all bonds $b$
that can be delivered and over candidate delivery dates (first delivery day, last delivery
day, and the bond's coupon/ex-coupon dates when they fall inside the window):

$$
\text{IRR}^* = \max_{b,\ T_d \in \mathcal{D}} \text{IRR}(b, T_d).
$$

What the two choices are worth in this data, as the average increase of the implied
repo over last-day delivery of Bloomberg's bond (bps), with issued bonds only:

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Whole sample | 11.7 | 4.4 | 3.7 | 1.2 | 1.6 |
| of this, the date alone | 6.5 | 4.5 | 3.4 | 0.7 | 1.0 |
| 2004–2005 | 0.0 | 0.3 | 0.2 | 0.9 | – |
| 2006 | 33.7 | 7.2 | 9.9 | 0.2 | – |
| 2007 | 29.2 | -3.3 | 5.2 | 0.0 | – |
| 2008–2017 | 0.1 | 0.2 | 0.3 | 0.3 | 0.7 |
| 2018 | 12.6 | 0.2 | 0.3 | 0.0 | 0.0 |
| 2019 | 3.2 | 0.2 | 4.2 | 0.0 | 0.6 |
| 2020 | 0.2 | 1.8 | 0.0 | 0.2 | 0.1 |
| 2021 | 0.0 | 0.1 | 0.0 | 0.2 | 0.1 |
| 2022 | 24.6 | 18.2 | 3.6 | 0.7 | 0.1 |
| 2023 | 86.1 | 39.3 | 27.7 | 10.7 | 7.8 |
| 2024 | 53.9 | 20.4 | 22.6 | 8.7 | 8.7 |
| 2025, to May | 14.4 | 13.9 | 4.4 | 0.0 | 2.7 |

(The 5Y is negative in 2007 because Bloomberg's bond could not be delivered in one quarter; see
"The bond and the delivery day" below.)

So the options matter in years of negative carry and mostly for the shorter
tenors. The first delivery day is optimal on 28% of days for the 2Y and 7%
for the 20Y. The implied repo itself is never below that of Bloomberg's bond on
the last day (but for that quarter of the 5Y). From
August 25, 2008, when both series use the same prices (see "Where we deviate"),
the two *basis* series can still differ in either direction, by up to
10 bps downward: early delivery also shortens the OIS horizon, and when the
OIS curve is inverted the shorter rate is higher. The interpolation grids
differ slightly as well.

## Methods summary

| | Main series | Bloomberg method |
|---|---|---|
| Implied repo | Computed from futures and bond prices, maximized over bonds and delivery dates | Bloomberg `FUT_IMPLIED_REPO_RT` (last delivery day) |
| Futures price | At the time of the bond price: `FUT_PX` before August 25, 2008, `PX_LAST` from then on | `PX_LAST` |
| Contract | First-deferred generic (TU2, FV2, TY2, US2, WN2) | Same |
| Financing benchmark | OIS interpolated (linear in days) to the *optimal holding period* | OIS interpolated (piecewise linear) to contract month-end |
| Cleaning | Days without a trade in the contract go, then days with bad input data. Large values with good data stay; no smoothing | The authors' outlier rule, then days without a trade; no filling of missing days |
| Bonds | All that can be delivered, also notes that will be issued before delivery if they are better by more than 25 bps | The one that Bloomberg names |
| Output | `ftsfr_treasury_sf_basis.parquet`, column `basis` of `treasury_sf_basis.parquet` | Column `basis_bloomberg` |

The Bloomberg method follows the authors' public code
([arbitrage-spreads-public](https://github.com/esiriwardane/arbitrage-spreads-public))
and equals their series within 0.2 bps on every common day. Their appendix
(A.1.4, fn. 3) uses the average of the 3- and 6-month OIS rates in the final spread,
and says that interpolation gives virtually the same results. We interpolate to the
contract's maturity. The two differ by up to 11 bps on single days and by at most
0.2 bps on average.

## Definitions and conventions

The terms of the implied repo rate, for a trade on day $t$:

| Symbol | Meaning |
|---|---|
| $F$ | Futures price of the first-deferred contract at the time of the bond price: `PX_LAST`, and `FUT_PX` before August 25, 2008 |
| $CF$ | Conversion factor by the formula of the exchange (equal to `FUT_CNVS_FACTOR` for Bloomberg's bond) |
| $P$ | Clean price. Bloomberg's bond: `PX_LAST` times $CF$, plus `FUT_CTD_GROSS_BASIS`/32. The others: CRSP mid price, moved in yield by the gap between Bloomberg and CRSP for Bloomberg's bond |
| $A_b$, $A_e$ | Accrued interest on the settlement day and on the delivery day, Act/Act: half the coupon rate times the share of the coupon period that has passed |
| $I_c$ | Coupons paid after settlement and by the delivery day, half the coupon rate each |
| $d_1$, $d_2$ | Days from settlement to delivery, and from the coupon to delivery, over 360 |

- **Settlement** is one business day after the trade.
- **Delivery days.** The first is the first business day of the delivery month. The last is the last business day of the month for TY, US and WN, and the
  third business day of the next month for TU and FV (for FV from the June 2006 contract on). Two more days are tried if they fall between them: the coupon
  date of the bond and the weekday before it.
- **Coupon dates** step back from the maturity date in half-years, because CRSP does not give them. A bond that matures at a month-end pays at month-ends. A
  coupon is dated on its nominal day, also on a weekend.
- **OIS.** Main series: linear in days between the rates of the day, at the days from settlement to delivery. The file on hand has 1, 2, 3, 6 and 12
  months. The pull script also asks for 4, 5 and 9 months, and the code uses them if they are there. Bloomberg method: linear between the 1-week, 1-, 3-, 6- and 12-month rates, at the days from the trade to the end of the delivery month.
- **The authors' outlier rule** (`basis_bloomberg` only). A value is dropped if its distance from the median of the other values within 45 days before and after is at least 10
  times the average distance of those values from their own medians.
- **Not included:** the value of changing the bond later, the end-of-month and wildcard options, and unscheduled market closings in the calendar.

| Series | Contract | Bonds that can be delivered |
|---|---|---|
| 2Y | TU (2-year note) | 1 year 9 months to 2 years |
| 5Y | FV (5-year note) | 4 years 2 months to 5 years 3 months |
| 10Y | TY (10-year note) | 6.5 to 10 years, and below 8 years from the June 2023 contract on |
| 20Y | US (classic bond) | At least 15 years, and below 25 years from the March 2011 contract on |
| 30Y | WN (Ultra Bond) | At least 25 years |

## Comparison with Table 1 of the paper

Absolute basis in basis points, January 2010 to February 2020. The first rows show how close we get to the paper with its
own method; "our series" is the main one. With issued bonds only it is the same but for the 10Y (mean 18.8, median 15.0) and the largest value of the 2Y (57.7). The days are those on which the contract traded (see "The volume filter" below).

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Days, paper | 2,347 | 2,388 | 2,477 | 2,494 | 1,734 |
| Days, Bloomberg method | 2,348 | 2,388 | 2,475 | 2,492 | 1,734 |
| Days, our series | 2,348 | 2,389 | 2,475 | 2,491 | 1,734 |
| Mean, paper | 13 | 12 | 18 | 17 | 11 |
| Mean, Bloomberg method | 13.2 | 12.4 | 18.6 | 16.8 | 10.5 |
| Mean, our series | 14.1 | 12.6 | 18.2 | 16.6 | 10.6 |
| Median, paper | 12 | 9 | 15 | 13 | 9 |
| Median, Bloomberg method | 11.8 | 9.0 | 14.8 | 12.5 | 8.2 |
| Median, our series | 12.3 | 9.3 | 14.6 | 12.4 | 8.3 |
| Standard deviation, paper | 9 | 11 | 15 | 14 | 10 |
| Standard deviation, Bloomberg method | 9.0 | 10.6 | 15.1 | 14.2 | 9.8 |
| Largest, paper | 62 | 58 | 113 | 79 | 180 |
| Largest, Bloomberg method | 58.5 | 54.2 | 113.5 | 79.2 | 179.5 |
| Largest, our series | 80.3 | 53.9 | 113.5 | 79.2 | 179.6 |

`src/compare_to_papers.py` writes the full table, with the AR(1) coefficients, to
`_output/table_1.csv`.

## Where we deviate, and why

The Bloomberg method (`basis_bloomberg`) follows the authors and shows that we can get
close to their numbers. The main series (`ftsfr_treasury_sf_basis`) uses the method that we think
is most correct. It differs only where the data show that our choice is better:

| | The authors | Our main series | Why ours is more correct |
|---|---|---|---|
| Delivery date | The last one | The best one for the short | The short chooses the date. When carry is negative, the last day is not the best (see above) |
| Bond | Bloomberg's, the cheapest for the last date | The best one together with the date | The short chooses the bond too. In the delivery month the futures price meets the price of our bond, not of Bloomberg's (see below) |
| Notes that are not issued yet | Not used | Used if better than all issued bonds by more than 25 bps | The futures price already reflects them. Without them the basis jumps by up to 265 bps on the issue day, although nothing happens in the market (see "Notes that are not issued yet") |
| Futures price before August 25, 2008 | `PX_LAST` | `FUT_PX` | `PX_LAST` is from another time of the day than the bond price |
| Unusual values | Dropped if far from the values of the 45 days before and after | Dropped only if an input is wrong | A large value can be real, and a wrong price can give a normal value. The authors' rule removes real days and misses wrong ones |

Both leave out the days on which the contract did not trade.

What each choice does to the mean absolute basis (bps), one after the other:

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| **June 23, 2004 to May 2025** | | | | | |
| The authors' method | 36.8 | 26.6 | 36.7 | 29.3 | 32.1 |
| with the best delivery date | 30.7 | 24.3 | 35.1 | 28.6 | 31.4 |
| and `FUT_PX` before August 25, 2008 | 30.5 | 24.0 | 34.9 | 27.7 | 31.4 |
| and the best bond | 27.2 | 23.7 | 34.9 | 27.4 | 31.4 |
| and our checks for bad data (= issued bonds only) | 27.1 | 23.5 | 35.2 | 27.3 | 30.9 |
| and the notes that are not issued yet (= main series) | 20.7 | 23.5 | 33.7 | 27.3 | 30.9 |
| **January 2010 to February 2020** | | | | | |
| The authors' method | 13.2 | 12.4 | 18.6 | 16.8 | 10.5 |
| with the best delivery date | 13.9 | 12.5 | 18.7 | 16.7 | 10.6 |
| and `FUT_PX` (no effect in these years) | 13.9 | 12.5 | 18.7 | 16.7 | 10.6 |
| and the best bond | 14.1 | 12.6 | 18.8 | 16.6 | 10.7 |
| and our checks for bad data (= issued bonds only) | 14.1 | 12.6 | 18.8 | 16.6 | 10.6 |
| and the notes that are not issued yet (= main series) | 14.1 | 12.6 | 18.2 | 16.6 | 10.6 |
| Paper, Table 1 | 13 | 12 | 18 | 17 | 11 |

How close is our series to the authors' own, on common days? The median distance is 0.05 to 0.11 bps in
the period of Table 1, and the correlation is 0.94 (2Y), 0.995 (5Y), 0.93 (10Y), 0.999 (20Y), and 0.985 (30Y). With issued bonds only the 10Y has 0.997.
From 2022 to September 2023, where their series ends, the 2Y, 5Y, and 10Y have no correlation with theirs any more (-0.1, 0.0, and -0.1): the median distance is 70,
36, and 25 bps. In the 2Y and 5Y this is the effect of the two options. In the 10Y it is that of the unissued notes on 52 days (0.91 without them).
This is the reason to look at the evidence below.

### The bond and the delivery day

In 2023 the 2Y basis was -44 bps in the median with Bloomberg's bond, while the 5Y and 10Y were 9 bps above
zero. The reason was the bond. With yields below 6% and negative carry, an old note with a low coupon is the
cheapest on the first delivery day, and Bloomberg names the cheapest one for the last day. For example, on
August 15, 2024 the note 91282CCZ gave 532 bps for the first delivery day of the December contract, and
Bloomberg's 91282CHY 495. For the last day it was 425 against 486.

**The proof is in the delivery month.** On its first days, the bond that will be delivered must cost what the
futures contract pays for it. This is a test on prices that we do not use for the series (front contract instead of the deferred
one). Average price minus futures price times conversion factor, in points, on the first four days of the delivery month, 2Y:

| | Mar 23 | Jun 23 | Sep 23 | Dec 23 | Mar 24 | Jun 24 | Sep 24 | Dec 24 | Mar 25 |
|---|---|---|---|---|---|---|---|---|---|
| Our cheapest bond | -0.01 | -0.01 | -0.02 | -0.02 | -0.01 | 0.04 | -0.02 | 0.00 | 0.00 |
| Bloomberg's bond | 0.10 | 0.13 | 0.20 | 0.21 | 0.20 | 0.18 | 0.12 | 0.16 | 0.13 |

In the 5Y and 10Y both are the same bond on almost all days and it converges too (within 0.05 points).

| Median basis (bps) | 2Y, Bloomberg's bond | 2Y, best bond | 5Y | 10Y |
|---|---|---|---|---|
| 2022 | -17.9 | -17.1 | -6.3 | -11.6 |
| 2023 | -43.6 | 4.6 | 9.3 | 10.6 |
| 2024 | -31.5 | 9.9 | 12.9 | 13.8 |
| 2025, to May | -10.1 | 9.0 | 10.3 | 4.7 |

In the other tenors, and in the 2Y until 2022, another bond is better on 4 to 8% of the days, mostly by a few bps.

**Which bonds can be delivered** (`src/deliverable_bonds.py`): the rules of the exchange on the remaining term
and the term at issue, and its formula for the conversion factors. On every day with a CRSP price of Bloomberg's
bond, that bond is in our basket and the factors are equal to all four digits, with one exception. For the 5Y
contract of June 2007 Bloomberg names 912828FN (due July 31, 2011). The contract asks for four years and two
months from June 1, 2007, which is August 1, 2011. In June 2007 the futures price met the price of the next note
(0.00 points on average) and FN was 0.08 points below it, which would have been a sure gain. So we do not use
FN. This lowers the 5Y basis in the first quarter of 2007 by up to 92 bps; it is now about -17 bps in March.

Old 7- and 10-year notes that the Treasury sold again as 2-, 3-, or 5-year notes count from that day on. CRSP
does not say so, but the amount outstanding grows by 85 to 180% then. This finds exactly the 12 notes in the
auction results of TreasuryDirect.

**The prices.** Bloomberg gives the price of its own bond only, at the time of the futures price. For the others
we take the CRSP price and move its yield by the gap between Bloomberg and CRSP for Bloomberg's bond on that day
(median below 1 bp). So CRSP only says how much the bonds differ from each other. A wrong CRSP price could now
win the search for the best bond. Without a check this happens: on March 21, 2022 the 30Y basis would rise by
887 bps, because CRSP has Bloomberg's bond 10 bps of yield too expensive on that day. So another bond counts
only if its CRSP yield has not moved suddenly against Bloomberg's bond: by no more than what 40 bps of implied
repo are worth, compared with the median of the five days before. A bond that fails is left out on that day
only, and the others stay; Bloomberg's bond is always there with Bloomberg's price. The check removes 0.6% (2Y),
2% (5Y), 7% (30Y), 11% (10Y), and 28% (20Y) of the bonds and days. Many of these moves are real (bonds of very
different maturity), so sometimes we miss a better bond, and the basis is then a bit too low. With a limit of 25
or 60 bps instead, the implied repo changes on at most 17 days in any tenor.

We looked at every day on which the best bond adds more than 50 bps. Outside the 2Y since December 2022 there
are 4 such days, and all are real: 2Y on September 30, 2022, 5Y on March 22, 2023 and on February 28, 2008, and
30Y on May 10, 2019. On the last two Bloomberg names a bond for a single day that is 380 and 150 bps worse than
the one before and after. In the 2Y since December 2022 the gains come in long blocks with the same bond.

What remains: a single wrong price below the limit. On 29 days in all tenors together another bond is better by
more than 15 bps for just one day. We cannot tell whether these are real.

**A second route without Bloomberg's bond fields.** The column `basis_crsp_only` uses our basket, plain CRSP
prices, and the futures price. It starts in December 2001; Bloomberg's bond fields start in 2004.

| Against issued bonds only (bps) | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Median distance, 2004 to August 22, 2008 | 2.1 | 2.0 | 3.0 | 2.7 | – |
| Median distance, from August 25, 2008 | 4.4 | 8.5 | 12.5 | 23.3 | 34.8 |
| 95% of the distances are below, from August 25, 2008 | 20 | 41 | 53 | 101 | 143 |
| Median difference (this one is higher), from August 25, 2008 | 3.2 | 2.7 | 2.6 | 7.7 | 3.9 |
| Median daily change, this series | 4.4 | 11.8 | 17.6 | 32.7 | 50.9 |
| Median daily change, issued bonds only | 2.4 | 2.3 | 3.3 | 4.3 | 4.8 |
| Days before the others start | 211 | 434 | 497 | 515 | – |

So it confirms the level of our series, also the 2Y of 2023 and 2024 (median 14 and 19 bps), but single
days are noise from August 2008 on: PX_LAST and CRSP are of different times of the day. It has no check of the
CRSP prices, because without Bloomberg's bond there is nothing to compare with that does not also remove real
days.

### The futures price before August 25, 2008

Bloomberg computes the implied repo with `PX_LAST`. Until August 22, 2008 it combines that price
with a bond price of another time of the day, so the basis has the market's move between the two
times in it. The evidence:

- The gap between Bloomberg's and CRSP's bond price does not react to the gap between
  `PX_LAST` and `FUT_PX` until August 22, 2008 (slope 0.00 to 0.01 in the 5Y, 10Y, and
  20Y, on about 1,000 days each). In the four weeks from August 25 it moves nearly one for one. The change
  comes at the same time in all contracts.
- With `FUT_PX` the median daily change of the basis falls from 13.0 to 8.3 bps (10Y)
  and from 20.5 to 10.0 bps (20Y). The daily changes of the 10Y and 20Y
  basis had a correlation of 0.90, now 0.37: most of it was one common error.
- Example: on January 23, 2008 the two 10Y futures prices are 1.25 points apart. The basis
  was -187, +101, and -38 bps on January 22, 23, and 24. With `FUT_PX` it is -178, -142, and -164 (January 22
  is now left out by check 4 below).

The mean hardly changes. Days without `FUT_PX` are left out (328 days of the 2Y, 79 of
the 5Y, 8 of the 10Y, 2 of the 20Y). The contract traded on only 30 of the 2Y days, but on 57 of the 5Y days. From August 25, 2008 no value changes, so Table 1 is not affected. The
authors' series and our Bloomberg series still have this noise before that day.

### The volume filter

Siriwardane et al. drop the days on which the first-deferred contract itself did not trade (Internet Appendix
A.1.4). Both of our series now do the same. Bloomberg's files on hand do not have the volume of the single contract, so
it comes from WRDS (`src/pull_wrds_treasury_futures.py`). Without that file, the code uses Bloomberg's field `PX_VOLUME` if it was pulled.

The filter finds the authors' days. Of the 20,334 days in their series, ours has all but 4, and 17 more, 10 of them
5Y days in 2005 and 2006 on which WRDS has a volume and their data do not:

| Days, January 2010 to February 2020 | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Paper's Table 1 | 2,347 | 2,388 | 2,477 | 2,494 | 1,734 |
| The authors' public series | 2,347 | 2,388 | 2,475 | 2,492 | 1,734 |
| Bloomberg method, with the filter | 2,348 | 2,388 | 2,475 | 2,492 | 1,734 |
| Bloomberg method, without | 2,537 | 2,535 | 2,538 | 2,537 | 2,523 |
| Mean absolute basis, with the filter (bps) | 13.2 | 12.4 | 18.6 | 16.8 | 10.5 |
| Mean absolute basis, without (bps) | 13.0 | 12.3 | 18.7 | 16.7 | 13.7 |

**A missing volume is not a zero.** WRDS writes 0 on days without a trade. It has no value, or a wrong one, in these cases:

- A contract has no row yet (2Y, 63 days in 2004 and 2005): it was not traded yet. The day goes.
- A single day has no row, although the contract is there before and after (2Y, October 2, 2012): not known. The day stays.
- The volume is 0, but open interest rose on that day, which needs a trade (7 days of the 2Y from January 28 to February 6, 2008,
  and 3 others), or all contracts of the tenor have a volume of 0 although there is open interest (June 6, 2011 in the 30Y, when 40,000
  contracts traded by the authors' data, and April 17, 2014 in the 20Y): not known. The day stays.

**The WRDS prices are Bloomberg's.** The settlement price equals `PX_LAST` on 99.7% of the days or more, for the front and the deferred contract,
and on 96% in the 20Y. On 411 of the 422 days on which they differ, the WRDS price is not a multiple of the tick, so it cannot be
a settlement price; Bloomberg's always is one. Most of these days are in the 20Y in 2008 and 2009, with tiny differences. On 12 days the two are more than 1/32 of a point apart.
On 9 of these WRDS is wrong by the same test. The other three do not touch our series, so **no price was corrected**:

| Day | Contract | Bloomberg | What we found |
|---|---|---|---|
| February 6, 2008 | 5Y, deferred | 0.06 too high | The distance to the front contract is that of the days before and after with the WRDS price only. The main series uses `FUT_PX` on this day |
| March 28, 2005 | 10Y, front | 0.08 too low | The same. WRDS has the price of `FUT_PX`, which we use |
| June 28, 2019 | 5Y, front | 0.13 higher | Last day of an expiring contract, which no series uses |

### Bad data in the main series

After the volume filter, four checks look at the inputs of a day, never at the size of its basis
(`find_days_to_leave_out` in `src/calc_basis_delivery_adjusted.py`). `basis_days_left_out.parquet` lists the
days with the first reason that holds. An input error counts if it moves the implied repo by more than 40 bps. We
chose 40 because 99% of the normal daily changes of the distance between the two contracts are
smaller, in every tenor (19, 18, 21, 37, and 39 bps). With 30 or 50 bps instead, no mean in the period
of Table 1 changes by more than 0.05 bps.

| Days left out, whole sample | 2Y | 5Y | 10Y | 20Y | 30Y | Known on the day? |
|---|---|---|---|---|---|---|
| No trade | 439 | 339 | 109 | 88 | 1,185 | Yes |
| 1. Bond market closed | 0 | 1 | 1 | 1 | 0 | Yes |
| 2. Placeholder, a copy of the front contract's price | 2 | 0 | 2 | 1 | 2 | Yes |
| 3. First price, corrected by the next one | 2 | 0 | 0 | 3 | 6 | No, on the day of the correction |
| 4. `FUT_PX` of another time than the bond price | 4 | 33 | 12 | 25 | 0 | Yes |

**1. Bond market closed.** June 11, 2004, the funeral of President Reagan. CRSP has no price and Bloomberg repeats old ones.

**2. Placeholder.** After a roll, Bloomberg often has no market price of the new deferred
contract. It shows the price of the front contract, or keeps a fixed distance from it, for days. The volume filter removes
almost all of these days. An example is June 22 to July 5, 2023, with a 30Y basis of -350 to -400 bps. But on July 6 and 7, two contracts and one
contract traded, at 0.5 to 1 points above the closing price, and the closing price still was the copy. We drop a day if the price has been exactly that of
the front contract since the roll. On 5 of the 7 days the basis is 30 to 310 bps away from the days around it. On two (2Y, July 14, 2020 and
20Y, December 20, 2024) it is not unusual, so the price may be right.

Until we had the volume, a fixed distance without a value in `FUT_PX` was a reason too. That removed 26 days on which the
contract had traded. The 19 with a distance other than zero are back.

**3. First price, corrected by the next one.** The distance to the front contract jumps by more than 40 bps
right after the first price(s), and at least half of the jump goes into the basis. For example, on
September 22, 2021 the 20Y contract (10 trades) was 0.6 points below the front contract, and 1.5 points on each of
the next three days. The basis was 92 bps on that day, -19 the day before, and -8 the day after.

**4. `FUT_PX` of another time.** Before August 25, 2008 `FUT_PX` is the last trade, and a thin contract may have
traded last at another time than the front contract. From `FUT_PX` to `PX_LAST` both should move alike.
Where they do not, the mismatch goes into the basis nearly one for one (median 0.8 to 1.0 by tenor).
After the fifth business day of its delivery month, the front contract is hardly traded and the mismatch says
nothing about ours, so we do not check then.

### The days that the authors' rule drops

Until December 28, 2026 the main series used the authors' rule too. It dropped 48 days (5, 7, 18, 4, and
14 by tenor). We looked at the inputs of each one:

| | Days | Evidence |
|---|---|---|
| Still out: no trade | 20 | 2Y: 2013-01-02, 2018-04-02. 5Y: 2011-04-01, 2012-04-02, 2018-01-02, 2018-04-02. 10Y: 2013-12-20. 20Y: 2014-03-21. 30Y: 12 days after rolls in 2012, 2013, 2014, 2017, and 2020 |
| Still out: copy of the front contract's price | 2 | 10Y: 2020-09-22, 23 |
| Still out: first price corrected | 3 | 20Y: 2014-03-24, 2021-09-22. 30Y: 2024-12-20 |
| Still out: `FUT_PX` of another time | 2 | 5Y: 2005-03-22. 20Y: 2006-07-03 |
| Back in, with another bond | 4 | Bloomberg named a bond that was not the cheapest. 5Y: 2008-02-28. 30Y: 2019-05-10. 2Y: 2018-08-31, 2022-12-30 |
| Back in: real | 16 | 15 days of the 10Y blocks of 2022-2023 (below). 2Y: 2005-03-31, when a new 2-year note became the cheapest bond; it gives the same implied repo on the next days |
| Back in: not clear | 1 | 5Y: 2012-12-31 (below) |

**The 10Y blocks of 2022-2023 are real.** After several quarterly rolls the 10Y basis with issued bonds only is 100-270 bps
below zero for some days. Bloomberg's CTD is then an old 7-year note, until the next one is issued
and becomes the CTD. For example, 912828YS gave a basis of about -220 bps from 2022-09-22 until
91282CFL replaced it on 2022-09-29. On 52 days of these two years an unissued note would be better by more than 25 bps
(220 days of the 10Y in the whole sample, and 365 of the 2Y; see "Notes that are not issued yet"). The authors' rule removes
15 of them. The prices
are good: the contract traded on every day (5 to 978 contracts), `FUT_PX` and `PX_LAST` agree, and the bond
price is within 0.25 points of CRSP's. When a block ends, the bond changes but the distance between
the two contracts does not. The reason is that the futures price already reflects the next 7-year note,
which is not issued yet but can be delivered: with that note in the basket the blocks are gone from the main series. So these
values are not a profit that somebody missed. They are the basis by the definition of the paper.

**Days that we keep, but do not trust fully:** 5Y and 20Y, December 31, 2012 (35 and 55 bps, normally about 12 and 16). The basis is up in both
together, more for the longer bond. The bond market closed early, so futures and bond prices may be of different times. We have no proof.
And 30Y, June 26, 2013 (180 bps): one of the first prices after a roll.

### Prices in the delivery-adjusted method

The bond and the futures price must be observed at the same time. Over a
holding period of 100–200 days, a gap of 0.25 points between them is worth
50–100 bps of implied repo. The price of Bloomberg's bond is therefore Bloomberg's own,
recovered from its gross basis: $P = F \cdot CF + \text{GrossBasis}/32$. With
this price and last-day delivery, the formula reproduces
`FUT_IMPLIED_REPO_RT` with a median error of 0.0003 bps in all five tenors
(`tests/test_calc_basis_delivery_adjusted.py`). CRSP supplies the terms of all bonds
and the price differences between them (see "The bond and the delivery day").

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

## Several ways to calculate the basis

There is no single market convention. `treasury_sf_basis.parquet`
(`src/calc_basis_versions.py`) has the common ones side by side, one row per day and tenor. All spreads are
implied repo minus OIS to the delivery day, in bps.

| Column | What it is | Good for | Weakness |
|---|---|---|---|
| **`basis`** | **The main series**: the best bond and delivery day, first-deferred contract. The next scheduled 2-, 5-, 7- and 10-year notes are in the basket too | The level of the basis, without jumps on issue days | On days with such a note it is an estimate, a little too high in the 10Y. Nobody can buy the note yet |
| `basis_issued_only` | The same with issued bonds only | What an arbitrageur could buy and lock in on that day | Too low while the futures price already reflects a note that is not issued yet |
| `basis_bloomberg` | Bloomberg's implied repo, the authors' cleaning | Comparing with the paper | Fixed bond and delivery on the last day: too low when carry is negative |
| `basis_crsp_only` | Like issued bonds only, with CRSP bond prices and no bond field of Bloomberg | A second opinion on averages, and two more years of history | Noisy: from August 25, 2008 the bond and the futures price are of different times of the day |
| `basis_front_contract` | The best issued bond and day of the nearest contract until 5 business days before its delivery month, then of the next one | The contract that most people trade | Noisy near the roll: with 10 days left, 0.01 points are about 35 bps. Every contract change is a break |
| `net_basis_32nds` | The same trade in points: price - futures price x factor - carry at OIS, in 32nds | What traders quote; its change is the profit of the position | Not comparable over time or tenors: the same rate is worth more with more days left |

**Why `basis` is the main series.** We want to measure how far futures and bonds are apart. If the futures price already reflects a note that will be
issued before delivery, a comparison with issued bonds only measures the difference between two bonds and not that. The evidence is in the next
section. For a strategy that must be tradable on each day, take `basis_issued_only`. The two are equal on 97% of the days.

Who uses what:

| Source | Contract | Bond and delivery day | Financing rate | Options |
|---|---|---|---|---|
| Siriwardane, Sunderam, and Wallen | First-deferred | Bloomberg's, last day | OIS | No |
| [Fleckenstein and Longstaff (2020)](https://academic.oup.com/rfs/article-abstract/33/11/5051/5807620) | 5Y | Highest implied repo, end of the contract | Term repo of 5-year notes | Adds back a small value for the choice of the bond, not of the day |
| [Barth and Kahn (2021)](https://www.financialresearch.gov/working-papers/files/OFRwp-21-01-hedge-funds-and-the-treasury-cash-futures-disconnect.pdf) | Several, by days to delivery | Cheapest of the bonds "available to traders" that day, first day | Treasury bills | No |
| [FEDS Note, March 2024](https://www.federalreserve.gov/econres/notes/feds-notes/quantifying-treasury-cash-futures-basis-trades-20240308.html) | The one with the highest open interest | Cheapest to deliver, first or last day by the sign of the carry | Dealer quotes of term repo for that bond | Adds back a value for the choice of the bond and of the day |
| [Treasury Borrowing Advisory Committee, November 2026](https://home.treasury.gov/system/files/221/TBACCharge2Q42026.pdf) (p. 14) | Not stated | Cheapest to deliver | OIS for the implied repo, term repo for the net basis | Not included: "Recent spikes in US and WN net basis reflect embedded optionality" |

We opened all of these. Only Barth and Kahn say what they do with a note that is not issued yet: they leave it out, and note
that a new one can become the cheapest.

That committee reports an implied repo of roughly 0 to 15 bps above OIS in the 2Y, 5Y, and 10Y contracts over the two
years to September 2026 (from Morgan Stanley). Our data end in May 2025. The medians for 2024 and 2025 are 5 to 14 bps in `basis`, 4 to 13 in `basis_issued_only`,
-2 to 7 in `basis_front_contract`, and -34 to 4 in `basis_bloomberg`.

### Notes that are not issued yet

The Treasury sells 2-, 5- and 7-year notes every month and 10-year notes every quarter. If such a note will be the
cheapest one to deliver, the futures price reflects it months before its issue day. Issued bonds then look too dear,
and the basis too low. On the issue day the basis jumps, by up to 265 bps (10Y, December 29, 2023), although the
distance to the price of the nearer contract hardly moves (from -0.66 to -0.73 points on that day).

The main series adds these notes to the basket:

- **Which ones:** the pattern of the notes issued so far goes on (`upcoming_notes`). From June 2009 on, all 7-year
  notes and 95% of the 2-year notes that this expects came. In the other months the Treasury sold an old note once more.
- **Yield:** on a straight line between that day's last 2-, 3-, 5-, 7-, and 10-year notes, moved by the gap between
  Bloomberg and CRSP as for all other bonds. CRSP has some quotes from the days between auction and issue, which we do not
  use. Against them the median error is below 0.5 bps, and the standard deviation is 1.7 bps for the 2-year and 0.6 bps for
  the 7-year note. Both are worth about 8 bps of implied repo. For a note that is months away there is nothing to compare with.
- **Coupon:** that yield, rounded down to 1/8.
- **Nothing comes from a later day,** not even the issue date. A test takes all later prices, coupons, and issues
  away and gets the same value.
- **Only a clear gain counts:** more than 25 bps above the best issued bond. If not, the value is that of the issued bond.
- **Not in the 20Y and 30Y.** A new bond has a long maturity and is not the cheapest there. A test version changed only two days
  of the 20Y, in April 2024, and both were false.

**The evidence.** If it is right, the basis must not jump when the note is issued. And it should be close to the basis of
the nearer contract, which has another basket and does not wait for that note:

| | 2Y | 10Y |
|---|---|---|
| Days on which a new note becomes the cheapest | 17 | 51 |
| Median size of the jump then, issued bonds only (bps) | 40.3 | 18.1 |
| Median size of the jump then, with the unissued note | 8.9 | 7.1 |
| Largest jump, issued bonds only | 186 | 265 |
| Largest jump, with the unissued note | 40 | 38 |
| Days with an unissued note, nearer contract still the front one | 108 | 210 |
| Median basis on these days, issued bonds only | -117.6 | -35.3 |
| Median basis on these days, with the unissued note | -43.8 | 17.8 |
| Median basis on these days, nearer contract | -27.8 | 5.6 |

**The 2Y before 2006 rests on this.** In 2004 and 2005 an unissued 2-year note is the best choice on 97% of the days.
The median basis is -152 and -142 bps with issued notes only, and -44 and -45 bps with the unissued one. So the
deep 2Y basis of these two years in `basis_issued_only` is not a mispricing that anybody could trade. In 2006 it is 44% of the days, in
2008 8%, and in all other years 1% or less. In the 10Y it is 4 to 19% of the days in 2014, 2015, 2018, 2019, and 2022 to 2024.
The 5Y never needs one.

**The limit of 25 bps was chosen with this data.** The best of several estimates is too high on average: when a note
that was used is issued, the 10Y basis falls by 10 bps in the median (it rises by 5 bps in the 2Y). A limit keeps small gains out, which are mostly this error. It
hardly matters for averages, but it does for the number of days, and for the 10Y median in 2015, 2018, 2024, and 2025 (up to 9 bps):

| Limit (bps) | None | 15 | **25** | 40 | Issued only |
|---|---|---|---|---|---|
| Days with an unissued note, 2Y | 699 | 427 | **365** | 328 | 0 |
| Days with an unissued note, 10Y | 878 | 429 | **220** | 100 | 0 |
| Mean absolute basis, 2Y (bps) | 20.7 | 20.8 | **20.9** | 21.2 | 28.1 |
| Mean absolute basis, 10Y (bps) | 35.0 | 34.8 | **34.7** | 34.8 | 36.2 |
| Median basis 2025, 10Y (bps) | 13.5 | 8.3 | **4.7** | 4.4 | 4.4 |
| Median size of the jump at a new issue, 2Y (bps) | 7.2 | 7.7 | **8.9** | 9.9 | 40.3 |
| Median size of the jump at a new issue, 10Y (bps) | 8.4 | 8.0 | **7.1** | 8.6 | 18.1 |
| Daily moves of more than 50 bps, 2Y | 15 | 15 | **19** | 24 | 20 |
| Daily moves of more than 50 bps, 10Y | 21 | 21 | **21** | 24 | 32 |

The limit also makes the series switch: 19 of the 220 days in the 10Y and 4 of the 365 in the 2Y stand alone, just above it.

**Days that we do not trust:** these 4 days of the 2Y (May 28 and 29, 2019, June 2 and 28, 2022). The value is 25 to 58 bps above the days around
it, most likely an error of the yields on that day: on May 29, 2019 it is 80 bps, the largest of the 2Y from 2010 to February 2020. The check for sudden
yield moves that all other bonds must pass would not find them (the moves are worth 5 to 26 bps, and its limit is 40). We also tried the median gain of the last three
days instead of the gain of the day. It leaves out June 2022 but not May 29, 2019, changes 15 days of the 2Y and 55 of the 10Y, and no yearly median by
more than 1.2 bps. So we keep the simpler rule.

`ctd_cusip` is empty on days with an unissued note, because nobody knew the CUSIP.

### The front contract and the net basis

The roll is by the calendar: 5 business days before the first delivery day, without holidays. We tested the market's own roll against it, with the
data from WRDS: the contract with the highest open interest or the highest volume of the day.

| | 2Y | 5Y | 10Y | 20Y | 30Y |
|---|---|---|---|---|---|
| Days on which the calendar has the contract with the highest open interest | 97.6% | 97.8% | 97.6% | 97.6% | 98.6% |
| Business days from the change of the highest open interest to the first delivery day, median | 4 | 4 | 4 | 4 | 4 |
| The same for the highest volume | 2 | 2 | 1 | 1 | 2 |
| Mean daily change of the basis (bps), calendar | 6.9 | 6.6 | 9.1 | 10.6 | 12.1 |
| Mean daily change of the basis (bps), highest open interest | 7.5 | 7.1 | 9.7 | 11.0 | 12.4 |
| Mean daily change of the basis (bps), highest volume | 8.2 | 7.6 | 10.8 | 11.5 | 13.5 |

We keep the calendar. It rolls a day before the open interest, the medians of the two series differ by less than 0.5 bps, and it is calmer
in every tenor. It is also known in advance, while open interest is published the next morning, and in the 2Y it
goes back and forth on 36 days. A day without a price of the front
contract stays empty and does not take the next contract. Two bond holidays with open futures are left out (October 10 and November 11,
2011: a new futures price and an old bond price), and June 11, 2004.

`basis_front_contract` has issued bonds only. In the last weeks of a quarter it already is the next contract, so the problem of the
unissued notes is there too, mostly in the 2Y until 2006.

The net basis is for the front contract, because it is a trader's number and traders are in that contract. The
deferred one is often not traded at all. For any contract the net basis is the spread times price and days left, with the opposite sign, so for the
deferred contract it would only repeat `basis_issued_only`. It is for the same bond and day as `basis_front_contract`, financed at OIS.

### How often the cheapest bond changes

We count changes of the best bond that last three days or more, over the life of a contract (from the day it is the
deferred one until 5 business days before its delivery month). In the 10Y there were 0.4 per contract in 2004-2008, 2.8 in 2017-2019, none in
2020-2021, 2.0 in 2022-2023, and 5.3 in 2024-2025 (six contracts), of which 1.8 were to a new note. In 2024-2025 the best bond of a day was
the final one on 43% of the days in the 10Y, 50% in the 30Y, and 74% in the 20Y; in the 2Y and 5Y it was on all days. So the choice of the bond matters
more now, and mostly for the longer contracts.

### Not built: a version adjusted for the options

The Fed's note and Fleckenstein and Longstaff also add back what the short's right to change the bond later is worth. That needs a model
of future yields. We tried one with parallel shifts of the curve, and there is nothing in our data to check it against, so it is not in the file. The 20Y
and 30Y basis, far below zero since 2022, may therefore be partly the price of this option.

## Where the inputs come from

Each input has a pull task in `dodo.py`, and nothing is read from another project.

| File in `_data/` | Task | The file behind the current data |
|---|---|---|
| `ois.parquet`, `treasury_*.parquet` | `pull_bbg` (`src/pull_bbg_basis_treas_sf.py`) | Not a new pull: the files from before December 2026, to May 30, 2025. They do not have `PX_VOLUME`, which the script now asks for |
| `crsp_treasury_notes_bonds.parquet` | `pull_wrds_crsp_treasury` (`src/pull_crsp_treasury.py`) | The query of this script, run by hand on December 29, 2026 |
| `wrds_treasury_futures.parquet` | `pull_wrds_futures` (`src/pull_wrds_treasury_futures.py`) | The same tables, pulled by hand on December 29, 2026 for all Treasury futures, then only the five contracts |

So the two WRDS scripts have not been run by `doit` yet. The authors' own series (`treasury_sf_implied_rf.dta`) is no input. It is only for the comparison
in the tests, and has no task, because we know no public address for it (see `data_manual/README.md`).

## Tests

`uv run pytest` checks seven things. Tests that need the licensed data are skipped if the
files in `_data/` are missing.

- **The code** (`test_calc_basis_*.py`, `test_pipeline.py`): made-up contracts and bonds with
  known answers, from the raw files to the published ones.
- **The checks for bad data** (`test_bad_data.py`): made-up prices with known answers for each check, and the
  days in the data that we looked at one by one, both the ones that go and the ones that stay.
- **The basket and the choice of the bond** (`test_deliverable_bonds.py`, `test_bond_choice.py`): bonds next to each limit
  of the rules, wrong CRSP prices that must not win, Bloomberg's bonds and factors, and the prices in the delivery month.
- **The main series and the other versions** (`test_basis_versions.py`): which notes come next and at what price, that nothing
  comes from a later day, the jumps on issue days, the roll of the front contract, the net basis by hand, and that `basis_bloomberg` has the
  values of the file that was published until December 2026.
- **The volume** (`test_volume.py`): which zeros count and which do not, WRDS settlement prices against `PX_LAST`, the days of Table 1, the authors'
  days, and the roll by open interest.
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
files used by the old method. The bond price source, the choice of the bond, the
delivery calendar, the coupon dates, and the smoothing were changed later (see the
[changelog](../CHANGELOG.md)). As with their original
repo, this implementation is research code and its correctness is not guaranteed.

The Bloomberg-method code is ported from the `basis_treas_sf` pipeline in
the ftsfr monorepo. The outlier rule and the interpolation of OIS there follow the replication project of
**Haoshu (Harry) Wang** and **Guanyu (James) Chen**
([FINM-32900-Final-Projcet-12](https://github.com/haoshuwang712123/FINM-32900-Final-Projcet-12)).

The net basis as the forward price minus the futures price times the factor, and the reading of its change as the profit of
the position, follow **Mark Hendricks'** notes for FINM 37500
([Treasury Futures](https://github.com/MarkHendricks/finm-fiderivs-2025)).

## References

- **Siriwardane, Emil, Adi Sunderam, and Jonathan Wallen** — "Segmented Arbitrage" ([NBER WP
  30561](https://www.nber.org/papers/w30561), 29 spreads; HBS WP 24-030, October 2023, and the *Journal of
  Finance*, 2025, 32 spreads). Pages and Table 1 are cited from HBS WP 24-030. The Treasury spot-futures spread
  construction replicated here is from its Internet Appendix, section A.1.4: implied repo on the first-deferred
  contract minus maturity-matched OIS, for the 2Y/5Y/10Y/20Y/30Y contracts.
- **Fleckenstein, Matthias, and Francis A. Longstaff (2020)** — "Renting Balance Sheet Space: Intermediary
  Balance Sheet Rental Costs and the Valuation of Derivatives," *Review of Financial Studies* 33(11), 5051–5091
  ([article](https://academic.oup.com/rfs/article-abstract/33/11/5051/5807620); [NBER WP
  24224](https://www.nber.org/papers/w24224)). Documents the futures-cash funding basis and links it to
  intermediary balance-sheet costs; abstracts from the timing option (p. 5061, fn. 11).
- **Barth, Daniel, and R. Jay Kahn (2021)** — "Hedge Funds and the Treasury Cash-Futures Disconnect," [OFR
  Working Paper
  21-01](https://www.financialresearch.gov/working-papers/files/OFRwp-21-01-hedge-funds-and-the-treasury-cash-futures-disconnect.pdf).
  Documents the rise of the hedge-fund basis trade and its repo funding.
- **Glicoes, Jonathan, Benjamin Iorio, Phillip Monin, and Lubomir Petrasek (2024)** — ["Quantifying Treasury
  Cash-Futures Basis
  Trades"](https://www.federalreserve.gov/econres/notes/feds-notes/quantifying-treasury-cash-futures-basis-trades-20240308.html),
  FEDS Notes. Chooses first or last delivery date by comparing the marginal financing cost with the carry.
- **Schrimpf, Andreas, Hyun Song Shin, and Vladyslav Sushko (2020)** — ["Leverage and margin spirals in fixed
  income markets during the Covid-19 crisis"](https://www.bis.org/publ/bisbull02.pdf), BIS Bulletin No. 2. The
  March 2020 basis-trade unwind.
- **Burghardt, Galen, and Terry Belton** — *The Treasury Bond Basis* (McGraw-Hill). The standard reference for
  basis mechanics, carry, implied repo, and the short's delivery options. (Choudhry's [*The Futures Bond
  Basis*](http://www.yieldcurve.com/mktresearch/files/futuresbondbasis_part1.pdf) reproduces the key formulas,
  including the intervening-coupon IRR used here.)
- **CME Group** — [The Treasury futures delivery
  process](https://www.cmegroup.com/education/courses/introduction-to-treasuries/learn-about-the-treasuries-delivery-process)
  and [The Treasury Futures Delivery Process
  (PDF)](https://www.cmegroup.com/trading/interest-rates/files/us-treasury-futures-delivery-process.pdf).
  Deliveries can occur on any business day of the contract month. The last delivery day is the last business day
  of the month for TY/US/WN and the *third business day of the following month* for TU/FV. This pipeline uses
  these days, with one inference from the data: Bloomberg's implied repo uses the later day for FV only from the
  June 2006 contract on.

  Three calendar rules are inferred from Bloomberg's implied repo, not taken
  from an official calendar: Good Friday is not a settlement day; a Good
  Friday in the first week of April counts as a delivery day (seen in three
  contracts: March 2010, 2015, 2021); and the Friday before a Saturday New
  Year's Day is open. Bloomberg's December 2004 contract does not follow the
  last rule, which leaves an error above 0.5 bps on 64 days in the 5Y, 10Y,
  and 20Y.
