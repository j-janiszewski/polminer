"""Data for the coalition break-up story: Porozumienie, 2019-2022."""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, timedelta

import duckdb
import networkx as nx

from polminer.splits import load_club_retweets, partner_counts, rank_split, silent_accounts, tie_weights

PARTY = "Porozumienie Jarosława Gowina"
LEFT, EXPELLED, STAYED = "left", "expelled", "stayed"
# What happened to each MP later. Never used as an input to a measure, only to judge it.
# Sources are linked on the page.
OUTCOMES = {
    "Jaroslaw_Gowin": LEFT, "IwonaMichalek": LEFT, "michalwypij": LEFT,
    "MagdalenaSroka": LEFT, "Stan_Bukowiec": LEFT,
    "KamilBortniczuk": EXPELLED, "JacekZalek": EXPELLED, "Cieslak_Mich": EXPELLED,
    "JEmilewicz": STAYED, "MarcinOciepa": STAYED, "wmurdzek": STAYED,
    "GutMostowy": STAYED, "piechowiakPL": STAYED,
}
ARCHIVE_START, STORY_END = date(2019, 9, 1), date(2022, 3, 1)
FIRST_EXPULSION, BREAK = date(2021, 2, 5), date(2021, 8, 10)
WINDOW = timedelta(days=180)
MIN_RETWEETS = 10
# First month start with a full window of data behind it.
FIRST_FRAME = date(2020, 3, 1)
INDEPENDENT = "bezpartyjny"
HUB = "partners"


def month_starts(first: date, last: date) -> list[date]:
    months = []
    while first <= last:
        months.append(first)
        first = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return months


def smaller_party_members(accounts: dict[str, dict]) -> dict[str, str]:
    """Members of every party except the largest one in each club; independents are skipped."""
    sizes: Counter[tuple[str, str]] = Counter(
        (a["club"], a["party"]) for a in accounts.values()
        if a["club"] and a["party"] and a["party"].lower() != INDEPENDENT
    )
    largest = {club: max((n, p) for (c, p), n in sizes.items() if c == club)[1] for club, _ in sizes}
    return {
        account_id: a["party"] for account_id, a in accounts.items()
        if (a["club"], a["party"]) in sizes and a["party"] != largest[a["club"]]
    }


def network_frames(retweets, members: list[str], leader: str) -> list[dict]:
    """Rolling networks whose layout starts from the previous frame, so movement is comparable."""
    positions: dict[str, tuple[float, float]] | None = None
    frames = []
    for end in month_starts(FIRST_FRAME, STORY_END):
        start = end - WINDOW
        ties = tie_weights(retweets, members, start, end)
        counts = partner_counts(retweets, start, end)
        graph = nx.Graph()
        graph.add_nodes_from([*members, HUB])
        for (first, second), weight in sorted(ties.items()):
            graph.add_edge(first, second, weight=math.log1p(weight))
        for member in members:
            if counts.get(member, (0, 0))[0]:
                graph.add_edge(member, HUB, weight=math.log1p(counts[member][0]))
        connected = [node for node in graph if graph.degree(node) or node == HUB]
        layout_graph = graph.subgraph(connected).copy()
        # A faint pull to the centre keeps disconnected groups on the canvas.
        ordered = nx.Graph()
        ordered.add_nodes_from(connected)
        ordered.add_weighted_edges_from(
            (a, b, d["weight"]) for a, b, d in sorted(layout_graph.edges(data=True), key=lambda e: e[:2]))
        for node in connected:
            ordered.add_edge(node, "_centre", weight=0.35)
        initial = {node: positions[node] for node in connected if node in positions} if positions else None
        if initial is not None:
            for node in [*connected, "_centre"]:
                initial.setdefault(node, (0.0, 0.0) if node == "_centre" else (0.1, 0.1))
        layout = nx.spring_layout(ordered, pos=initial, k=0.62, iterations=300 if initial is None else 60, seed=17)
        layout = {node: (float(x), float(y)) for node, (x, y) in layout.items() if node != "_centre"}
        # Rotate so that the leader-to-partners axis is always horizontal.
        angle = math.atan2(layout[HUB][1] - layout[leader][1], layout[HUB][0] - layout[leader][0])
        cos, sin = math.cos(-angle), math.sin(-angle)
        layout = {n: (x * cos - y * sin, x * sin + y * cos) for n, (x, y) in layout.items()}
        centre = [sum(p[i] for p in layout.values()) / len(layout) for i in (0, 1)]
        scale = max(math.hypot(x - centre[0], y - centre[1]) for x, y in layout.values())
        layout = {n: ((x - centre[0]) / scale, (y - centre[1]) / scale) for n, (x, y) in layout.items()}
        # Outliers would squeeze everyone else together, so compress large distances.
        layout = {n: (x * math.hypot(x, y) ** -0.35, y * math.hypot(x, y) ** -0.35) if x or y else (x, y)
                  for n, (x, y) in layout.items()}
        # Fill the canvas; height is stretched at most twice as much as width.
        middle, half = zip(*(((max(v) + min(v)) / 2, (max(v) - min(v)) / 2)
                             for v in zip(*layout.values(), strict=True)), strict=True)
        height = max(half[1], half[0] / 2)
        layout = {n: ((x - middle[0]) / half[0], (y - middle[1]) / height) for n, (x, y) in layout.items()}
        positions = {**(positions or {}), **layout}
        frames.append({
            "start": start.isoformat(),
            "end": end.isoformat(),
            "nodes": [[*(round(v, 4) for v in positions.get(n, (0.0, 0.0))), int(n in layout)]
                      for n in [*members, HUB]],
            "ties": [[members.index(a), members.index(b), w] for (a, b), w in sorted(ties.items())],
            "partner": [counts.get(m, (0, 0))[0] for m in members],
        })
    return frames


def build_coalition(connection: duckdb.DuckDBPyConnection) -> dict:
    accounts = {
        row[0]: dict(zip(("handle", "name", "club", "party"), row[1:], strict=True))
        for row in connection.execute(
            "SELECT twitter_account_id, screen_name, coalesce(historical_person_name, screen_name), "
            "historical_club, historical_subparty FROM accounts ORDER BY 1"
        ).fetchall()
    }
    by_handle = {a["handle"]: account_id for account_id, a in accounts.items()}
    party_ids = {account_id for account_id, a in accounts.items() if a["party"] == PARTY}
    if party_ids != {by_handle.get(handle) for handle in OUTCOMES}:
        raise ValueError("OUTCOMES must cover exactly the party's accounts in the archive")
    members = [by_handle[handle] for handle in OUTCOMES]
    outcome = {by_handle[handle]: value for handle, value in OUTCOMES.items()}
    leavers = {m for m in members if outcome[m] == LEFT}
    expelled = {m for m in members if outcome[m] == EXPELLED}

    retweets = load_club_retweets(connection, ARCHIVE_START, STORY_END)

    timeline = [
        [members.index(r.source), (r.day - ARCHIVE_START).days, int(r.to_partner)]
        for r in retweets if r.source in leavers
    ]
    last_partner_day = max(r.day for r in retweets if r.source in leavers and r.to_partner and r.day < BREAK)
    after = [r for r in retweets if r.source in leavers and last_partner_day < r.day < BREAK]
    before = [r for r in retweets if r.source in leavers and r.day <= last_partner_day]

    # The other direction: partners retweeting the five.
    received = [r.day for r in retweets if r.to_partner and r.target in leavers and r.day < BREAK]

    parties = smaller_party_members(accounts)
    alarm = []
    for end in month_starts(FIRST_FRAME, BREAK):
        counts = partner_counts(retweets, end - WINDOW, end)
        checked, silent = silent_accounts(counts, parties, MIN_RETWEETS)
        alarm.append({
            "end": end.isoformat(),
            "checked": len(checked),
            "silent": sorted(
                ({"name": accounts[a]["name"], "party": parties[a], "left": a in leavers,
                  "retweets": counts[a][1]} for a in silent),
                key=lambda row: (not row["left"], row["name"])),
        })

    split = rank_split(tie_weights(retweets, members, FIRST_EXPULSION - WINDOW, FIRST_EXPULSION), expelled)
    return {
        "members": [{"name": accounts[m]["name"], "handle": accounts[m]["handle"], "outcome": outcome[m]}
                    for m in members],
        "origin": ARCHIVE_START.isoformat(),
        "story_end": STORY_END.isoformat(),
        "frames": network_frames(retweets, members, by_handle["Jaroslaw_Gowin"]),
        "timeline": timeline,
        "silence": {
            "last_partner_retweet": last_partner_day.isoformat(),
            "days_before_break": (BREAK - last_partner_day).days,
            "before": [sum(r.to_partner for r in before), len(before)],
            "after": [sum(r.to_partner for r in after), len(after)],
            "received": [sum(d <= last_partner_day for d in received), sum(d > last_partner_day for d in received)],
        },
        "alarm": alarm,
        "expulsion": {"rank": split.rank, "of": len(split.scores)},
    }
