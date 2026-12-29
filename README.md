# Treasury Cash-Futures Basis

Daily implied repo rate of buying a Treasury and delivering it into a futures contract, minus the OIS rate of the same maturity, for five tenors, from 2004 to May 2025.

**Replication.** The Bloomberg version replicates the Treasury spot-futures series of Siriwardane, Sunderam and Wallen (2025) to within 0.2 basis points on every common day, while our main version uses the best bond and delivery date for the seller of the future (see the [replication notes](docs_src/replication_notes.md#methods-summary)).

## What you get

| File in `_data/` | Content |
|---|---|
| `ftsfr_treasury_sf_basis.parquet` | Our basis: the implied repo rate is computed with the best bond and delivery date |
| `ftsfr_treasury_sf_basis_bbg.parquet` | The same with Bloomberg's implied repo rate, which assumes delivery on the last day |
| `treasury_sf_basis_versions.parquet` | Several ways to calculate the basis side by side, one row per day (`ds`) and `tenor` |
| `treasury_sf_basis_crsp.parquet` | To compare: our basis with CRSP bond prices only. It starts in December 2001 and is noisy |

Columns of the others: `unique_id` (`Treasury_SF_2Y`, `5Y`, `10Y`, `20Y`, `30Y`), `ds` (date) and `y` (basis points).

## Quickstart

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), a Bloomberg Terminal open on the same computer, and a WRDS account with CRSP Treasury data. Keep your WRDS password in `~/.pgpass`.

```bash
git clone https://github.com/ftsfr/basis_treas_sf.git
cd basis_treas_sf
cp .env.example .env
```

Set `WRDS_USERNAME` in `.env`, then pull the data and build everything:

```bash
BLOOMBERG_TERMINAL_OPEN=1 uv run --extra bloomberg doit
```

In PowerShell, the last line is `$env:BLOOMBERG_TERMINAL_OPEN=1; uv run --extra bloomberg doit`.

The files are written to `_data/`, and a site with charts and documentation to `docs/index.html`.
Later, `uv run doit` rebuilds from the Bloomberg files in `_data/` without a terminal.

### Check that your data match ours

To match the data used on the current version of the FTSFR website, run:

```bash
uv run chartbook lock --check
```

It compares your files with the hashes in `chartbook.lock`. They match if every line has a ✓: `exact match`, or
`rows match through <date>` if your pull has newer rows. A ✗ names the dates that differ, for example because the source
has revised its data.

## Before you use the data

- **Positive means that futures are rich:** buying the bond and selling the future earns more than OIS.
- **20Y is the classic bond contract (US)** and 30Y the Ultra Bond contract (WN).
- **Some days without trading are still included.** Siriwardane, Sunderam and Wallen drop the days on which the contract did not trade. The Bloomberg files behind our data lack the volume field, so this filter is not applied. Our main version leaves out the placeholder prices that Bloomberg shows after a contract roll. It matters most for the 30Y.
- **Large values stay if the data behind them are good.** Our main version leaves out only days with a wrong price. The Bloomberg version uses the authors' outlier rule, which looks 45 days ahead.
- **There is more than one way to calculate the basis.** On some days our main version is far too low, above all in the 2Y of 2004 and 2005, because the futures price already reflects a note that is not issued yet. The versions file adds that note, and also has the front contract and the net basis ([which one to use](docs_src/replication_notes.md#several-ways-to-calculate-the-basis)).
- **Take care with March 2020.** The sign of the 20Y and 30Y basis in that month depends on the source of the bond price.

## Method

The basis is `implied repo rate - OIS`, for the second-nearest quarterly contract (TU, FV, TY, US, WN) and its cheapest-to-deliver bond. The person who is short the future chooses the bond and the delivery date, so we take the pair with the highest implied repo rate. Bloomberg takes the last delivery day and the best bond for that day, which understates the rate when early delivery is better, as in 2022-2024.

The notes explain the trade, the formulas, the checks for bad data, and each difference from the paper.

## Data sources

- **Bloomberg:** futures prices, cheapest-to-deliver bonds, conversion factors, gross basis, implied repo and OIS rates
- **CRSP Daily Treasury (WRDS):** prices and terms of all notes and bonds

## References

- Siriwardane, E., A. Sunderam, and J. Wallen (2025). "Segmented Arbitrage." *Journal of Finance* 80(5), 2543-2590.
- Fleckenstein, M., and F. Longstaff (2020). "Renting Balance Sheet Space." *Review of Financial Studies* 33(11), 5051-5091.
- Barth, D., and R. J. Kahn (2021). "Hedge Funds and the Treasury Cash-Futures Disconnect." OFR Working Paper 21-01.

The delivery-date method is ported from [a replication project](https://github.com/maxz073/p10_Siriwardane_et_al_2026) by George Lord and Max Zhalilo. The notes give full credits.

## More

- [Replication notes](docs_src/replication_notes.md): the method in detail, comparisons with the papers, and limits of the data
- [Changelog](CHANGELOG.md): changes to the data
