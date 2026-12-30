Daily Treasury cash-futures basis for five futures contracts, calculated in several ways side by side, with the inputs of the main one, December 2001 to May 2025. The basis is the implied repo rate of buying a Treasury and delivering it into a futures contract, minus the overnight indexed swap (OIS) rate to the delivery day. The data come from Bloomberg, CRSP and LSEG Datastream.

## Columns

One row is one contract on one day. All versions are for the second-nearest quarterly contract, except the two front contract columns.

| Column | Unit | Description |
|---|---|---|
| `date` | | Trade date |
| `tenor` | years | 2 (TU), 5 (FV), 10 (TY), 20 (US, the classic bond) or 30 (WN, the Ultra Bond) |
| `delivery_month` | date | First day of the delivery month |
| `basis` | basis points | **Main version:** best bond and delivery day, also with notes not issued yet |
| `uses_unissued` | true/false | True if `basis` uses such a note |
| `basis_issued_only` | basis points | The same with issued bonds only |
| `basis_bloomberg` | basis points | The paper's method: Bloomberg's bond and implied repo, delivery on the last day |
| `basis_crsp_only` | basis points | Like `basis_issued_only`, with CRSP bond prices only |
| `basis_front_contract` | basis points | Like `basis_issued_only`, for the nearest contract, until 5 business days before its delivery month |
| `net_basis_32nds` | 32nds of a point | Net basis of the front contract. It has the opposite sign |
| `implied_repo` | basis points | Implied repo rate behind `basis` |
| `ois` | basis points | OIS rate behind `basis` |
| `ctd_cusip` | | Bond behind `basis`. Empty for a note not issued yet |
| `delivery_date` | date | Delivery day behind `basis` |
| `futures_price` | points | Futures price behind `basis`: Bloomberg's `FUT_PX` before August 25, 2008, then `PX_LAST` |
| `volume` | contracts | Trading volume. 0: no trade. Empty: not known |

## Before you use it

- **Use `basis`** for the level and the history, and **`basis_issued_only`** for what could be traded on that day. They differ on 583 days, by up to 258 basis points where both have a value.
- **`basis_bloomberg`** is for comparison with the paper. It is too low when early delivery is better, as in 2022-2024.
- **`basis_crsp_only`** starts first, in 2001. It is too noisy for single days.
- **`net_basis_32nds`** is what traders quote, but it is not comparable over time.
- **An empty value means no value, not zero.** The versions start at different times.
- **A few wrong prices are still in.** Look at the largest daily moves before you use single days.

## How it is built

**Basis.** The implied repo rate of the best bond and delivery day, minus OIS. The documentation of `ftsfr_treasury_sf_basis` has its equation:

$$
\text{basis} = \text{IRR} - \text{OIS}
$$

**Net basis.** The same trade in price: what the bond costs above the futures price $F$ times the conversion factor $C$, after the income from holding it to delivery:

$$
\text{net basis} = 32 \left[ P - F C - \text{carry} \right]
$$

Here $P$ is the bond price, and carry is the interest earned on the bond minus its financing at OIS.

**Filters.** As in the paper, all versions leave out outliers, and those for the second-nearest contract also days without a trade. A few days without a market price go too. The outlier rule compares a value with the 45 days before and after.

## How close it is to the paper

`basis_bloomberg` is within 0.2 basis points of the authors' own series on every common day. The [replication notes](../replication_notes.md) compare all versions, and say when to use each.

## References

- Siriwardane, E., A. Sunderam, and J. Wallen (2025). "Segmented Arbitrage." *Journal of Finance* 80(5), 2543-2590.
- The choice of the delivery day follows [George Lord and Max Zhalilo](https://github.com/maxz073/p10_Siriwardane_et_al_2026).
