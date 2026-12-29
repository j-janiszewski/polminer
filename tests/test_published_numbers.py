"""Check published figures against the full local archive.

The 1.9 GB baseline is not in Git, so these tests skip in CI.
"""

from datetime import date

import duckdb
import pytest

from polminer.data_layer import DEFAULT_DATABASE
from polminer.transforms import AnalysisSpec, build_interaction_graph, summarize_graph

pytestmark = pytest.mark.skipif(not DEFAULT_DATABASE.is_file(), reason="full local database not built")
PERIOD = {"start_date": date(2019, 9, 1), "end_date": date(2020, 6, 28)}


@pytest.fixture
def archive():
    with duckdb.connect(str(DEFAULT_DATABASE), read_only=True) as connection:
        yield connection


def test_whole_parliament_network(archive):
    assert summarize_graph(build_interaction_graph(archive, AnalysisSpec(**PERIOD))) == {
        "directed": True, "vertices": 357, "edges": 8874, "weight_sum": 53424, "isolates": 0,
    }


def test_archived_lewica_network_is_reproduced(archive):
    spec = AnalysisSpec(
        **PERIOD,
        interaction_types=("retweet", "reply"),
        source_artifacts=("polminer-website-master/data/tweets",),
        club_field="historical_club",
        club_labels=("Lewica",),
        edge_mode="mutual",
    )
    assert summarize_graph(build_interaction_graph(archive, spec)) == {
        "directed": False, "vertices": 38, "edges": 229, "weight_sum": 3817, "isolates": 0,
    }
