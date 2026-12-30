# Polminer

[![CI](https://github.com/j-janiszewski/polminer/actions/workflows/ci.yml/badge.svg)](https://github.com/j-janiszewski/polminer/actions/workflows/ci.yml)

**A map of Polish politics, drawn by tweets.** Polminer turns retweets, replies and quotes between members of parliament into networks, and uses them to see alliances form and fall apart.

### [See the interactive story →](https://j-janiszewski.github.io/polminer/)

[![A network of 357 Polish MPs, where parties form visible clusters](site/cover.png)](https://j-janiszewski.github.io/polminer/)

## What it found

- **Parties appear without being told about them.** Grouping 357 MPs by 53,424 interactions alone puts 98% of them in a group led by their own political camp.
- **Politicians share friends and argue with rivals.** 99% of retweets stay within an MP's own camp, but only 49% of replies do.
- **A coalition broke up on Twitter first.** The five MPs who left Poland's governing coalition in August 2021 had stopped retweeting their partners nine months earlier.

## How it works

```
1.7M tweets ──► DuckDB ──► networks ──► measures ──► one static page
 (JSON)         data_layer   transforms    splits       site/
```

| Part | Role |
|---|---|
| `src/polminer/data_layer.py` | Builds and validates the database from the raw archive |
| `src/polminer/transforms/` | Filters interactions and turns them into networks, for a period or as rolling windows |
| `src/polminer/splits.py` | Measures how far a party has drifted from its partners |
| `site/` | Builds the self-contained page, with no server or JavaScript dependencies |
| `tests/` | Runs the real pipeline on a small, hand-checkable archive |

**Stack:** Python, DuckDB, NetworkX, plain JavaScript with SVG and Canvas, pytest, Ruff, GitHub Actions.

A few choices worth knowing about:

- **Self-interactions are excluded.** Threads made up 39% of replies between MPs and inflated the same-camp share from 49% to 69%.
- **Published numbers are tests.** The figures on the page are checked against the full archive, so a code change cannot quietly alter them. These tests skip in CI, where the data is not available.
- **Outcomes never feed the analysis.** Who later left the coalition is only used for colours and for judging the result.

## Run it

Requires Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev]"
ruff check .
pytest
```

The tests need no data. Building the database and the page needs the tweet archive, which is not published; see [`data/README.md`](data/README.md).

```bash
polminer-data build      # raw archive -> DuckDB
python site/build.py     # DuckDB -> site/index.html
```

Build a network of your own:

```python
from datetime import date

import duckdb
from polminer.transforms import AnalysisSpec, build_interaction_graph

with duckdb.connect("data/processed/polminer.duckdb", read_only=True) as db:
    graph = build_interaction_graph(db, AnalysisSpec(
        start_date=date(2019, 9, 1),
        end_date=date(2020, 6, 28),
        interaction_types=("retweet",),
    ))
```

## Limits

The coalition result is a study of one break-up, made afterwards. It is not a prediction model.

- The rule flags MPs with at least 10 retweets inside their club in 180 days and none of a partner party. Just before the break it flagged 7 of 48 MPs from smaller parties, and 5 of them left. Windows of 120 and 270 days give similar results.
- Andrzej Gut-Mostowy was flagged but stayed with the government. Magdalena Sroka was already flagged in early 2020.
- Hanna Gill-Piątek and Monika Pawłowska switched parties on their own and were never flagged beforehand.
- The three MPs expelled in February 2021 were the most separate of all 286 possible trios. The same test was weaker for the final break, where the real split ranked 6th of 126.
- Only MPs with a matched account are covered, and party labels come from one undated list.

## Background

Polminer began in 2020 as a student research project by Jan Janiszewski and Antoni Siemiński, mentored by Piotr Sobczyk and written in R. Jan Janiszewski rebuilt it in Python in 2026.

The code is public to read, but no open-source licence is granted.
