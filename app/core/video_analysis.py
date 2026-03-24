from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from app.config import VideoAnalysisConfig
from app.models.schemas import SegmentFeatures, VideoSegment
from app.utils.ffmpeg_utils import probe_duration_seconds
from app.utils.logger import get_logger


log = get_logger(__name__)

VideoAnalysisProgressCallback = Callable[[float, str, str], None]


@dataclass(frozen=True)
class _CvBackend:
    cv2: object


@dataclass(frozen=True)
class _FaceBackend:
    mp_face: object


def _try_import_cv2() -> Optional[_CvBackend]:
    try:
        import cv2  # type: ignore

        return _CvBackend(cv2=cv2)
    except Exception as e:
        log.warning("opencv import failed -> dummy video features: %s", e)
        return None


def _try_import_mediapipe_face() -> Optional[_FaceBackend]:
    try:
        import mediapipe as mp  # type: ignore

        return _FaceBackend(mp_face=mp.solutions.face_detection)
    except Exception as e:
        log.warning("mediapipe import failed -> face_score=0: %s", e)
        return None


def _feature_cache_key(video_path: Path, cfg: VideoAnalysisConfig) -> str:
    stat = video_path.stat()
    raw = "|".join(
        [
            video_path.resolve().as_posix(),
            str(int(stat.st_mtime_ns)),
            str(stat.st_size),
            f"{cfg.segment_seconds:.4f}",
            f"{cfg.analysis_stride_seconds:.4f}",
            f"{cfg.sample_fps:.4f}",
            str(int(cfg.max_segments_per_video)),
            str(bool(cfg.enable_face_detection)),
            f"{cfg.reject_edge_margin_sec:.4f}",
            f"{cfg.reject_dark_threshold:.4f}",
            f"{cfg.reject_bright_threshold:.4f}",
            f"{cfg.reject_blur_threshold:.4f}",
            f"{cfg.reject_static_threshold:.4f}",
            f"{cfg.reject_low_contrast_threshold:.4f}",
            f"{cfg.reject_shake_threshold:.4f}",
            f"{cfg.reject_transition_threshold:.4f}",
            f"{cfg.reject_black_ratio_threshold:.4f}",
            f"{cfg.reject_white_ratio_threshold:.4f}",
        ]
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _load_cached_features(
    source_path: Path,
    source_segments: List[VideoSegment],
    cfg: VideoAnalysisConfig,
    cache_dir: Optional[Path],
) -> Optional[Dict[str, SegmentFeatures]]:
    if cache_dir is None or not cfg.enable_feature_cache:
        return None
    cache_path = cache_dir / f"{_feature_cache_key(source_path, cfg)}.json"
    if not cache_path.exists():
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        cached = {
            seg_id: SegmentFeatures.model_validate(feat_payload)
            for seg_id, feat_payload in payload.get("features", {}).items()
        }
        segment_ids = {seg.segment_id for seg in source_segments}
        if set(cached.keys()) != segment_ids:
            return None
        log.info("video_features: cache hit (%s)", source_path.name)
        return cached
    except Exception as e:
        log.warning("video feature cache load failed for %s: %s", source_path.name, e)
        return None


def _save_cached_features(
    source_path: Path,
    source_segments: List[VideoSegment],
    cfg: VideoAnalysisConfig,
    cache_dir: Optional[Path],
    features: Dict[str, SegmentFeatures],
) -> None:
    if cache_dir is None or not cfg.enable_feature_cache:
        return
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{_feature_cache_key(source_path, cfg)}.json"
    segment_ids = {seg.segment_id for seg in source_segments}
    payload = {
        "source_path": source_path.as_posix(),
        "features": {
            seg_id: features[seg_id].model_dump(mode="json")
            for seg_id in segment_ids
            if seg_id in features
        },
    }
    cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def split_into_segments(video_path: Path, cfg: VideoAnalysisConfig) -> List[VideoSegment]:
    dur = probe_duration_seconds(video_path)
    if dur is None:
        # If ffprobe is missing/failed, we still create a few dummy segments to keep pipeline flowing.
        dur = cfg.segment_seconds * 10
        log.warning("duration unknown for %s -> dummy duration=%s", video_path.name, dur)

    segs: List[VideoSegment] = []
    seg_len = max(0.1, float(cfg.segment_seconds))
    stride = max(0.1, float(cfg.analysis_stride_seconds))
    max_count = int(cfg.max_segments_per_video)
    i = 0
    t = 0.0
    while t + 1e-6 < dur and i < max_count:
        start = float(t)
        end = float(min(dur, t + seg_len))
        segs.append(
            VideoSegment(
                segment_id=f"{video_path.stem}_{i:05d}",
                source_path=video_path.as_posix(),
                start_sec=start,
                end_sec=end,
                source_duration_sec=float(dur),
            )
        )
        i += 1
        t += stride

    return segs


def _normalize01(x: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.0
    return float(np.clip((x - lo) / (hi - lo), 0.0, 1.0))


def _build_segment_features(
    *,
    motion_score: float,
    face_score: float,
    brightness_score: float,
    sharpness_score: float,
    stability_score: float,
    contrast_score: float,
    exposure_score: float,
    shake_score: float,
    transition_score: float,
    black_ratio: float,
    white_ratio: float,
    reject_reason: Optional[str],
) -> SegmentFeatures:
    return SegmentFeatures(
        motion_score=motion_score,
        face_score=face_score,
        brightness_score=brightness_score,
        sharpness_score=sharpness_score,
        stability_score=stability_score,
        contrast_score=contrast_score,
        exposure_score=exposure_score,
        shake_score=shake_score,
        transition_score=transition_score,
        black_ratio=black_ratio,
        white_ratio=white_ratio,
        reject_reason=reject_reason,
    )


def _apply_reject_rules(
    segment: VideoSegment,
    cfg: VideoAnalysisConfig,
    *,
    motion_score: float,
    face_score: float,
    brightness_score: float,
    sharpness_score: float,
    stability_score: float,
    contrast_score: float,
    exposure_score: float,
    shake_score: float,
    transition_score: float,
    black_ratio: float,
    white_ratio: float,
) -> SegmentFeatures:
    reject_reason: Optional[str] = None
    if (
        segment.start_sec < cfg.reject_edge_margin_sec
        or (segment.source_duration_sec - segment.end_sec) < cfg.reject_edge_margin_sec
    ):
        reject_reason = "near_clip_edge"
    elif brightness_score < cfg.reject_dark_threshold or black_ratio > cfg.reject_black_ratio_threshold:
        reject_reason = "underexposed"
    elif brightness_score > cfg.reject_bright_threshold or white_ratio > cfg.reject_white_ratio_threshold:
        reject_reason = "overexposed"
    elif sharpness_score < cfg.reject_blur_threshold:
        reject_reason = "too_blurry"
    elif motion_score < cfg.reject_static_threshold:
        reject_reason = "too_static"
    elif contrast_score < cfg.reject_low_contrast_threshold:
        reject_reason = "low_contrast"
    elif shake_score < cfg.reject_shake_threshold:
        reject_reason = "too_shaky"
    elif transition_score < cfg.reject_transition_threshold:
        reject_reason = "transition_unstable"

    return _build_segment_features(
        motion_score=motion_score,
        face_score=face_score,
        brightness_score=brightness_score,
        sharpness_score=sharpness_score,
        stability_score=stability_score,
        contrast_score=contrast_score,
        exposure_score=exposure_score,
        shake_score=shake_score,
        transition_score=transition_score,
        black_ratio=black_ratio,
        white_ratio=white_ratio,
        reject_reason=reject_reason,
    )


def _compute_features_for_segment_cv2(
    segment: VideoSegment, cfg: VideoAnalysisConfig, *, cv2: object, face_backend: Optional[_FaceBackend]
) -> SegmentFeatures:
    return _compute_features_for_video_cv2([segment], cfg, cv2=cv2, face_backend=face_backend)[segment.segment_id]


def _compute_features_from_frames(
    *,
    segment: VideoSegment,
    cfg: VideoAnalysisConfig,
    smalls: List[np.ndarray],
    color_frames: List[np.ndarray],
    cv2: object,
    face_detector: Optional[object],
) -> SegmentFeatures:
    if len(smalls) < 2 or len(color_frames) < 2:
        return SegmentFeatures(reject_reason="too_few_frames")

    diffs = [float(np.mean(np.abs(smalls[i] - smalls[i - 1]))) for i in range(1, len(smalls))]
    motion_raw = float(np.mean(diffs))
    motion_score = _normalize01(motion_raw, 0.00, 0.20)

    brightness_raw = float(np.mean([np.mean(s) for s in smalls]))
    brightness_score = float(np.clip(brightness_raw, 0.0, 1.0))

    contrast_raw = float(np.mean([np.std(s) for s in smalls]))
    contrast_score = _normalize01(contrast_raw, 0.03, 0.25)

    black_ratio = float(np.mean([np.mean(s <= 0.03) for s in smalls]))
    white_ratio = float(np.mean([np.mean(s >= 0.97) for s in smalls]))
    exposure_penalty = max(
        _normalize01(black_ratio, 0.02, 0.40),
        _normalize01(white_ratio, 0.02, 0.30),
    )
    exposure_score = float(np.clip(1.0 - exposure_penalty, 0.0, 1.0))

    sharp_raws = []
    for s in smalls:
        lap = cv2.Laplacian((s * 255.0).astype(np.uint8), cv2.CV_64F)
        sharp_raws.append(float(lap.var()))
    sharp_raw = float(np.mean(sharp_raws))
    sharpness_score = _normalize01(sharp_raw, 5.0, 150.0)

    stability_score = float(np.clip(1.0 - motion_score, 0.0, 1.0))

    shift_magnitudes = []
    for prev_small, cur_small in zip(smalls[:-1], smalls[1:]):
        try:
            shift, _ = cv2.phaseCorrelate(prev_small.astype(np.float32), cur_small.astype(np.float32))
            shift_magnitudes.append(float(np.hypot(shift[0], shift[1])))
        except Exception:
            continue
    shake_raw = float(np.mean(shift_magnitudes)) if shift_magnitudes else 0.0
    shake_score = float(np.clip(1.0 - _normalize01(shake_raw, 1.5, 12.0), 0.0, 1.0))

    edge_diff = max(diffs[0], diffs[-1]) if diffs else 0.0
    mean_diff = float(np.mean(diffs)) if diffs else 0.0
    edge_motion_spike = edge_diff / max(mean_diff, 1e-6)
    edge_brightness_jump = max(
        abs(float(np.mean(smalls[1])) - float(np.mean(smalls[0]))),
        abs(float(np.mean(smalls[-1])) - float(np.mean(smalls[-2]))),
    )
    transition_penalty = max(
        _normalize01(edge_motion_spike, 1.8, 4.0),
        _normalize01(edge_brightness_jump, 0.08, 0.30),
    )
    transition_score = float(np.clip(1.0 - transition_penalty, 0.0, 1.0))

    face_score = 0.0
    if face_detector is not None:
        hits = 0
        checked = 0
        for f in color_frames[:: max(1, len(color_frames) // 3)]:
            rgb = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)
            res = face_detector.process(rgb)
            checked += 1
            if res and getattr(res, "detections", None):
                hits += 1
        if checked > 0:
            face_score = float(np.clip(hits / checked, 0.0, 1.0))

    return _apply_reject_rules(
        segment,
        cfg,
        motion_score=motion_score,
        face_score=face_score,
        brightness_score=brightness_score,
        sharpness_score=sharpness_score,
        stability_score=stability_score,
        contrast_score=contrast_score,
        exposure_score=exposure_score,
        shake_score=shake_score,
        transition_score=transition_score,
        black_ratio=black_ratio,
        white_ratio=white_ratio,
    )


def _compute_features_for_video_cv2(
    segments: List[VideoSegment],
    cfg: VideoAnalysisConfig,
    *,
    cv2: object,
    face_backend: Optional[_FaceBackend],
) -> Dict[str, SegmentFeatures]:
    if not segments:
        return {}

    cap = cv2.VideoCapture(segments[0].source_path)
    if not cap.isOpened():
        return {seg.segment_id: SegmentFeatures(reject_reason="video_open_failed") for seg in segments}

    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps or fps <= 0:
        fps = 30.0
    stride = max(1, int(round(fps / max(0.1, cfg.sample_fps))))
    sampled_times: List[float] = []
    sampled_smalls: List[np.ndarray] = []
    sampled_color_frames: List[np.ndarray] = []
    frame_idx = 0
    while True:
        ok, frame = cap.read()
        if not ok or frame is None:
            break
        if frame_idx % stride == 0:
            cur_sec = float(frame_idx / fps)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.resize(gray, (160, 90), interpolation=cv2.INTER_AREA)
            sampled_times.append(cur_sec)
            sampled_smalls.append(gray.astype(np.float32) / 255.0)
            sampled_color_frames.append(frame)
        frame_idx += 1
    cap.release()

    if len(sampled_smalls) < 2:
        return {seg.segment_id: SegmentFeatures(reject_reason="too_few_frames") for seg in segments}

    feats: Dict[str, SegmentFeatures] = {}
    time_arr = np.asarray(sampled_times, dtype=np.float32)
    face_detector = None
    if face_backend is not None:
        try:
            face_detector = face_backend.mp_face.FaceDetection(model_selection=0, min_detection_confidence=0.5)
        except Exception:
            face_detector = None
    for seg in segments:
        mask = (time_arr >= seg.start_sec - 1e-6) & (time_arr <= seg.end_sec + 1e-6)
        idxs = np.flatnonzero(mask).tolist()
        if len(idxs) < 2:
            feats[seg.segment_id] = SegmentFeatures(reject_reason="too_few_frames")
            continue
        seg_smalls = [sampled_smalls[idx] for idx in idxs]
        seg_color_frames = [sampled_color_frames[idx] for idx in idxs]
        feats[seg.segment_id] = _compute_features_from_frames(
            segment=seg,
            cfg=cfg,
            smalls=seg_smalls,
            color_frames=seg_color_frames,
            cv2=cv2,
            face_detector=face_detector,
        )
    if face_detector is not None:
        try:
            face_detector.close()
        except Exception:
            pass
    return feats


def compute_segment_features(
    segments: List[VideoSegment],
    cfg: VideoAnalysisConfig,
    *,
    cache_dir: Optional[Path] = None,
    progress_cb: Optional[VideoAnalysisProgressCallback] = None,
) -> Dict[str, SegmentFeatures]:
    cv_backend = _try_import_cv2()
    face_backend = _try_import_mediapipe_face() if cfg.enable_face_detection else None

    feats: Dict[str, SegmentFeatures] = {}
    if cv_backend is None:
        # Dummy features that still allow scoring & selection.
        for s in segments:
            feats[s.segment_id] = SegmentFeatures(
                motion_score=0.5,
                face_score=0.0,
                brightness_score=0.6,
                sharpness_score=0.5,
                stability_score=0.6,
                contrast_score=0.5,
                exposure_score=0.7,
                shake_score=0.7,
                transition_score=0.7,
                black_ratio=0.0,
                white_ratio=0.0,
                reject_reason=None,
            )
        return feats

    cv2 = cv_backend.cv2
    segments_by_source: Dict[str, List[VideoSegment]] = {}
    for seg in segments:
        segments_by_source.setdefault(seg.source_path, []).append(seg)

    processed = 0
    total_sources = max(1, len(segments_by_source))
    for source_index, (source_path, source_segments) in enumerate(segments_by_source.items(), start=1):
        source_path_obj = Path(source_path)
        if progress_cb:
            progress_cb(
                ((source_index - 1) / total_sources) * 100.0,
                "video_analysis",
                f"動画素材を解析しています ({source_index}/{total_sources})",
            )
        cached = _load_cached_features(source_path_obj, source_segments, cfg, cache_dir=cache_dir)
        if cached is not None:
            feats.update(cached)
            processed += len(source_segments)
            if progress_cb:
                progress_cb(
                    (source_index / total_sources) * 100.0,
                    "video_analysis",
                    f"動画素材を解析しています ({source_index}/{total_sources})",
                )
            continue
        try:
            source_feats = _compute_features_for_video_cv2(
                source_segments, cfg, cv2=cv2, face_backend=face_backend
            )
            feats.update(source_feats)
            _save_cached_features(source_path_obj, source_segments, cfg, cache_dir=cache_dir, features=source_feats)
            processed += len(source_segments)
            log.info(
                "video_features: %s/%s segments done (%s)",
                processed,
                len(segments),
                Path(source_path).name,
            )
            if progress_cb:
                progress_cb(
                    (source_index / total_sources) * 100.0,
                    "video_analysis",
                    f"動画素材を解析しています ({source_index}/{total_sources})",
                )
        except Exception as e:
            log.exception("segment feature failed: %s (%s)", source_path, e)
            for seg in source_segments:
                feats[seg.segment_id] = SegmentFeatures(reject_reason=f"error:{e}")

    return feats
