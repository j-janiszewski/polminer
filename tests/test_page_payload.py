from visualization_prototypes.build import build_payload


def test_page_totals_agree_across_views(db):
    payload = build_payload(db)
    total = payload["totals"]["interaction_events"]
    assert total == 7
    assert sum(flow["count"] for flow in payload["flows"]) == total
    assert sum(edge["weight"] for edge in payload["edges"]) == total
    assert sum(node["in_weight"] for node in payload["nodes"]) == total
    assert all(edge["source"] != edge["target"] for edge in payload["edges"])
