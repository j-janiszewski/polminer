from parliament import build_parliament


def test_map_combines_directions_and_skips_isolated_accounts(db):
    page = build_parliament(db, ("anna", "adam"))
    names = [node[0] for node in page["nodes"]]
    # Celina never interacts, so there is nothing to place on the map.
    assert sorted(names) == ["adam", "anna", "bartek", "beata", "nolabel"]
    ties = {frozenset((names[a], names[b])): weight for a, b, weight in page["ties"]}
    assert ties[frozenset(("anna", "adam"))] == 4
    assert sum(ties.values()) == page["interactions"] == 7
    assert [names[i] for i in page["example"]] == ["anna", "adam"]


def test_within_club_counts_exclude_unlabelled_accounts(db):
    assert build_parliament(db)["within_club"] == {"retweet": [4, 4], "reply": [1, 2], "quote": [0, 1]}


def test_map_is_reproducible(db):
    assert build_parliament(db) == build_parliament(db)
