Daily Treasury cash-futures basis for five futures contracts, March 2004 to May 2025. It is the return on buying a Treasury and delivering it into a futures contract (the implied repo rate), minus the overnight indexed swap (OIS) rate for the same period. The measure follows Siriwardane, Sunderam, and Wallen (2025). Futures and OIS data come from Bloomberg, bond prices and terms from CRSP, and trading volume from LSEG Datastream.

## Columns

| Column | Description |
|---|---|
| `unique_id` | Contract: `Treasury_SF_2Y` (TU), `5Y` (FV), `10Y` (TY), `20Y` (US, the classic bond), `30Y` (WN, the Ultra Bond) |
| `ds` | Date |
| `y` | Implied repo rate minus OIS rate, in basis points a year |

## Before you use it

- **Above zero, futures are rich:** buying the bond and selling the future earns more than OIS.
- **There are gaps.** Days on which the contract did not trade are left out, about a third of the days in the 30Y. The 30Y starts in 2010.
- **On 583 days the value is an estimate** (363 in the 2Y, nearly all in 2004 to 2006, and 220 in the 10Y). It rests on a note that was not issued yet, so nobody could do the trade.

The dataframe `treasury_sf_basis` marks those days, and has the value without such notes, other ways to calculate the basis, and the bond and delivery day.

## How it is built

**Data.** The second-nearest quarterly contract, as in the paper. Bloomberg gives the price of one bond per contract. For the others we take the CRSP price, moved by the gap between the two sources that day.

**Filters.** We leave out:

- days on which the contract did not trade (2,160 days)
- outliers by the paper's rule (18 days): at least 10 times farther from the median of the 45 days before and after than is usual there
- days without a market price, because the bond market was closed or the futures price was a copy (10 days)

A few wrong prices pass this rule, so look at the largest daily moves before you use single days.

**Implied repo.** Buy a bond at the price $P$ plus accrued interest $A_0$, and deliver it at the futures price $F$ times its conversion factor $C$, plus accrued interest $A_1$. With a coupon $I$ on the way:

$$
\text{IRR} = \frac{F C + A_1 + I - (P + A_0)}{(P + A_0)\, d_1 - I\, d_2}
$$

$d_1$ is the time from purchase to delivery and $d_2$ from the coupon to delivery, in days over 360.

**Bond and delivery day.** The seller of the future chooses both, so we take the bond $b$ and the day $T$ in the delivery period with the highest rate, and subtract the OIS rate to that day:

$$
y = \max_{b,\,T} \text{IRR}(b, T) - \text{OIS}(T)
$$

**Notes not issued yet.** The futures price already reflects a cheap note that will be issued before delivery. So the next scheduled notes count too, priced at the yield of that day's new notes, if they raise the basis by more than 25 basis points.

## How close it is to the paper

The mean absolute basis is within 1.1 basis points of Table 1 of the paper for every contract. The [replication notes](../replication_notes.md) have the comparison, the conventions, and each departure.

## References

- Siriwardane, E., A. Sunderam, and J. Wallen (2025). "Segmented Arbitrage." *Journal of Finance* 80(5), 2543-2590.
- The choice of the delivery day follows [George Lord and Max Zhalilo](https://github.com/maxz073/p10_Siriwardane_et_al_2026).
