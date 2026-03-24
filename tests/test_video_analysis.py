from __future__ import annotations

from pathlib import Path

from app.config import VideoAnalysisConfig
from app.core import video_analysis
from app.models.schemas import SegmentFeatures, VideoSegment


def test_split_into_segments_uses_analysis_stride(monkeypatch) -> None:
    monkeypatch.setattr(video_analysis, "probe_duration_seconds", lambda _: 2.0)

    segments = video_analysis.split_into_segments(
        Path("sample.mp4"),
        VideoAnalysisConfig(segment_seconds=1.0, analysis_stride_seconds=0.5, max_segments_per_video=10),
    )

    starts = [seg.start_sec for seg in segments]
    assert starts[:4] == [0.0, 0.5, 1.0, 1.5]
    assert all(seg.source_duration_sec == 2.0 for seg in segments)


def test_apply_reject_rules_rejects_static_segment() -> None:
    segment = VideoSegment(
        segment_id="seg",
        source_path="clip.mp4",
        start_sec=0.5,
        end_sec=1.5,
        source_duration_sec=3.0,
    )
    feats = video_analysis._apply_reject_rules(
        segment,
        VideoAnalysisConfig(reject_static_threshold=0.20),
        motion_score=0.10,
        face_score=0.0,
        brightness_score=0.5,
        sharpness_score=0.8,
        stability_score=0.9,
        contrast_score=0.5,
        exposure_score=1.0,
        shake_score=0.9,
        transition_score=0.9,
        black_ratio=0.0,
        white_ratio=0.0,
    )

    assert feats.reject_reason == "too_static"


def test_apply_reject_rules_rejects_overexposed_segment() -> None:
    segment = VideoSegment(
        segment_id="seg",
        source_path="clip.mp4",
        start_sec=0.5,
        end_sec=1.5,
        source_duration_sec=3.0,
    )
    feats = video_analysis._apply_reject_rules(
        segment,
        VideoAnalysisConfig(reject_white_ratio_threshold=0.20),
        motion_score=0.5,
        face_score=0.0,
        brightness_score=0.97,
        sharpness_score=0.8,
        stability_score=0.5,
        contrast_score=0.5,
        exposure_score=0.1,
        shake_score=0.9,
        transition_score=0.9,
        black_ratio=0.0,
        white_ratio=0.35,
    )

    assert feats.reject_reason == "overexposed"


def test_apply_reject_rules_rejects_low_contrast_before_shake() -> None:
    segment = VideoSegment(
        segment_id="seg",
        source_path="clip.mp4",
        start_sec=0.5,
        end_sec=1.5,
        source_duration_sec=3.0,
    )
    feats = video_analysis._apply_reject_rules(
        segment,
        VideoAnalysisConfig(reject_low_contrast_threshold=0.25, reject_shake_threshold=0.50),
        motion_score=0.5,
        face_score=0.0,
        brightness_score=0.5,
        sharpness_score=0.8,
        stability_score=0.5,
        contrast_score=0.10,
        exposure_score=0.9,
        shake_score=0.20,
        transition_score=0.9,
        black_ratio=0.0,
        white_ratio=0.0,
    )

    assert feats.reject_reason == "low_contrast"


def test_apply_reject_rules_rejects_transition_unstable_segment() -> None:
    segment = VideoSegment(
        segment_id="seg",
        source_path="clip.mp4",
        start_sec=0.5,
        end_sec=1.5,
        source_duration_sec=3.0,
    )
    feats = video_analysis._apply_reject_rules(
        segment,
        VideoAnalysisConfig(reject_transition_threshold=0.40),
        motion_score=0.5,
        face_score=0.0,
        brightness_score=0.5,
        sharpness_score=0.8,
        stability_score=0.5,
        contrast_score=0.5,
        exposure_score=0.9,
        shake_score=0.8,
        transition_score=0.15,
        black_ratio=0.0,
        white_ratio=0.0,
    )

    assert feats.reject_reason == "transition_unstable"


def test_compute_segment_features_uses_cache(monkeypatch, tmp_path: Path) -> None:
    source_path = tmp_path / "clip.mp4"
    source_path.write_bytes(b"video")
    seg = VideoSegment(
        segment_id="clip_00000",
        source_path=source_path.as_posix(),
        start_sec=0.0,
        end_sec=1.0,
        source_duration_sec=2.0,
    )

    class DummyCv:
        pass

    monkeypatch.setattr(video_analysis, "_try_import_cv2", lambda: video_analysis._CvBackend(cv2=DummyCv()))
    monkeypatch.setattr(video_analysis, "_try_import_mediapipe_face", lambda: None)

    call_count = {"count": 0}

    def fake_compute(source_segments, cfg, *, cv2, face_backend):
        call_count["count"] += 1
        return {source_segments[0].segment_id: SegmentFeatures(motion_score=0.5)}

    monkeypatch.setattr(video_analysis, "_compute_features_for_video_cv2", fake_compute)

    cfg = VideoAnalysisConfig(enable_feature_cache=True)
    cache_dir = tmp_path / "cache"

    first = video_analysis.compute_segment_features([seg], cfg, cache_dir=cache_dir)
    second = video_analysis.compute_segment_features([seg], cfg, cache_dir=cache_dir)

    assert call_count["count"] == 1
    assert first[seg.segment_id].motion_score == 0.5
    assert second[seg.segment_id].motion_score == 0.5
