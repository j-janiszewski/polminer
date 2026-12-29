# Polminer

A Python project for analyzing interactions among Polish parliament members on Twitter.

## Current state

It starts from the consolidated local baseline and builds a DuckDB data layer with Parquet exports.

## Local baseline data

The consolidated files are intentionally kept outside normal Git history because the tweet JSON is about 1.88 GB. By default, the data-layer command looks for them in `../data/baseline/`, next to this repository. To use another location, set `POLMINER_BASELINE_DIR`.

Expected files:

- `tweets.json`
- `accounts_clubs.json`


## Build the local data layer

Install the project in its virtual environment, then run:

```bash
python -m pip install -e .
polminer-data build
```

This reads `tweets.json` and `accounts_clubs.json` from `../data/baseline/` (or `POLMINER_BASELINE_DIR`), creates `data/processed/polminer.duckdb`, and exports `tweets`, `accounts`, and `interaction_events` to `data/processed/parquet/`. These are local working artifacts and are ignored by Git. The command checks row counts and unique IDs and prints a JSON summary. Use `--no-parquet` to build only the database.

`tweets` promotes the common IDs, timestamps, text, and interaction target fields to typed columns and keeps each complete consolidated source record in its `payload` JSON column. This preserves the full 101-field union even where optional nested provenance fields vary between records. `accounts` exposes the account identity crosswalk and historical club labels; those labels are explicitly a historical snapshot without effective dates. `interaction_events` is a long-form retweet, reply, and quote table. Its rows are derived from normalized account IDs in the tweet archive.

DuckDB is pinned to 2.0.1 so collaborators use the same database format. The `.duckdb` file is a disposable local cache: the baseline JSON and provenance files remain the reproducible source of truth.

## Reusable transformations

`polminer.transforms` provides a reusable pipeline over the DuckDB tables. `AnalysisSpec` captures date, interaction, source, account, and historical club filters. By default, both endpoints must exist in the account crosswalk, keeping the result focused on parliament accounts; set `registered_accounts_only=False` to include external accounts. Accounts replying to, retweeting, or quoting themselves (mostly threads) are not ties between two accounts, so they are excluded by default; they stay in the database, and `include_self_interactions=True` brings them back. `aggregate_interactions` returns weighted account-to-account ties, and `build_interaction_graph` creates a directed graph or keeps only reciprocal ties in a mutual graph. Vertices are edge endpoints by default; `include_isolates=True` adds accounts in the selected scope.

For example, the whole-parliament interaction graph can be built with:

```python
from datetime import date

import duckdb
from polminer.transforms import AnalysisSpec, build_interaction_graph, summarize_graph

with duckdb.connect("data/processed/polminer.duckdb", read_only=True) as db:
    spec = AnalysisSpec(
        start_date=date(2019, 9, 1),
        end_date=date(2020, 6, 28),
        interaction_types=("retweet", "reply", "quote"),
    )
    graph = build_interaction_graph(db, spec)
    print(summarize_graph(graph))
```

Club filters use the historical roster snapshot and must not be interpreted as time-varying membership. The package is intentionally focused on transformations; visualizations can consume the graph and its node and edge attributes.

The transformation layer was checked against the saved historical Lewica network using its full RDS date span, retweets and replies, and reciprocal ties. It produced 38 vertices, 229 edges, and total edge weight 3,817. With the same dates and all three interaction types, the whole-parliament network has 357 connected accounts and 8,874 directed edges (total weight 53,424); `include_isolates=True` adds the remaining 45 accounts from the crosswalk.

For temporal animation, `generate_temporal_frames` creates snapshots from rolling event windows. Each interaction contributes to its directed edge while it falls within the chosen TTL, then expires. The TTL is an explicit visualization assumption, not a measured platform property. Frame dates are inclusive, and `step_days` controls playback granularity:

```python
from polminer.transforms import AnalysisSpec, generate_temporal_frames

frames = generate_temporal_frames(db, spec, ttl_days=60, step_days=14)
```

Each frame includes its date, active event count, and weighted edges with per-type counts. Keep node positions fixed while the edge snapshot changes; compare multiple TTL values before interpreting persistence.

## Tests

```bash
python -m pip install -e ".[dev]"
ruff check .
pytest
```

Most tests build a small synthetic archive through the real data layer, so they run anywhere. `tests/test_published_numbers.py` checks the published figures against the full local database and is skipped when that database is missing, as it is in CI.

## Visualization prototypes

Open [`visualization_prototypes/index.html`](visualization_prototypes/index.html) in a browser to compare a party-flow matrix, a party-colored parliament network, a community map, and a TTL-based animation. The parliament graph can reposition the filtered connected subgraph; reset restores the stable whole-network layout. Regenerate it after rebuilding the local DuckDB database with:

```bash
python visualization_prototypes/build.py
```

The page is self-contained and uses the local database only.

## Seminar demo website

The focused, self-contained seminar presentation is [`site/index.html`](site/index.html). It moves from the whole Sejm interaction network to a within-club flow matrix and then into three less obvious interaction communities within Lewica. A dated case study also filters the archive around the 2020 animal-welfare bill crisis and Ardanowski’s reported possible breakaway. It runs locally in a browser without a backend or external assets.

With the local DuckDB database built, regenerate the page from the repository root:

```bash
python site/build.py
```

The generated page embeds only the nodes, ties, and case-study data needed for this presentation. The broader temporal-animation experiments remain in `visualization_prototypes/`.
