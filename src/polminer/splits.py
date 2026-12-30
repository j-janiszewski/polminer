"""Measures of a party drifting away from its parliamentary club.

Everything here works on retweets inside one club. Each retweet either stays in
the author's own party or goes to a *partner*: anyone else in the same club.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from itertools import combinations

import duckdb


@dataclass(frozen=True)
class ClubRetweet:
    """One retweet between two different accounts in the same club."""

    day: date
    source: str
    target: str
    to_partner: bool


@dataclass(frozen=True)
class SplitRank:
    """How well one two-way split fits a network, compared with every alternative."""

    score: float
    rank: int
    scores: tuple[float, ...]


def load_club_retweets(connection: duckdb.DuckDBPyConnection, start: date, end: date) -> list[ClubRetweet]:
    """Load within-club retweets in ``[start, end)``, in a stable order.

    Club and party labels are the undated historical snapshot.
    """
    rows = connection.execute(
        """
        SELECT CAST(left(e.created_at_iso, 10) AS DATE), e.source_account_id, e.target_account_id,
               s.historical_subparty IS DISTINCT FROM t.historical_subparty
        FROM interaction_events e
        JOIN accounts s ON s.twitter_account_id = e.source_account_id
        JOIN accounts t ON t.twitter_account_id = e.target_account_id
        WHERE e.interaction_type = 'retweet'
          AND e.created_at_iso >= ? AND e.created_at_iso < ?
          AND e.source_account_id <> e.target_account_id
          AND s.historical_club = t.historical_club
        ORDER BY e.created_at_iso, e.tweet_id
        """,
        [start.isoformat(), end.isoformat()],
    ).fetchall()
    return [ClubRetweet(*row) for row in rows]


def partner_counts(
    retweets: Iterable[ClubRetweet], start: date, end: date
) -> dict[str, tuple[int, int]]:
    """Return ``{account: (retweets of partners, all club retweets)}`` for ``[start, end)``."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for retweet in retweets:
        if start <= retweet.day < end:
            counts[retweet.source][0] += retweet.to_partner
            counts[retweet.source][1] += 1
    return {account: (partner, total) for account, (partner, total) in counts.items()}


def silent_accounts(
    counts: dict[str, tuple[int, int]], accounts: Collection[str], min_retweets: int = 10
) -> tuple[list[str], list[str]]:
    """Return ``(checked, silent)`` accounts.

    An account is checked when it has at least ``min_retweets`` club retweets, and
    silent when none of them goes to a partner.
    """
    checked = sorted(a for a in accounts if counts.get(a, (0, 0))[1] >= max(1, min_retweets))
    return checked, [a for a in checked if counts[a][0] == 0]


def tie_weights(
    retweets: Iterable[ClubRetweet], members: Collection[str], start: date, end: date
) -> dict[tuple[str, str], int]:
    """Count retweets in either direction between each pair of members in ``[start, end)``."""
    members = set(members)
    weights: Counter[tuple[str, str]] = Counter()
    for retweet in retweets:
        if start <= retweet.day < end and retweet.source in members and retweet.target in members:
            weights[tuple(sorted((retweet.source, retweet.target)))] += 1
    return dict(weights)


def rank_split(weights: dict[tuple[str, str], int], group: Collection[str]) -> SplitRank:
    """Rank ``group`` versus the rest among all groups of the same size, by modularity.

    Rank 1 means that no other group of that size separates better. The ranking is
    exhaustive, so it needs no random sampling; use it for small networks only.
    """
    members = sorted({account for pair in weights for account in pair})
    group = frozenset(group)
    if not group < set(members):
        raise ValueError("group must be a proper subset of the accounts that have ties")
    total = sum(weights.values())
    degree: Counter[str] = Counter()
    for (first, second), weight in weights.items():
        degree[first] += weight
        degree[second] += weight

    def modularity(side: frozenset[str]) -> float:
        within = sum(w for (a, b), w in weights.items() if (a in side) == (b in side)) / total
        share = sum(degree[account] for account in side) / (2 * total)
        return within - share**2 - (1 - share) ** 2

    score = modularity(group)
    scores = sorted((modularity(frozenset(c)) for c in combinations(members, len(group))), reverse=True)
    return SplitRank(score, sum(other > score + 1e-12 for other in scores) + 1, tuple(scores))
