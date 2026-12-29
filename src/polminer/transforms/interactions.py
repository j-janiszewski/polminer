"""Filter tweet events and aggregate them into account-to-account ties."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import duckdb

from polminer.transforms.specs import AnalysisSpec


@dataclass
class InteractionEdge:
    """An aggregated tie with account metadata and per-type event counts."""

    source_account_id: str
    target_account_id: str
    weight: int
    interaction_counts: dict[str, int] = field(default_factory=dict)
    source_attributes: dict[str, Any] = field(default_factory=dict)
    target_attributes: dict[str, Any] = field(default_factory=dict)


def _account_attributes(row: tuple[Any, ...], offset: int) -> dict[str, Any]:
    keys = ("screen_name", "politician_id", "historical_club", "historical_subparty", "is_active")
    return dict(zip(keys, row[offset : offset + len(keys)], strict=True))


def _event_filter(spec: AnalysisSpec) -> tuple[str, list[Any]]:
    clauses = ["e.interaction_type IN (SELECT UNNEST(?))", "e.target_account_id IS NOT NULL"]
    params: list[Any] = [list(spec.interaction_types)]

    if spec.start_date is not None:
        clauses.append("e.created_at_iso >= ?")
        params.append(spec.start_date.isoformat())
    if spec.end_date is not None:
        clauses.append("e.created_at_iso < ?")
        params.append((spec.end_date + timedelta(days=1)).isoformat())
    if spec.account_ids:
        clauses.append("e.source_account_id IN (SELECT UNNEST(?))")
        clauses.append("e.target_account_id IN (SELECT UNNEST(?))")
        params.extend((list(spec.account_ids), list(spec.account_ids)))
    elif spec.registered_accounts_only:
        clauses.append("s.twitter_account_id IS NOT NULL")
        clauses.append("t.twitter_account_id IS NOT NULL")
    if not spec.include_self_interactions:
        clauses.append("e.source_account_id <> e.target_account_id")
    if spec.club_field is not None:
        field_name = spec.club_field
        clauses.append(f"s.{field_name} IN (SELECT UNNEST(?))")
        clauses.append(f"t.{field_name} IN (SELECT UNNEST(?))")
        params.extend((list(spec.club_labels), list(spec.club_labels)))
    if spec.source_artifacts:
        artifact_terms = []
        for artifact in spec.source_artifacts:
            artifact_terms.append("list_contains(json_extract(tw.payload, '$._source_artifacts')::VARCHAR[], ?)")
            params.append(artifact)
        clauses.append("(" + " OR ".join(artifact_terms) + ")")

    return " AND ".join(clauses), params


def aggregate_interactions(connection: duckdb.DuckDBPyConnection, spec: AnalysisSpec) -> list[InteractionEdge]:
    """Apply an analysis spec and aggregate matching events by account pair.

    In mutual mode, both directions must have at least one matching event. Their
    counts are combined into one undirected edge with a canonical ID ordering.
    """
    where, params = _event_filter(spec)

    query = """
        SELECT e.source_account_id, e.target_account_id, e.interaction_type, count(*) AS event_count,
               s.screen_name, s.politician_id, s.historical_club, s.historical_subparty, s.is_active,
               t.screen_name, t.politician_id, t.historical_club, t.historical_subparty, t.is_active
        FROM interaction_events e
        JOIN tweets tw USING (tweet_id)
        LEFT JOIN accounts s ON s.twitter_account_id = e.source_account_id
        LEFT JOIN accounts t ON t.twitter_account_id = e.target_account_id
        WHERE {where}
        GROUP BY e.source_account_id, e.target_account_id, e.interaction_type,
                 s.screen_name, s.politician_id, s.historical_club, s.historical_subparty, s.is_active,
                 t.screen_name, t.politician_id, t.historical_club, t.historical_subparty, t.is_active
    """.format(where=where)

    per_direction: dict[tuple[str, str], InteractionEdge] = {}
    for row in connection.execute(query, params).fetchall():
        source_id, target_id, interaction_type, count = row[:4]
        pair = (source_id, target_id)
        edge = per_direction.get(pair)
        if edge is None:
            edge = InteractionEdge(
                source_account_id=source_id,
                target_account_id=target_id,
                weight=0,
                source_attributes=_account_attributes(row, 4),
                target_attributes=_account_attributes(row, 9),
            )
            per_direction[pair] = edge
        edge.weight += count
        edge.interaction_counts[interaction_type] = count

    if spec.edge_mode == "directed":
        return sorted(
            (edge for edge in per_direction.values() if edge.weight >= spec.min_weight),
            key=lambda edge: (edge.source_account_id, edge.target_account_id),
        )

    mutual_edges: list[InteractionEdge] = []
    seen: set[tuple[str, str]] = set()
    for (source_id, target_id), forward in per_direction.items():
        pair = tuple(sorted((source_id, target_id)))
        if pair in seen or source_id == target_id:
            continue
        reverse = per_direction.get((target_id, source_id))
        if reverse is None:
            continue
        seen.add(pair)
        first_id, second_id = pair
        first, second = (
            (forward, reverse) if forward.source_account_id == first_id else (reverse, forward)
        )
        counts: dict[str, int] = defaultdict(int)
        for edge in (first, second):
            for kind, count in edge.interaction_counts.items():
                counts[kind] += count
        mutual_edges.append(
            InteractionEdge(
                source_account_id=first_id,
                target_account_id=second_id,
                weight=first.weight + second.weight,
                interaction_counts=dict(counts),
                source_attributes=first.source_attributes,
                target_attributes=first.target_attributes,
            )
        )

    return sorted((edge for edge in mutual_edges if edge.weight >= spec.min_weight),
                  key=lambda edge: (edge.source_account_id, edge.target_account_id))
