"""Build and inspect Polminer's local DuckDB data store."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import duckdb


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASELINE_DIR = PROJECT_ROOT.parent / "data" / "baseline"
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "processed" / "polminer.duckdb"

ACCOUNT_COLUMNS = (
    "twitter_account_id",
    "politician_id",
    "screen_name",
    "is_active",
    "historical_screen_names",
    "historical_person_name",
    "historical_twitter_handle",
    "historical_club",
    "historical_subparty",
    "historical_roster_match",
    "club_label_scope",
    "club_label_effective_dates",
)
EXPECTED_TWEET_ROWS = 1_735_726
EXPECTED_ACCOUNT_ROWS = 402


def _sql_path(path: Path) -> str:
    """Quote a local path as a DuckDB SQL string literal."""
    return "'" + str(path.resolve()).replace("'", "''") + "'"


def _read_accounts(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        document = json.load(handle)
    records = document.get("accounts")
    if not isinstance(records, list):
        raise ValueError(f"Expected an accounts array in {path}")
    return records


def build_database(
    baseline_dir: Path,
    database_path: Path,
    export_parquet: bool = True,
    *,
    expected_tweet_rows: int | None = EXPECTED_TWEET_ROWS,
    expected_account_rows: int | None = EXPECTED_ACCOUNT_ROWS,
) -> dict[str, Any]:
    """Create local source tables and optional Parquet exports from the golden baseline.

    Row counts are checked against the published baseline by default. Pass other
    counts, or ``None`` to skip a check, when building from different inputs.
    """
    tweets_path = baseline_dir / "tweets.json"
    accounts_path = baseline_dir / "accounts_clubs.json"
    for path in (tweets_path, accounts_path):
        if not path.is_file():
            raise FileNotFoundError(f"Baseline input not found: {path}")

    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(database_path))
    try:
        # Rebuild these source tables so rerunning the command is deterministic.
        connection.execute("DROP TABLE IF EXISTS tweets")
        connection.execute("DROP TABLE IF EXISTS accounts")
        connection.execute(
            "CREATE TABLE tweets AS SELECT "
            "json_extract_string(json, '$.tweet_id') AS tweet_id, "
            "json_extract_string(json, '$.author_account_id') AS author_account_id, "
            "json_extract_string(json, '$.created_at_iso') AS created_at_iso, "
            "json_extract_string(json, '$.created_at_precision') AS created_at_precision, "
            "json_extract_string(json, '$.text') AS text, "
            "json_extract_string(json, '$.source') AS source, "
            "json_extract_string(json, '$.retweeted_user_id') AS retweeted_user_id, "
            "json_extract_string(json, '$.retweeted_status_id') AS retweeted_status_id, "
            "json_extract_string(json, '$.reply_to_user_id') AS reply_to_user_id, "
            "json_extract_string(json, '$.reply_to_status_id') AS reply_to_status_id, "
            "json_extract_string(json, '$.quoted_user_id') AS quoted_user_id, "
            "json_extract_string(json, '$.quoted_status_id') AS quoted_status_id, "
            "json AS payload "
            f"FROM read_json_objects({_sql_path(tweets_path)}, format='array')"
        )

        records = _read_accounts(accounts_path)
        missing_columns = [name for name in ACCOUNT_COLUMNS if any(name not in row for row in records)]
        if missing_columns:
            raise ValueError(f"Account records are missing expected fields: {missing_columns}")
        connection.execute(
            "CREATE TABLE accounts ("
            "twitter_account_id VARCHAR, politician_id VARCHAR, screen_name VARCHAR, is_active BOOLEAN, "
            "historical_screen_names VARCHAR[], historical_person_name VARCHAR, "
            "historical_twitter_handle VARCHAR, historical_club VARCHAR, historical_subparty VARCHAR, "
            "historical_roster_match VARCHAR, club_label_scope VARCHAR, club_label_effective_dates VARCHAR)"
        )
        placeholders = ", ".join("?" for _ in ACCOUNT_COLUMNS)
        connection.executemany(
            f"INSERT INTO accounts VALUES ({placeholders})",
            [tuple(record.get(name) for name in ACCOUNT_COLUMNS) for record in records],
        )

        tweet_count, unique_ids, min_time, max_time = connection.execute(
            "SELECT count(*), count(DISTINCT tweet_id), min(created_at_iso), max(created_at_iso) FROM tweets"
        ).fetchone()
        account_count, unique_accounts = connection.execute(
            "SELECT count(*), count(DISTINCT twitter_account_id) FROM accounts"
        ).fetchone()
        if tweet_count != unique_ids:
            raise ValueError(f"Expected unique tweet IDs, found {tweet_count - unique_ids} duplicate rows")
        if account_count != unique_accounts:
            raise ValueError(f"Expected unique account IDs, found {account_count - unique_accounts} duplicate rows")
        if expected_tweet_rows is not None and tweet_count != expected_tweet_rows:
            raise ValueError(f"Expected {expected_tweet_rows:,} baseline tweets, found {tweet_count:,}")
        if expected_account_rows is not None and account_count != expected_account_rows:
            raise ValueError(f"Expected {expected_account_rows:,} baseline accounts, found {account_count:,}")

        connection.execute(
            "CREATE OR REPLACE VIEW interaction_events AS "
            "SELECT tweet_id, created_at_iso, author_account_id AS source_account_id, "
            "'retweet' AS interaction_type, retweeted_user_id AS target_account_id, "
            "retweeted_status_id AS target_tweet_id FROM tweets "
            "WHERE retweeted_user_id IS NOT NULL "
            "UNION ALL SELECT tweet_id, created_at_iso, author_account_id, 'reply', "
            "reply_to_user_id, reply_to_status_id FROM tweets WHERE reply_to_user_id IS NOT NULL "
            "UNION ALL SELECT tweet_id, created_at_iso, author_account_id, 'quote', "
            "quoted_user_id, quoted_status_id FROM tweets WHERE quoted_user_id IS NOT NULL"
        )

        if export_parquet:
            export_dir = database_path.parent / "parquet"
            export_dir.mkdir(parents=True, exist_ok=True)
            for table in ("tweets", "accounts", "interaction_events"):
                target = export_dir / f"{table}.parquet"
                connection.execute(f"COPY {table} TO {_sql_path(target)} (FORMAT PARQUET, COMPRESSION ZSTD)")

        return {
            "database": str(database_path),
            "tweet_rows": tweet_count,
            "unique_tweet_ids": unique_ids,
            "account_rows": account_count,
            "unique_account_ids": unique_accounts,
            "tweet_created_at_iso_min": min_time,
            "tweet_created_at_iso_max": max_time,
            "interaction_events": connection.execute("SELECT count(*) FROM interaction_events").fetchone()[0],
            "parquet_dir": str(database_path.parent / "parquet") if export_parquet else None,
        }
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    init_parser = subparsers.add_parser("build", help="Build DuckDB tables and Parquet exports from baseline JSON")
    init_parser.add_argument(
        "--baseline-dir",
        type=Path,
        default=Path(os.environ.get("POLMINER_BASELINE_DIR", DEFAULT_BASELINE_DIR)),
    )
    init_parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    init_parser.add_argument("--no-parquet", action="store_true", help="Skip the Parquet exports")
    args = parser.parse_args()
    if args.command == "build":
        report = build_database(args.baseline_dir, args.database, export_parquet=not args.no_parquet)
        print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
