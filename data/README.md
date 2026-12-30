# Local data

The tweets are not part of this repository: the merged archive is about 1.88 GB and the posts belong to their authors. To build the database you need two files, in `../data/baseline/` next to this repository or in the folder set by `POLMINER_BASELINE_DIR`:

- `tweets.json`: 1,735,726 tweets from 399 accounts, July 2011 to April 2023, most of them from September 2019 onwards.
- `accounts_clubs.json`: 402 accounts with names, clubs and parties.

`polminer-data build` checks row counts and unique IDs, then writes to `data/processed/`:

| Table | Contents |
|---|---|
| `tweets` | One row per tweet, with typed columns for the common fields and the full source record in `payload` |
| `accounts` | Account identities with club and party labels |
| `interaction_events` | One row per retweet, reply or quote, with source and target account |

Club and party labels are a single snapshot without dates, so they do not follow people who changed party.
