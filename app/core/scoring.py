from __future__ import annotations

from typing import Dict, List

from app.config import ScoreWeights
from app.models.schemas import SegmentFeatures, SegmentScore, VideoSegment


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else float(x)


def total_score(features: SegmentFeatures, w: ScoreWeights) -> float:
    if features.reject_reason is not None:
        return 0.0
    s = (
        w.motion * clamp01(features.motion_score)
        + w.face * clamp01(features.face_score)
        + w.brightness * clamp01(features.brightness_score)
        + w.sharpness * clamp01(features.sharpness_score)
        + w.stability * clamp01(features.stability_score)
    )
    return clamp01(s)


def score_segments(
    segments: List[VideoSegment], features_by_id: Dict[str, SegmentFeatures], w: ScoreWeights
) -> List[SegmentScore]:
    out: List[SegmentScore] = []
    for seg in segments:
        feats = features_by_id.get(seg.segment_id, SegmentFeatures(reject_reason="missing_features"))
        out.append(SegmentScore(segment=seg, features=feats, total_score=total_score(feats, w)))
    return out

