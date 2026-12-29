import duckdb
import pytest
from conftest import write_baseline

from polminer.data_layer import build_database


def test_build_creates_tables_and_events(db, tweets, accounts):
    assert db.execute("SELECT count(*) FROM tweets").fetchone() == (len(tweets),)
    assert db.execute("SELECT count(*) FROM accounts").fetchone() == (len(accounts),)
    # Self-interactions stay in the data layer; analyses decide whether to use them.
    assert dict(db.execute(
        "SELECT interaction_type, count(*) FROM interaction_events GROUP BY 1"
    ).fetchall()) == {"retweet": 5, "reply": 4, "quote": 2}


def test_build_exports_parquet(tmp_path, tweets, accounts):
    baseline = write_baseline(tmp_path / "baseline", tweets, accounts)
    build_database(baseline, tmp_path / "out" / "test.duckdb",
                   expected_tweet_rows=None, expected_account_rows=None)
    exported = tmp_path / "out" / "parquet" / "tweets.parquet"
    assert duckdb.execute("SELECT count(*) FROM read_parquet(?)", [str(exported)]).fetchone() == (len(tweets),)


@pytest.mark.parametrize("duplicated", ["tweet", "account"])
def test_build_rejects_duplicate_ids(tmp_path, tweets, accounts, duplicated):
    if duplicated == "tweet":
        tweets = [*tweets, tweets[0]]
    else:
        accounts = [*accounts, accounts[0]]
    baseline = write_baseline(tmp_path / "baseline", tweets, accounts)
    with pytest.raises(ValueError, match=f"unique {duplicated} IDs"):
        build_database(baseline, tmp_path / "test.duckdb", export_parquet=False,
                       expected_tweet_rows=None, expected_account_rows=None)


def test_build_expects_the_full_baseline_by_default(tmp_path, tweets, accounts):
    baseline = write_baseline(tmp_path / "baseline", tweets, accounts)
    with pytest.raises(ValueError, match="1,735,726 baseline tweets"):
        build_database(baseline, tmp_path / "test.duckdb", export_parquet=False)


def test_build_reports_missing_input(tmp_path):
    with pytest.raises(FileNotFoundError, match="tweets.json"):
        build_database(tmp_path, tmp_path / "test.duckdb")
