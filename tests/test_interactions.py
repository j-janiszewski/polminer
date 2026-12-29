from datetime import date

import pytest

from polminer.transforms import (
    AnalysisSpec,
    aggregate_club_flows,
    aggregate_interactions,
    build_interaction_graph,
    summarize_graph,
)

DEFAULT_TIES = {
    ("anna", "adam"): 3,
    ("adam", "anna"): 1,
    ("anna", "beata"): 1,
    ("beata", "bartek"): 1,
    ("bartek", "nolabel"): 1,
}


def ties(connection, **filters):
    edges = aggregate_interactions(connection, AnalysisSpec(**filters))
    return {(edge.source_account_id, edge.target_account_id): edge.weight for edge in edges}


def test_default_ties_exclude_self_interactions_and_external_accounts(db):
    assert ties(db) == DEFAULT_TIES


def test_self_interactions_can_be_included(db):
    assert ties(db, include_self_interactions=True) == DEFAULT_TIES | {
        ("anna", "anna"): 2, ("beata", "beata"): 1,
    }


def test_external_accounts_can_be_included(db):
    assert ties(db, registered_accounts_only=False) == DEFAULT_TIES | {("beata", "outsider"): 1}


def test_edges_keep_counts_per_interaction_type(db):
    edge = next(e for e in aggregate_interactions(db, AnalysisSpec())
                if (e.source_account_id, e.target_account_id) == ("anna", "adam"))
    assert edge.interaction_counts == {"retweet": 2, "reply": 1}


def test_date_bounds_are_inclusive(db):
    # Events sit at the first second of 1 January and the last second of 10 January;
    # the bartek -> nolabel quote falls at midnight on the 11th, just outside.
    selected = ties(db, start_date=date(2020, 1, 1), end_date=date(2020, 1, 10))
    assert selected == {pair: n for pair, n in DEFAULT_TIES.items() if pair != ("bartek", "nolabel")}


def test_filter_by_interaction_type(db):
    assert ties(db, interaction_types=("reply",)) == {("anna", "adam"): 1, ("anna", "beata"): 1}


def test_filter_by_club_requires_both_ends(db):
    assert ties(db, club_field="historical_club", club_labels=("Lewica",)) == {
        ("anna", "adam"): 3, ("adam", "anna"): 1,
    }


def test_filter_by_account_ids_requires_both_ends(db):
    assert ties(db, account_ids=("anna", "beata")) == {("anna", "beata"): 1}


def test_filter_by_source_artifact(db):
    # Odd-numbered fixture tweets come from archive-a.
    assert ties(db, source_artifacts=("archive-a",)) == {
        ("anna", "adam"): 2, ("anna", "beata"): 1, ("bartek", "nolabel"): 1,
    }


def test_minimum_weight(db):
    assert ties(db, min_weight=2) == {("anna", "adam"): 3}


@pytest.mark.parametrize("include_self", [False, True])
def test_mutual_ties_sum_both_directions_and_never_include_self(db, include_self):
    assert ties(db, edge_mode="mutual", include_self_interactions=include_self) == {("adam", "anna"): 4}


def test_graph_summary_and_isolates(db):
    graph = build_interaction_graph(db, AnalysisSpec())
    assert summarize_graph(graph) == {
        "directed": True, "vertices": 5, "edges": 5, "weight_sum": 7, "isolates": 0,
    }
    with_isolates = build_interaction_graph(db, AnalysisSpec(), include_isolates=True)
    assert set(with_isolates) - set(graph) == {"celina"}


def test_club_flows_match_graph_total(db):
    graph = build_interaction_graph(db, AnalysisSpec())
    flows = aggregate_club_flows(graph)
    assert {(f["source"], f["target"], f["type"]): f["count"] for f in flows} == {
        ("Lewica", "Lewica", "retweet"): 3,
        ("Lewica", "Lewica", "reply"): 1,
        ("Lewica", "Zjednoczona Prawica", "reply"): 1,
        ("Zjednoczona Prawica", "Zjednoczona Prawica", "retweet"): 1,
        ("Zjednoczona Prawica", "No historical label", "quote"): 1,
    }
    assert sum(f["count"] for f in flows) == summarize_graph(graph)["weight_sum"]


@pytest.mark.parametrize("filters", [
    {"interaction_types": ()},
    {"interaction_types": ("like",)},
    {"start_date": date(2020, 2, 1), "end_date": date(2020, 1, 1)},
    {"club_labels": ("Lewica",)},
    {"club_field": "historical_club"},
    {"min_weight": 0},
])
def test_invalid_specs_are_rejected(filters):
    with pytest.raises(ValueError):
        AnalysisSpec(**filters)
