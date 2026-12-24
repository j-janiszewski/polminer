# Polminer

A Python project for analyzing interactions among Polish parliament members on Twitter.

## Current state

It starts from the consolidated local baseline and builds a DuckDB data layer with Parquet exports.

## Local baseline data

The consolidated files are intentionally kept outside normal Git history because the tweet JSON is about 1.88 GB. By default, the data-layer command looks for them in `../data/baseline/`, next to this repository. To use another location, set `POLMINER_BASELINE_DIR`.

Expected files:

- `tweets.json`
- `accounts_clubs.json`

Baseline provenance is captured in [`data/provenance.yaml`](data/provenance.yaml); the full multi-repository inventory remains in the parent workspace's `data/manifest.yaml`. Credentials, wallet files, and local baseline data are ignored by this repository.

## Build the local data layer

Install the project in its virtual environment, then run:

```bash
python -m pip install -e .
polminer-data build
```

This reads `tweets.json` and `accounts_clubs.json` from `../data/baseline/` (or `POLMINER_BASELINE_DIR`), creates `data/processed/polminer.duckdb`, and exports `tweets`, `accounts`, and `interaction_events` to `data/processed/parquet/`. These are local working artifacts and are ignored by Git. The command checks row counts and unique IDs and prints a JSON summary. Use `--no-parquet` to build only the database.

`tweets` promotes the common IDs, timestamps, text, and interaction target fields to typed columns and keeps each complete consolidated source record in its `payload` JSON column. This preserves the full 101-field union even where optional nested provenance fields vary between records. `accounts` exposes the account identity crosswalk and historical club labels; those labels are explicitly a historical snapshot without effective dates. `interaction_events` is a long-form retweet, reply, and quote table. Its rows are derived from normalized account IDs in the tweet archive.

DuckDB is pinned to 2.0.1 so collaborators use the same database format. The `.duckdb` file is a disposable local cache: the baseline JSON and provenance files remain the reproducible source of truth.

## Next transformation layer

The next step is a small reusable Python package inside this repository, analogous to the old R analysis library. It should build on these tables with composable filters, account and club joins, interaction aggregation, and graph construction. Keep transformations deterministic and separately testable; leave visualization and portfolio presentation code as consumers of their outputs.
