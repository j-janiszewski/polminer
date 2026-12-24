#!/usr/bin/env python3
"""Rebuild the seminar's Lewica interaction graph from the consolidated baseline."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import networkx as nx


HISTORICAL_SOURCE = "polminer-website-master/data/tweets"
START_DATE = "2019-11-12"
END_DATE = "2020-07-31"
ARCHIVED_GRAPH = {"vertices": 38, "edges": 229, "weight_sum": 3817}


def load_records(path: Path):
    with path.open(encoding="utf-8") as source:
        for line in source:
            line = line.strip().rstrip(",")
            if line and line not in ("[", "]"):
                yield json.loads(line)


def main() -> None:
    parser = argparse.ArgumentParser()
    project_root = Path(__file__).resolve().parents[2]
    baseline_dir = os.environ.get("POLMINER_BASELINE_DIR")
    if baseline_dir:
        default_baseline = Path(baseline_dir).expanduser()
    elif (project_root / "data/baseline/tweets.json").exists():
        default_baseline = project_root / "data/baseline"
    else:
        default_baseline = project_root.parent / "data/baseline"
    parser.add_argument(
        "--baseline",
        type=Path,
        default=default_baseline / "tweets.json",
    )
    parser.add_argument(
        "--accounts",
        type=Path,
        default=default_baseline / "accounts_clubs.json",
    )
    parser.add_argument(
        "--reference",
        type=Path,
        default=project_root / "references/seminar_clusters.json",
    )
    args = parser.parse_args()

    account_doc = json.loads(args.accounts.read_text(encoding="utf-8"))
    members = {
        handle
        for account in account_doc["accounts"]
        if account.get("historical_club") == "Lewica"
        for handle in account.get("historical_screen_names", [])
        if handle
    }

    directed = Counter()
    historical_rows = 0
    interaction_events = Counter()
    for row in load_records(args.baseline):
        if HISTORICAL_SOURCE not in row.get("_source_artifacts", []):
            continue
        historical_rows += 1
        day = (row.get("created_at_iso") or "")[:10]
        if not START_DATE <= day <= END_DATE:
            continue

        source = row.get("screen_name")
        if source not in members:
            continue

        targets = []
        if row.get("is_retweet") is True:
            targets.append(("retweet", row.get("retweet_screen_name")))
        targets.append(("reply", row.get("reply_to_screen_name")))
        if row.get("is_quote") is True:
            targets.append(("quote", row.get("quoted_screen_name")))

        for kind, target in targets:
            if target in members and target != source:
                directed[(source, target)] += 1
                interaction_events[kind] += 1

    graph = nx.Graph()
    for source, target in directed:
        if source < target and directed.get((target, source), 0):
            graph.add_edge(
                source,
                target,
                weight=directed[(source, target)] + directed[(target, source)],
            )

    communities = [
        set(group)
        for group in nx.community.greedy_modularity_communities(graph, weight="weight")
    ]
    actual_partition = {frozenset(group) for group in communities}
    reference_doc = json.loads(args.reference.read_text(encoding="utf-8"))
    expected_partition = {
        frozenset(group) for group in reference_doc["clusters"].values()
    }
    account_by_handle = {
        handle: account
        for account in account_doc["accounts"]
        for handle in account.get("historical_screen_names", [])
        if handle
    }
    cluster_composition = {
        cluster_id: dict(
            sorted(
                Counter(
                    account_by_handle[handle].get("historical_subparty")
                    for handle in handles
                ).items()
            )
        )
        for cluster_id, handles in reference_doc["clusters"].items()
    }

    weight_sum = sum(data["weight"] for _, _, data in graph.edges(data=True))
    graph_summary = {
        "vertices": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "weight_sum": weight_sum,
    }
    result = {
        "period": {"start": START_DATE, "end": END_DATE},
        "historical_rds_rows_in_baseline": historical_rows,
        "lewica_accounts_with_twitter_handles": len(members),
        "interaction_events_by_type": dict(interaction_events),
        "directed_pairs": len(directed),
        "reconstructed_mutual_graph": graph_summary,
        "archived_seminar_graph": ARCHIVED_GRAPH,
        "graph_summary_exact_match": graph_summary == ARCHIVED_GRAPH,
        "greedy_modularity_community_sizes": sorted(
            (len(group) for group in communities), reverse=True
        ),
        "reference_community_sizes": sorted(
            (len(group) for group in expected_partition), reverse=True
        ),
        "community_membership_exact_match": actual_partition == expected_partition,
        "reference_cluster_subparty_composition": cluster_composition,
        "modularity": nx.community.modularity(graph, communities, weight="weight"),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
