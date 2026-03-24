from __future__ import annotations

from app.core.timeline_schema import to_edit_decision, to_timeline_schema
from app.models.schemas import EditDecision, SegmentFeatures, SegmentScore, TimelineSchema, VideoSegment


def test_to_timeline_schema_builds_ui_friendly_clip_positions() -> None:
    seg_a = VideoSegment(
        segment_id="seg_a",
        source_path="clip_a.mp4",
        start_sec=1.0,
        end_sec=2.8,
        source_duration_sec=8.0,
    )
    seg_b = VideoSegment(
        segment_id="seg_b",
        source_path="clip_b.mp4",
        start_sec=3.5,
        end_sec=5.5,
        source_duration_sec=10.0,
    )
    features = SegmentFeatures(motion_score=0.5)
    decision = EditDecision(
        timeline=[seg_a, seg_b],
        chosen_scores=[
            SegmentScore(segment=seg_a, features=features, total_score=0.8),
            SegmentScore(segment=seg_b, features=features, total_score=0.7),
        ],
        target_duration_sec=10.0,
    )

    timeline = to_timeline_schema(decision)

    assert timeline.target_duration_sec == 10.0
    assert timeline.actual_duration_sec == seg_a.duration_sec + seg_b.duration_sec
    assert [clip.clip_id for clip in timeline.clips] == ["clip_0000", "clip_0001"]
    assert timeline.clips[0].source_segment_id == "seg_a"
    assert timeline.clips[0].timeline_start_sec == 0.0
    assert timeline.clips[0].timeline_end_sec == seg_a.duration_sec
    assert timeline.clips[1].timeline_start_sec == seg_a.duration_sec
    assert timeline.clips[1].timeline_end_sec == seg_a.duration_sec + seg_b.duration_sec
    assert timeline.clips[1].source_start_sec == 3.5
    assert timeline.clips[1].source_end_sec == 5.5


def test_to_timeline_schema_handles_empty_decision() -> None:
    timeline = to_timeline_schema(EditDecision(timeline=[], chosen_scores=[], target_duration_sec=30.0))

    assert timeline.target_duration_sec == 30.0
    assert timeline.actual_duration_sec == 0.0
    assert timeline.clips == []


def test_to_edit_decision_round_trips_clip_ranges() -> None:
    timeline = TimelineSchema(
        target_duration_sec=24.0,
        actual_duration_sec=3.0,
        clips=[
            {
                "clip_id": "clip_0000",
                "source_segment_id": "seg_a",
                "source_path": "clip_a.mp4",
                "source_start_sec": 1.0,
                "source_end_sec": 4.0,
                "source_duration_sec": 10.0,
                "timeline_start_sec": 0.0,
                "timeline_end_sec": 3.0,
                "duration_sec": 3.0,
                "auto_selected": True,
            }
        ],
    )

    decision = to_edit_decision(timeline)

    assert decision.target_duration_sec == 24.0
    assert len(decision.timeline) == 1
    assert decision.timeline[0].segment_id == "seg_a"
    assert decision.timeline[0].start_sec == 1.0
    assert decision.timeline[0].end_sec == 4.0
