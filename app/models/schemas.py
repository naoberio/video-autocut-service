from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class AudioAnalysisResult(BaseModel):
    music_path: str
    sample_rate: int
    duration_sec: float
    bpm: float
    beat_times: List[float] = Field(default_factory=list)
    excitement: List[float] = Field(default_factory=list)  # 0..1 aligned to `beat_times`
    meta: Dict[str, object] = Field(default_factory=dict)


class VideoSegment(BaseModel):
    segment_id: str
    source_path: str
    start_sec: float
    end_sec: float
    source_duration_sec: float = 0.0

    @property
    def duration_sec(self) -> float:
        return max(0.0, self.end_sec - self.start_sec)


class SegmentFeatures(BaseModel):
    motion_score: float = 0.0
    face_score: float = 0.0
    brightness_score: float = 0.0
    sharpness_score: float = 0.0
    stability_score: float = 0.0
    contrast_score: float = 0.0
    exposure_score: float = 0.0
    shake_score: float = 0.0
    transition_score: float = 0.0
    black_ratio: float = 0.0
    white_ratio: float = 0.0
    reject_reason: Optional[str] = None


class SegmentScore(BaseModel):
    segment: VideoSegment
    features: SegmentFeatures
    total_score: float


class EditDecision(BaseModel):
    timeline: List[VideoSegment] = Field(default_factory=list)
    chosen_scores: List[SegmentScore] = Field(default_factory=list)
    target_duration_sec: float


class TimelineClip(BaseModel):
    clip_id: str
    source_segment_id: str
    source_path: str
    source_start_sec: float
    source_end_sec: float
    source_duration_sec: float = 0.0
    timeline_start_sec: float
    timeline_end_sec: float
    duration_sec: float
    auto_selected: bool = True


class TimelineSchema(BaseModel):
    target_duration_sec: float
    actual_duration_sec: float
    clips: List[TimelineClip] = Field(default_factory=list)


class DebugBundle(BaseModel):
    config_path: str
    audio: AudioAnalysisResult
    segments: List[VideoSegment]
    scores: List[SegmentScore]
    decision: EditDecision
    output_path: str
    mode: Literal["full", "dummy"]


def path_str(p: Path) -> str:
    return p.as_posix()
