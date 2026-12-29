"""Convert aggregated interaction ties to NetworkX graphs."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from typing import Any

import duckdb
import networkx as nx

from polminer.transforms.interactions import aggregate_interactions
from polminer.transforms.specs import AnalysisSpec


def _node_attributes(account_id: str, attributes: dict[str, Any]) -> dict[str, Any]:
    result = {"account_id": account_id, **attributes}
    result["screen_name"] = result.get("screen_name") or account_id
    result["known_account"] = result.get("politician_id") is not None or result.get("historical_club") is not None
    return result


def build_interaction_graph(
    connection: duckdb.DuckDBPyConnection,
    spec: AnalysisSpec,
    *,
    include_isolates: bool = False,
) -> nx.Graph | nx.DiGraph:
    """Build a directed or mutual NetworkX graph from a DuckDB data layer.

    By default, vertices are the endpoints of qualifying edges. Pass
    ``include_isolates=True`` to add every account in the spec's account/club scope.
    """
    edges = aggregate_interactions(connection, spec)
    graph: nx.Graph | nx.DiGraph = nx.DiGraph() if spec.edge_mode == "directed" else nx.Graph()
    graph.graph["analysis_spec"] = {
        **asdict(spec),
        "start_date": spec.start_date.isoformat() if spec.start_date else None,
        "end_date": spec.end_date.isoformat() if spec.end_date else None,
    }
    graph.graph["edge_mode"] = spec.edge_mode

    for edge in edges:
        graph.add_node(edge.source_account_id, **_node_attributes(edge.source_account_id, edge.source_attributes))
        graph.add_node(edge.target_account_id, **_node_attributes(edge.target_account_id, edge.target_attributes))
        graph.add_edge(
            edge.source_account_id,
            edge.target_account_id,
            weight=edge.weight,
            interaction_counts=edge.interaction_counts,
        )

    if include_isolates:
        clauses: list[str] = []
        params: list[Any] = []
        if spec.account_ids:
            clauses.append("twitter_account_id IN (SELECT UNNEST(?))")
            params.append(list(spec.account_ids))
        if spec.club_field is not None:
            clauses.append(f"{spec.club_field} IN (SELECT UNNEST(?))")
            params.append(list(spec.club_labels))
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        for row in connection.execute(
            "SELECT twitter_account_id, screen_name, politician_id, historical_club, "
            "historical_subparty, is_active FROM accounts" + where,
            params,
        ).fetchall():
            account_id = row[0]
            attrs = dict(zip(
                ("screen_name", "politician_id", "historical_club", "historical_subparty", "is_active"),
                row[1:], strict=True,
            ))
            graph.add_node(account_id, **_node_attributes(account_id, attrs))

    return graph


def aggregate_club_flows(
    graph: nx.DiGraph, *, unlabeled: str = "No historical label"
) -> list[dict[str, Any]]:
    """Count events from author club to target club, split by interaction type.

    Flows are derived from the graph so their total always equals its weight sum.
    """
    counts: Counter[tuple[str, str, str]] = Counter()
    for source, target, attrs in graph.edges(data=True):
        source_club = graph.nodes[source].get("historical_club") or unlabeled
        target_club = graph.nodes[target].get("historical_club") or unlabeled
        for kind, count in attrs["interaction_counts"].items():
            counts[(source_club, target_club, kind)] += count
    return [
        {"source": source, "target": target, "type": kind, "count": count}
        for (source, target, kind), count in sorted(counts.items())
    ]


def summarize_graph(graph: nx.Graph | nx.DiGraph) -> dict[str, Any]:
    """Return portable counts for reviewing an analysis result."""
    weights = [data["weight"] for _, _, data in graph.edges(data=True)]
    return {
        "directed": graph.is_directed(),
        "vertices": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "weight_sum": sum(weights),
        "isolates": nx.number_of_isolates(graph),
    }
