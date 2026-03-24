from __future__ import annotations

from app.config import EditorConfig
from app.models.schemas import AudioAnalysisResult, SegmentFeatures, SegmentScore, VideoSegment
from app.core.editor import _BeatPlanItem, _dedupe_source_candidates, _snap_plan_to_onsets, select_timeline


def test_select_timeline_does_not_repeat_same_segment() -> None:
    audio = AudioAnalysisResult(
        music_path="music.mp3",
        sample_rate=22050,
        duration_sec=4.0,
        bpm=120.0,
        beat_times=[0.0, 1.0, 2.0, 3.0, 4.0],
        excitement=[0.5, 0.6, 0.7, 0.8],
    )
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    scores = [
        SegmentScore(
            segment=VideoSegment(
                segment_id=f"seg_{i}",
                source_path=f"clip_{i % 2}.mp4",
                start_sec=float(i),
                end_sec=float(i + 1),
                source_duration_sec=float(i + 2),
            ),
            features=features,
            total_score=0.8 - (i * 0.01),
        )
        for i in range(6)
    ]

    decision = select_timeline(audio, scores, EditorConfig(target_duration_sec=4.0, beats_per_cut=1))

    chosen_ids = [seg.segment_id for seg in decision.timeline]
    assert len(chosen_ids) == len(set(chosen_ids))


def test_select_timeline_fits_segment_length_to_beat_slot() -> None:
    audio = AudioAnalysisResult(
        music_path="music.mp3",
        sample_rate=22050,
        duration_sec=3.0,
        bpm=120.0,
        beat_times=[0.0, 0.8, 1.6],
        excitement=[0.5, 0.5],
    )
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    score = SegmentScore(
        segment=VideoSegment(
            segment_id="seg_0",
            source_path="clip.mp4",
            start_sec=0.0,
            end_sec=1.0,
            source_duration_sec=3.0,
        ),
        features=features,
        total_score=0.8,
    )

    decision = select_timeline(
        audio,
        [score],
        EditorConfig(target_duration_sec=1.2, min_segment_sec=0.5, max_segment_sec=1.0, beats_per_cut=1),
    )

    assert len(decision.timeline) == 1
    assert decision.timeline[0].duration_sec == 0.8


def test_select_timeline_prefers_earlier_segment_for_same_source() -> None:
    audio = AudioAnalysisResult(
        music_path="music.mp3",
        sample_rate=22050,
        duration_sec=1.0,
        bpm=120.0,
        beat_times=[0.0, 0.8],
        excitement=[1.0],
    )
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    scores = [
        SegmentScore(
            segment=VideoSegment(
                segment_id="late",
                source_path="clip.mp4",
                start_sec=1.0,
                end_sec=2.0,
                source_duration_sec=2.0,
            ),
            features=features,
            total_score=0.79,
        ),
        SegmentScore(
            segment=VideoSegment(
                segment_id="early",
                source_path="clip.mp4",
                start_sec=0.0,
                end_sec=1.0,
                source_duration_sec=2.0,
            ),
            features=features,
            total_score=0.80,
        ),
    ]

    decision = select_timeline(
        audio,
        scores,
        EditorConfig(target_duration_sec=0.8, min_segment_sec=0.5, max_segment_sec=1.0, beats_per_cut=1),
    )

    assert [seg.segment_id for seg in decision.timeline] == ["early"]


def test_select_timeline_can_use_multiple_segments_from_same_source_when_slots_need_it() -> None:
    audio = AudioAnalysisResult(
        music_path="music.mp3",
        sample_rate=22050,
        duration_sec=5.0,
        bpm=120.0,
        beat_times=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5],
        excitement=[1.0] * 9,
    )
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    scores = [
        SegmentScore(
            segment=VideoSegment(
                segment_id="clip_a_0",
                source_path="clip_a.mp4",
                start_sec=0.0,
                end_sec=1.0,
                source_duration_sec=5.0,
            ),
            features=features,
            total_score=0.95,
        ),
        SegmentScore(
            segment=VideoSegment(
                segment_id="clip_a_1",
                source_path="clip_a.mp4",
                start_sec=1.0,
                end_sec=2.0,
                source_duration_sec=5.0,
            ),
            features=features,
            total_score=0.90,
        ),
        SegmentScore(
            segment=VideoSegment(
                segment_id="clip_a_2",
                source_path="clip_a.mp4",
                start_sec=2.0,
                end_sec=3.0,
                source_duration_sec=5.0,
            ),
            features=features,
            total_score=0.85,
        ),
    ]

    decision = select_timeline(
        audio,
        scores,
        EditorConfig(target_duration_sec=4.0, beats_per_cut=4, min_segment_sec=0.5),
    )

    assert [seg.segment_id for seg in decision.timeline] == ["clip_a_0", "clip_a_1"]
    assert all(seg.duration_sec == 2.0 for seg in decision.timeline)


def test_select_timeline_skips_sources_that_cannot_cover_four_beats() -> None:
    audio = AudioAnalysisResult(
        music_path="music.mp3",
        sample_rate=22050,
        duration_sec=5.0,
        bpm=120.0,
        beat_times=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5],
        excitement=[1.0] * 5,
    )
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    scores = [
        SegmentScore(
            segment=VideoSegment(
                segment_id="short_clip",
                source_path="short.mp4",
                start_sec=0.0,
                end_sec=1.0,
                source_duration_sec=1.5,
            ),
            features=features,
            total_score=0.95,
        ),
        SegmentScore(
            segment=VideoSegment(
                segment_id="long_clip",
                source_path="long.mp4",
                start_sec=0.0,
                end_sec=1.0,
                source_duration_sec=4.0,
            ),
            features=features,
            total_score=0.80,
        ),
    ]

    decision = select_timeline(
        audio,
        scores,
        EditorConfig(target_duration_sec=2.0, beats_per_cut=4, min_segment_sec=0.5),
    )

    assert [seg.source_path for seg in decision.timeline] == ["long.mp4"]
    assert decision.timeline[0].duration_sec == 2.0


def test_select_timeline_keeps_one_clip_per_beat_slot_even_with_long_source() -> None:
    audio = AudioAnalysisResult(
        music_path="music.mp3",
        sample_rate=22050,
        duration_sec=8.0,
        bpm=120.0,
        beat_times=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
        excitement=[1.0] * 8,
    )
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    scores = [
        SegmentScore(
            segment=VideoSegment(
                segment_id="long_clip",
                source_path="long.mp4",
                start_sec=0.0,
                end_sec=1.0,
                source_duration_sec=5.0,
            ),
            features=features,
            total_score=0.9,
        )
    ]

    decision = select_timeline(audio, scores, EditorConfig(target_duration_sec=4.0, beats_per_cut=4, min_segment_sec=0.5))

    assert len(decision.timeline) == 1
    assert decision.timeline[0].duration_sec == 2.35


def test_snap_plan_to_onsets_adjusts_boundaries_within_window() -> None:
    cfg = EditorConfig(target_duration_sec=4.0, min_segment_sec=0.5, beats_per_cut=4)
    items = _snap_plan_to_onsets(
        [
            _BeatPlanItem(start_sec=0.53, end_sec=2.32, intensity=0.5),
            _BeatPlanItem(start_sec=2.32, end_sec=4.10, intensity=0.5),
        ],
        [0.50, 2.30, 4.08],
        cfg,
    )

    assert abs(items[0].start_sec - 0.50) < 1e-6
    assert abs(items[0].end_sec - 2.30) < 1e-6


def test_select_timeline_adds_small_hold_to_last_segment() -> None:
    audio = AudioAnalysisResult(
        music_path="music.mp3",
        sample_rate=22050,
        duration_sec=2.0,
        bpm=120.0,
        beat_times=[0.0, 0.5, 1.0, 1.5, 2.0],
        excitement=[0.7, 0.7, 0.7, 0.7],
        meta={"suggested_end_sec": 2.0},
    )
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    score = SegmentScore(
        segment=VideoSegment(
            segment_id="clip",
            source_path="clip.mp4",
            start_sec=0.0,
            end_sec=1.0,
            source_duration_sec=3.0,
        ),
        features=features,
        total_score=0.9,
    )

    decision = select_timeline(
        audio,
        [score],
        EditorConfig(target_duration_sec=2.0, beats_per_cut=4, max_blocks_per_source=1, end_hold_sec=0.35),
    )

    assert len(decision.timeline) == 1
    assert decision.timeline[0].duration_sec == 2.35


def test_dedupe_source_candidates_skips_nearby_windows_from_same_source() -> None:
    features = SegmentFeatures(
        motion_score=0.8,
        face_score=0.2,
        brightness_score=0.7,
        sharpness_score=0.7,
        stability_score=0.4,
    )
    scores = [
        SegmentScore(
            segment=VideoSegment(
                segment_id="a0",
                source_path="clip_a.mp4",
                start_sec=0.0,
                end_sec=1.0,
                source_duration_sec=5.0,
            ),
            features=features,
            total_score=0.95,
        ),
        SegmentScore(
            segment=VideoSegment(
                segment_id="a1",
                source_path="clip_a.mp4",
                start_sec=0.4,
                end_sec=1.4,
                source_duration_sec=5.0,
            ),
            features=features,
            total_score=0.93,
        ),
        SegmentScore(
            segment=VideoSegment(
                segment_id="a2",
                source_path="clip_a.mp4",
                start_sec=1.4,
                end_sec=2.4,
                source_duration_sec=5.0,
            ),
            features=features,
            total_score=0.90,
        ),
    ]

    deduped = _dedupe_source_candidates(scores, EditorConfig(source_candidate_min_spacing_sec=1.0))

    assert [score.segment.segment_id for score in deduped] == ["a0", "a2"]
