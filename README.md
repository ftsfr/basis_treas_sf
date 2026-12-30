# Treasury Cash-Futures Basis

Daily implied repo rate of buying a Treasury and delivering it into a futures contract, minus the OIS rate of the same maturity, for five tenors, from 2004 to May 2025.

**Replication.** The column `basis_bloomberg` replicates the Treasury spot-futures series of Siriwardane, Sunderam and Wallen (2025) to within 0.2 basis points on every common day, while our main version uses the best bond and delivery date for the seller of the future, also a note that will be issued before delivery (see the [replication notes](docs_src/replication_notes.md#methods-summary)).

## What you get

| File in `_data/` | Content |
|---|---|
| `ftsfr_treasury_sf_basis.parquet` | The basis that we recommend: `unique_id` (`Treasury_SF_2Y`, `5Y`, `10Y`, `20Y`, `30Y`), `ds` (date) and `y` (basis points) |
| `treasury_sf_basis.parquet` | One row per `date` and `tenor`: the same series (`basis`), four other ways to calculate it, the net basis, and the inputs |

## Quickstart

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), a Bloomberg Terminal open on the same computer, and a WRDS account with CRSP Treasury and LSEG Datastream futures data. Keep your WRDS password in `~/.pgpass`.

```bash
uv tool install chartbook-cli  # once, for every project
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
- **There are gaps.** Like Siriwardane, Sunderam and Wallen, we drop the days on which the contract did not trade. In the 30Y this is about a third of the days. Nothing is filled in.
- **Outliers go by the rule of the paper,** which compares a value with the 45 days before and after. A few wrong prices pass it, so look at the largest daily moves before you use single days ([examples](docs_src/replication_notes.md#outliers)).
- **There is more than one way to calculate the basis.** Our main version counts notes that are not issued yet, because the futures price already reflects them. On those days it is an estimate and not a trade that you could do (`uses_unissued`: most days of the 2Y in 2004 and 2005, and 4% of the days in the 10Y). `basis_issued_only` has issued bonds only ([which one to use](docs_src/replication_notes.md#several-ways-to-calculate-the-basis)).
- **Take care with March 2020.** The sign of the 20Y and 30Y basis in that month depends on the source of the bond price.

## Method

The basis is `implied repo rate - OIS`, for the second-nearest quarterly contract (TU, FV, TY, US, WN) and its cheapest-to-deliver bond. The person who is short the future chooses the bond and the delivery date, so we take the pair with the highest implied repo rate. Bloomberg takes the last delivery day and the best bond for that day, which understates the rate when early delivery is better, as in 2022-2024.

The notes explain the trade, the formulas, the outliers, and each difference from the paper.

## Data sources

- **Bloomberg:** futures prices, cheapest-to-deliver bonds, conversion factors, gross basis, implied repo and OIS rates
- **CRSP Daily Treasury (WRDS):** prices and terms of all notes and bonds
- **LSEG Datastream futures (WRDS):** volume and open interest of each futures contract

## References

- Siriwardane, E., A. Sunderam, and J. Wallen (2025). "Segmented Arbitrage." *Journal of Finance* 80(5), 2543-2590.
- Fleckenstein, M., and F. Longstaff (2020). "Renting Balance Sheet Space." *Review of Financial Studies* 33(11), 5051-5091.
- Barth, D., and R. J. Kahn (2021). "Hedge Funds and the Treasury Cash-Futures Disconnect." OFR Working Paper 21-01.

The delivery-date method is ported from [a replication project](https://github.com/maxz073/p10_Siriwardane_et_al_2026) by George Lord and Max Zhalilo. The notes give full credits.

## More

- [Documentation of each file](docs_src/dataframes/): what it holds and how it is computed
- [Replication notes](docs_src/replication_notes.md): the method in detail, comparisons with the papers, and limits of the data
- [Changelog](CHANGELOG.md): changes to the data
