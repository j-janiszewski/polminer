"""Generate rolling-window graph frames for temporal interaction visuals."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import duckdb

from polminer.transforms.interactions import _event_filter
from polminer.transforms.specs import AnalysisSpec


@dataclass(frozen=True)
class TemporalEdge:
    """One directed tie's currently alive events in a temporal frame."""

    source_account_id: str
    target_account_id: str
    weight: int
    interaction_counts: dict[str, int]


@dataclass(frozen=True)
class TemporalFrame:
    """A graph snapshot evaluated at the end of one calendar day."""

    frame_date: date
    active_event_count: int
    edges: tuple[TemporalEdge, ...]


def _frame_dates(start_date: date, end_date: date, step_days: int, max_frames: int) -> list[date]:
    dates: list[date] = []
    frame_date = start_date
    while frame_date <= end_date:
        dates.append(frame_date)
        if len(dates) > max_frames:
            raise ValueError(f"Frame count exceeds max_frames={max_frames}; increase step_days or max_frames")
        frame_date += timedelta(days=step_days)
    if dates[-1] != end_date:
        dates.append(end_date)
    if len(dates) > max_frames:
        raise ValueError(f"Frame count exceeds max_frames={max_frames}; increase step_days or max_frames")
    return dates


def generate_temporal_frames(
    connection: duckdb.DuckDBPyConnection,
    spec: AnalysisSpec,
    *,
    ttl_days: int = 60,
    step_days: int = 7,
    max_frames: int = 2_000,
) -> list[TemporalFrame]:
    """Build snapshots where each event contributes for ``ttl_days`` after it.

    A frame represents the end of its calendar date. Events with timestamps in
    the half-open interval ``[frame_end - TTL, frame_end)`` are alive and count
    toward their directed edge. The TTL is an analysis/display assumption, not
    a duration recorded by Twitter. Frame dates use ``spec``'s inclusive date
    bounds; if a bound is absent, the observed filtered event range is used.
    """
    if ttl_days < 1:
        raise ValueError("ttl_days must be at least 1")
    if step_days < 1:
        raise ValueError("step_days must be at least 1")
    if max_frames < 1:
        raise ValueError("max_frames must be at least 1")
    if spec.edge_mode != "directed":
        raise ValueError("TTL frames currently require edge_mode='directed'")

    where, filter_params = _event_filter(spec)
    from_sql = """
        FROM interaction_events e
        JOIN tweets tw USING (tweet_id)
        LEFT JOIN accounts s ON s.twitter_account_id = e.source_account_id
        LEFT JOIN accounts t ON t.twitter_account_id = e.target_account_id
        WHERE {where} AND TRY_CAST(e.created_at_iso AS TIMESTAMP) IS NOT NULL
    """.format(where=where)
    bounds = connection.execute(
        "SELECT min(TRY_CAST(e.created_at_iso AS TIMESTAMP)), "
        "max(TRY_CAST(e.created_at_iso AS TIMESTAMP)) " + from_sql,
        filter_params,
    ).fetchone()
    if bounds is None or bounds[0] is None or bounds[1] is None:
        raise ValueError("No valid interaction events match this analysis spec")

    first_date = spec.start_date or bounds[0].date()
    last_date = spec.end_date or bounds[1].date()
    if first_date > last_date:
        raise ValueError("The analysis date range contains no interaction events")
    frame_dates = _frame_dates(first_date, last_date, step_days, max_frames)

    rows = connection.execute(
        """
        WITH filtered_events AS (
            SELECT TRY_CAST(e.created_at_iso AS TIMESTAMP) AS event_time,
                   e.source_account_id, e.target_account_id, e.interaction_type
            """ + from_sql + """
        ), frame_dates AS (
            SELECT CAST(UNNEST(?) AS DATE) AS frame_date
        )
        SELECT f.frame_date, e.source_account_id, e.target_account_id,
               e.interaction_type, count(*) AS event_count
        FROM filtered_events e
        CROSS JOIN frame_dates f
        WHERE e.event_time >= (f.frame_date + INTERVAL '1 day') - (? * INTERVAL '1 day')
          AND e.event_time < f.frame_date + INTERVAL '1 day'
        GROUP BY f.frame_date, e.source_account_id, e.target_account_id, e.interaction_type
        ORDER BY f.frame_date, e.source_account_id, e.target_account_id, e.interaction_type
        """,
        [*filter_params, frame_dates, ttl_days],
    ).fetchall()

    rows_by_date: dict[date, dict[tuple[str, str], dict[str, int]]] = {
        frame_date: defaultdict(dict) for frame_date in frame_dates
    }
    for frame_date, source_id, target_id, interaction_type, count in rows:
        rows_by_date[frame_date][(source_id, target_id)][interaction_type] = count

    frames: list[TemporalFrame] = []
    for frame_date in frame_dates:
        edges = tuple(
            TemporalEdge(
                source_account_id=source_id,
                target_account_id=target_id,
                weight=sum(counts.values()),
                interaction_counts=counts,
            )
            for (source_id, target_id), counts in sorted(rows_by_date[frame_date].items())
            if sum(counts.values()) >= spec.min_weight
        )
        frames.append(
            TemporalFrame(
                frame_date=frame_date,
                active_event_count=sum(edge.weight for edge in edges),
                edges=edges,
            )
        )
    return frames


def serialize_temporal_frames(frames: list[TemporalFrame]) -> list[dict[str, Any]]:
    """Return JSON-ready frame objects for a browser visualization."""
    return [
        {
            "date": frame.frame_date.isoformat(),
            "active_event_count": frame.active_event_count,
            "edges": [
                {
                    "source": edge.source_account_id,
                    "target": edge.target_account_id,
                    "weight": edge.weight,
                    "types": edge.interaction_counts,
                }
                for edge in frame.edges
            ],
        }
        for frame in frames
    ]
