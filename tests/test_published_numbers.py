"""Check published figures against the full local archive.

The 1.9 GB baseline is not in Git, so these tests skip in CI.
"""

from datetime import date, timedelta

import duckdb
import pytest
from coalition import build_coalition
from parliament import build_parliament

from polminer.data_layer import DEFAULT_DATABASE
from polminer.splits import load_club_retweets, partner_counts, rank_split, tie_weights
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


def test_porozumienie_leavers_stop_retweeting_partners(archive):
    handles = ["Jaroslaw_Gowin", "IwonaMichalek", "michalwypij", "MagdalenaSroka", "Stan_Bukowiec"]
    leavers = [row[0] for row in archive.execute(
        "SELECT twitter_account_id FROM accounts WHERE screen_name IN (SELECT UNNEST(?))", [handles]).fetchall()]
    retweets = load_club_retweets(archive, date(2019, 9, 1), date(2021, 8, 10))

    def totals(start, end):
        counts = partner_counts(retweets, start, end)
        return tuple(sum(counts.get(a, (0, 0))[i] for a in leavers) for i in (0, 1))

    assert totals(date(2019, 9, 1), date(2020, 11, 2)) == (66, 787)
    assert totals(date(2020, 11, 2), date(2021, 8, 10)) == (0, 383)


def test_expelled_mps_were_the_most_separate_trio(archive):
    members = dict(archive.execute(
        "SELECT screen_name, twitter_account_id FROM accounts "
        "WHERE historical_subparty = 'Porozumienie Jarosława Gowina'").fetchall())
    end = date(2021, 2, 5)
    start = end - timedelta(days=180)
    weights = tie_weights(load_club_retweets(archive, start, end), members.values(), start, end)
    split = rank_split(weights, [members[h] for h in ("KamilBortniczuk", "JacekZalek", "Cieslak_Mich")])
    assert (split.rank, len(split.scores)) == (1, 286)


def test_page_figures(archive):
    parliament = build_parliament(archive)
    assert (len(parliament["nodes"]), parliament["interactions"]) == (357, 53424)
    assert parliament["within_club"] == {
        "retweet": [44351, 44878], "quote": [3286, 4508], "reply": [1962, 4038],
    }
    # Community detection can shift slightly between NetworkX versions.
    matched, labelled = parliament["party_match"]
    assert matched / labelled > 0.95

    coalition = build_coalition(archive)
    assert coalition["silence"]["received"] == [45, 4]
    latest = coalition["alarm"][-1]
    assert (latest["checked"], len(latest["silent"]), sum(row["left"] for row in latest["silent"])) == (48, 7, 5)
