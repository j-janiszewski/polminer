"""Data for the opening of the page: from one retweet to a map of parliament."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date

import duckdb
import networkx as nx

from polminer.transforms import AnalysisSpec, aggregate_club_flows, build_interaction_graph

START, END = date(2019, 9, 1), date(2020, 6, 28)
UNLABELED = "No historical label"


def _layout(graph: nx.Graph) -> dict[str, tuple[float, float]]:
    """Place accounts by their ties alone, scaled to roughly [-1, 1]."""
    ties = nx.Graph()
    ties.add_nodes_from(graph)
    ties.add_weighted_edges_from((a, b, math.log1p(d["weight"])) for a, b, d in graph.edges(data=True))
    raw = nx.spring_layout(ties, k=0.16, iterations=250, seed=17)
    centre = [sorted(p[i] for p in raw.values())[len(raw) // 2] for i in (0, 1)]
    offsets = {n: (float(x - centre[0]), float(y - centre[1])) for n, (x, y) in raw.items()}
    # Weakly tied accounts land far out. Compress them so the dense middle stays readable.
    typical = sorted(math.hypot(*p) for p in offsets.values())[int(len(offsets) * 0.9)] or 1.0
    result = {}
    for node, (x, y) in offsets.items():
        radius = math.hypot(x, y) / typical
        squeeze = math.tanh(radius) / radius / typical if radius else 0.0
        result[node] = (round(x * squeeze, 4), round(y * squeeze, 4))
    return result


def _party_match(graph: nx.Graph) -> tuple[int, int]:
    """How many labelled accounts sit in a detected group dominated by their own club."""
    matched = labelled = 0
    for group in nx.community.louvain_communities(graph, weight="weight", seed=17):
        clubs = Counter(club for n in group if (club := graph.nodes[n]["club"]) != UNLABELED)
        if clubs:
            matched += max(clubs.values())
            labelled += sum(clubs.values())
    return matched, labelled


def build_parliament(connection: duckdb.DuckDBPyConnection, example: tuple[str, str] | None = None) -> dict:
    """Return the whole-parliament map. ``example`` names the two handles used to explain a tie."""
    directed = build_interaction_graph(connection, AnalysisSpec(start_date=START, end_date=END))
    names = dict(connection.execute(
        "SELECT twitter_account_id, coalesce(historical_person_name, screen_name) FROM accounts"
    ).fetchall())

    weights: Counter[tuple[str, str]] = Counter()
    for source, target, attrs in directed.edges(data=True):
        weights[tuple(sorted((source, target)))] += attrs["weight"]
    # Sorted input keeps the layout and the groups identical between builds.
    graph = nx.Graph()
    for node in sorted(directed):
        graph.add_node(node, club=directed.nodes[node].get("historical_club") or UNLABELED,
                       handle=directed.nodes[node]["screen_name"])
    graph.add_weighted_edges_from((a, b, w) for (a, b), w in sorted(weights.items()))

    nodes = list(graph)
    index = {node: i for i, node in enumerate(nodes)}
    positions = _layout(graph)

    within: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for flow in aggregate_club_flows(directed, unlabeled=UNLABELED):
        within[flow["type"]][0] += flow["count"] * (flow["source"] == flow["target"] != UNLABELED)
        within[flow["type"]][1] += flow["count"]

    matched, labelled = _party_match(graph)
    by_handle = {graph.nodes[n]["handle"]: index[n] for n in nodes}
    return {
        "start": START.isoformat(),
        "end": END.isoformat(),
        "nodes": [[names[n], graph.nodes[n]["club"], *positions[n]] for n in nodes],
        "ties": [[index[a], index[b], w] for (a, b), w in sorted(weights.items())],
        "interactions": sum(weights.values()),
        "party_match": [matched, labelled],
        "within_club": dict(within),
        "example": [by_handle[handle] for handle in example] if example else None,
    }
