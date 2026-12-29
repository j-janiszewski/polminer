"""Generate the self-contained Polminer seminar demonstration website."""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from visualization_prototypes.build import DATABASE, build_payload  # noqa: E402


TEMPLATE = Path(__file__).with_name("template.html")
OUTPUT = Path(__file__).with_name("index.html")
SUSPENDED_HANDLES = (
    "jkardanowski", "Agniesz89867220", "MaleckiJerzy", "KrzychSzulowski",
    "PiotrUscinski", "WesoMarek", "bwroblewski", "SlawZawislak",
)
MENTION_PATTERN = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_]{1,15})")
ISSUE_PATTERN = re.compile(
    r"ardanowsk|pi[ąa]tk|futerk|zwierz|zawiesz|roz[lł]am|odej[sś]|odchodzi|klub pis|ko[lł]o poselsk",
    re.IGNORECASE,
)


def build_ardanowski_episode(connection) -> dict:
    accounts = connection.execute(
        """
        SELECT twitter_account_id, coalesce(historical_person_name, screen_name),
               screen_name, historical_screen_names, historical_twitter_handle
        FROM accounts
        """
    ).fetchall()
    names = {account_id: name or account_id for account_id, name, *_ in accounts}
    account_by_handle: dict[str, str] = {}
    for account_id, _, screen_name, historical_names, historical_handle in accounts:
        aliases = [screen_name, *(historical_names or [])]
        if historical_handle:
            aliases.append(historical_handle.removeprefix("@"))
        for alias in aliases:
            if alias:
                account_by_handle[alias.lower()] = account_id

    cohort_ids = {
        account_by_handle[handle.lower()]
        for handle in SUSPENDED_HANDLES
        if handle.lower() in account_by_handle
    }
    cohort = [
        {"id": account_id, "name": names[account_id], "handle": f"@{screen_name}"}
        for account_id, name, screen_name, *_ in accounts
        if account_id in cohort_ids
    ]
    cohort.sort(key=lambda account: account["name"])

    window_start, window_end = "2020-11-04", "2020-11-25"
    topic_mentions: Counter[tuple[str, str]] = Counter()
    topic_posts = 0
    for author_id, text in connection.execute(
        "SELECT author_account_id, text FROM tweets WHERE created_at_iso >= ? AND created_at_iso < ?",
        [window_start, window_end],
    ).fetchall():
        if author_id not in cohort_ids or not ISSUE_PATTERN.search(text or ""):
            continue
        targets = {
            account_by_handle[handle.lower()]
            for handle in MENTION_PATTERN.findall(text or "")
            if handle.lower() in account_by_handle
            and account_by_handle[handle.lower()] in cohort_ids
            and account_by_handle[handle.lower()] != author_id
        }
        if targets:
            topic_posts += 1
            for target_id in targets:
                topic_mentions[(author_id, target_id)] += 1

    native_edges = connection.execute(
        """
        SELECT source_account_id, target_account_id, count(*) AS event_count
        FROM interaction_events
        WHERE created_at_iso >= ? AND created_at_iso < ?
          AND source_account_id IN (SELECT UNNEST(?))
          AND target_account_id IN (SELECT UNNEST(?))
          AND source_account_id <> target_account_id
        GROUP BY 1, 2 ORDER BY 1, 2
        """,
        [window_start, window_end, list(cohort_ids), list(cohort_ids)],
    ).fetchall()
    ardanowski_id = account_by_handle["jkardanowski"]
    ardanowski_native_events = sum(
        count for source_id, target_id, count in native_edges
        if source_id == ardanowski_id or target_id == ardanowski_id
    )

    activity_windows = (
        ("Before bill", "2020-08-15", "2020-09-08"),
        ("After vote, before exit reports", "2020-09-25", "2020-11-04"),
        ("Reported breakaway", window_start, window_end),
    )
    activity = []
    for label, start, end in activity_windows:
        events = connection.execute(
            """
            SELECT count(*) FROM interaction_events e
            JOIN accounts s ON s.twitter_account_id = e.source_account_id
            JOIN accounts t ON t.twitter_account_id = e.target_account_id
            WHERE e.created_at_iso >= ? AND e.created_at_iso < ?
              AND s.historical_club = 'Zjednoczona Prawica'
              AND t.historical_club = 'Zjednoczona Prawica'
              AND e.source_account_id <> e.target_account_id
            """,
            [start, end],
        ).fetchone()[0]
        days = (date.fromisoformat(end) - date.fromisoformat(start)).days
        activity.append({"label": label, "start": start, "end": end, "days": days,
                         "events": events, "events_per_day": round(events / days, 1)})

    return {
        "period": {"start": "2020-09-17", "end": "2020-11-24"},
        "rumor_window": {"start": window_start, "end_exclusive": window_end},
        "cohort": cohort,
        "topic_mention_posts": topic_posts,
        "topic_mentions": sum(topic_mentions.values()),
        "topic_mention_edges": [
            {"source": names[source], "target": names[target], "count": count}
            for (source, target), count in sorted(topic_mentions.items(), key=lambda item: (-item[1], names[item[0][0]], names[item[0][1]]))
        ],
        "native_events_in_cohort": sum(count for _, _, count in native_edges),
        "native_ardanowski_events": ardanowski_native_events,
        "activity": activity,
    }


def main() -> None:
    import duckdb

    if not DATABASE.is_file():
        raise FileNotFoundError(f"Database missing: {DATABASE}; run `polminer-data build` first")
    with duckdb.connect(str(DATABASE), read_only=True) as connection:
        payload = build_payload(connection)
        episode = build_ardanowski_episode(connection)
    payload = {
        "nodes": [
            {
                key: node[key]
                for key in ("id", "name", "handle", "club", "subparty", "community", "in_weight", "out_weight", "party_x", "party_y")
            }
            for node in payload["nodes"]
        ],
        "edges": [
            {key: edge[key] for key in ("source", "target", "weight")}
            for edge in payload["edges"]
        ],
        "communities": payload["communities"],
        "clubs": payload["clubs"],
        "club_colors": payload["club_colors"],
        "flows": payload["flows"],
        "lewica_communities": payload["lewica_communities"],
        "ardanowski_episode": episode,
        "totals": payload["totals"],
    }
    html = TEMPLATE.read_text(encoding="utf-8")
    html = html.replace(
        "__DATA__",
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"),
    )
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")
    print(f"Embedded {payload['totals']['nodes']} accounts, {payload['totals']['edges']} ties, "
          f"{len(payload['lewica_communities']['groups'])} Lewica communities, "
          f"and {payload['ardanowski_episode']['topic_mention_posts']} Ardanowski-episode posts")


if __name__ == "__main__":
    main()
