from datetime import date

import pytest

from polminer.transforms import AnalysisSpec, generate_temporal_frames


def frames_by_day(connection, **filters):
    spec = AnalysisSpec(start_date=date(2020, 1, 1), end_date=date(2020, 1, 6), **filters)
    frames = generate_temporal_frames(connection, spec, ttl_days=2, step_days=1)
    return {frame.frame_date.day: frame for frame in frames}


def test_events_appear_and_expire_with_the_ttl(db):
    frames = frames_by_day(db, interaction_types=("retweet",))
    # Retweets fall on 1, 2 and 4 January. With a two-day TTL, a frame covers
    # its own day and the previous one.
    assert {day: frame.active_event_count for day, frame in frames.items()} == {
        1: 1, 2: 2, 3: 1, 4: 1, 5: 1, 6: 0,
    }


def test_frames_exclude_self_interactions_by_default(db):
    assert frames_by_day(db, interaction_types=("reply",))[3].active_event_count == 1
    included = frames_by_day(db, interaction_types=("reply",), include_self_interactions=True)
    assert included[3].active_event_count == 3


def test_last_frame_always_covers_the_end_date(db):
    spec = AnalysisSpec(start_date=date(2020, 1, 1), end_date=date(2020, 1, 6))
    frames = generate_temporal_frames(db, spec, ttl_days=2, step_days=4)
    assert [frame.frame_date.day for frame in frames] == [1, 5, 6]


def test_frame_limit_is_enforced(db):
    with pytest.raises(ValueError, match="max_frames"):
        generate_temporal_frames(db, AnalysisSpec(), step_days=1, max_frames=3)
