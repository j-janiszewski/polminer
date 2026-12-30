from datetime import date

import pytest

from polminer.splits import (
    ClubRetweet,
    load_club_retweets,
    partner_counts,
    rank_split,
    silent_accounts,
    tie_weights,
)

START, END = date(2021, 1, 1), date(2021, 2, 1)


def retweet(source, target, to_partner=False, day=START):
    return ClubRetweet(day, source, target, to_partner)


def test_load_keeps_only_retweets_between_accounts_in_one_club(db):
    loaded = load_club_retweets(db, date(2020, 1, 1), date(2020, 2, 1))
    assert [(r.source, r.target) for r in loaded] == [
        ("anna", "adam"), ("anna", "adam"), ("adam", "anna"), ("beata", "bartek"),
    ]
    # The end date is exclusive.
    assert len(load_club_retweets(db, date(2020, 1, 1), date(2020, 1, 4))) == 2


def test_partner_counts_respect_the_window():
    events = [
        retweet("a", "b"),
        retweet("a", "x", to_partner=True),
        retweet("a", "x", to_partner=True, day=END),
    ]
    assert partner_counts(events, START, END) == {"a": (1, 2)}


def test_silence_needs_enough_activity():
    counts = {"silent": (0, 10), "talks": (1, 50), "too_quiet": (0, 9)}
    checked, silent = silent_accounts(counts, [*counts, "never_seen"], min_retweets=10)
    assert checked == ["silent", "talks"]
    assert silent == ["silent"]


def test_tie_weights_combine_directions_and_ignore_outsiders():
    events = [retweet("a", "b"), retweet("b", "a"), retweet("a", "x", to_partner=True)]
    assert tie_weights(events, ["a", "b"], START, END) == {("a", "b"): 2}


def test_rank_split_finds_the_real_divide():
    # Two tight triangles joined by one weak tie.
    weights = {(a, b): 5 for a, b in ["ab", "ac", "bc", "de", "df", "ef"]} | {("c", "d"): 1}
    real = rank_split(weights, "abc")
    assert (real.rank, len(real.scores)) == (1, 20)
    # Hand check: 30 of 31 ties fall within groups, and each holds half the degree.
    assert real.score == pytest.approx(30 / 31 - 0.5)
    assert rank_split(weights, "abd").rank > 1


def test_rank_split_rejects_accounts_without_ties():
    with pytest.raises(ValueError, match="proper subset"):
        rank_split({("a", "b"): 1}, ["a", "z"])
