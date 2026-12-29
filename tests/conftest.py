"""A small hand-checkable archive, built through the real data layer.

Accounts: anna, adam (Lewica); beata, bartek (Zjednoczona Prawica);
celina (Koalicja Obywatelska, never interacts); nolabel (no club).
"outsider" appears only as a target and is not in the account crosswalk.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from polminer.data_layer import ACCOUNT_COLUMNS, build_database

CLUBS = {
    "anna": "Lewica",
    "adam": "Lewica",
    "beata": "Zjednoczona Prawica",
    "bartek": "Zjednoczona Prawica",
    "celina": "Koalicja Obywatelska",
    "nolabel": None,
}
TARGET_FIELD = {"retweet": "retweeted_user_id", "reply": "reply_to_user_id", "quote": "quoted_user_id"}

# (author, interaction type, target, timestamp)
EVENTS = [
    ("anna", "retweet", "adam", "2020-01-01T00:00:00"),
    ("anna", "retweet", "adam", "2020-01-02T12:00:00"),
    ("anna", "reply", "adam", "2020-01-03T12:00:00"),
    ("adam", "retweet", "anna", "2020-01-04T12:00:00"),
    ("anna", "reply", "beata", "2020-01-05T12:00:00"),
    ("beata", "retweet", "bartek", "2020-01-10T23:59:59"),
    ("bartek", "quote", "nolabel", "2020-01-11T00:00:00"),
    ("beata", "retweet", "outsider", "2020-01-06T12:00:00"),
    # Threads and self-promotion: not ties between two accounts.
    ("anna", "reply", "anna", "2020-01-03T12:01:00"),
    ("anna", "reply", "anna", "2020-01-03T12:02:00"),
    ("beata", "quote", "beata", "2020-01-07T12:00:00"),
]


def make_tweet(tweet_id: int, author: str, kind: str | None, target: str | None, created_at: str) -> dict:
    tweet = {
        "tweet_id": str(tweet_id),
        "author_account_id": author,
        "created_at_iso": created_at,
        "created_at_precision": "second",
        "text": f"tweet {tweet_id}",
        "_source_artifacts": ["archive-a" if tweet_id % 2 else "archive-b"],
    }
    if kind is not None:
        tweet[TARGET_FIELD[kind]] = target
    return tweet


def make_account(account_id: str, club: str | None) -> dict:
    return dict.fromkeys(ACCOUNT_COLUMNS) | {
        "twitter_account_id": account_id,
        "screen_name": account_id,
        "is_active": True,
        "historical_club": club,
    }


def write_baseline(directory: Path, tweets: list[dict], accounts: list[dict]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "tweets.json").write_text(json.dumps(tweets), encoding="utf-8")
    (directory / "accounts_clubs.json").write_text(json.dumps({"accounts": accounts}), encoding="utf-8")
    return directory


@pytest.fixture(scope="session")
def tweets() -> list[dict]:
    records = [make_tweet(index, *event) for index, event in enumerate(EVENTS, start=1)]
    # A plain tweet has no interaction target and must not create an event.
    records.append(make_tweet(len(records) + 1, "celina", None, None, "2020-01-08T12:00:00"))
    return records


@pytest.fixture(scope="session")
def accounts() -> list[dict]:
    return [make_account(account_id, club) for account_id, club in CLUBS.items()]


@pytest.fixture(scope="session")
def database_path(tmp_path_factory, tweets, accounts) -> Path:
    root = tmp_path_factory.mktemp("archive")
    path = root / "polminer.duckdb"
    build_database(
        write_baseline(root / "baseline", tweets, accounts),
        path,
        export_parquet=False,
        expected_tweet_rows=len(tweets),
        expected_account_rows=len(accounts),
    )
    return path


@pytest.fixture
def db(database_path):
    with duckdb.connect(str(database_path), read_only=True) as connection:
        yield connection
