from __future__ import annotations

from pathlib import Path
from typing import Dict, Literal, Optional

import yaml
from pydantic import BaseModel, Field


class ScoreWeights(BaseModel):
    motion: float = 0.35
    face: float = 0.25
    brightness: float = 0.15
    sharpness: float = 0.15
    stability: float = 0.10


class VideoAnalysisConfig(BaseModel):
    segment_seconds: float = 1.0
    analysis_stride_seconds: float = 0.5
    sample_fps: float = 4.0
    max_segments_per_video: int = 600  # safety for long assets
    enable_face_detection: bool = False
    enable_feature_cache: bool = True

    reject_edge_margin_sec: float = 0.4
    reject_dark_threshold: float = 0.10  # normalized 0..1
    reject_bright_threshold: float = 0.95  # normalized 0..1
    reject_blur_threshold: float = 0.05  # normalized 0..1
    reject_static_threshold: float = 0.08  # normalized 0..1
    reject_low_contrast_threshold: float = 0.10  # normalized 0..1
    reject_shake_threshold: float = 0.20  # normalized 0..1
    reject_transition_threshold: float = 0.25  # normalized 0..1
    reject_black_ratio_threshold: float = 0.35  # normalized 0..1
    reject_white_ratio_threshold: float = 0.25  # normalized 0..1


class AudioAnalysisConfig(BaseModel):
    sample_rate: int = 22050
    hop_length: int = 512
    trim_start_sec: float = 0.0
    trim_end_sec: Optional[float] = None
    min_suggested_end_sec: float = 24.0
    enable_onset_profile_selection: bool = True


class EditorConfig(BaseModel):
    target_duration_sec: float = 30.0
    min_segment_sec: float = 0.5
    max_segment_sec: float = 3.0
    beats_per_cut: int = 4
    max_blocks_per_source: int = 1
    end_hold_sec: float = 0.35
    consecutive_same_source_penalty: float = 0.25
    recent_window: int = 2
    source_candidate_min_spacing_sec: float = 1.0


class ExportConfig(BaseModel):
    reencode: bool = True  # safer default for many mixed clips
    audio_fade_out_sec: float = 1.25
    music_volume: float = 1.0
    aspect_mode: Literal["horizontal", "vertical"] = "horizontal"
    output_fps: float = 30000 / 1001


class AppConfig(BaseModel):
    log_level: str = "INFO"

    input_videos_dir: str = "input/videos"
    input_music_path: str = "input/music/music.mp3"
    music_download_dir: str = "downloads/music"
    output_dir: str = "output"
    debug_dir: str = "debug"

    audio: AudioAnalysisConfig = Field(default_factory=AudioAnalysisConfig)
    video: VideoAnalysisConfig = Field(default_factory=VideoAnalysisConfig)
    scoring_weights: ScoreWeights = Field(default_factory=ScoreWeights)
    editor: EditorConfig = Field(default_factory=EditorConfig)
    export: ExportConfig = Field(default_factory=ExportConfig)

    extra: Dict[str, object] = Field(default_factory=dict)


def load_config(path: Path) -> AppConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(data)


def resolve_path(base_dir: Path, p: str) -> Path:
    pp = Path(p)
    return pp if pp.is_absolute() else (base_dir / pp).resolve()


def optional_path(base_dir: Path, p: Optional[str]) -> Optional[Path]:
    if not p:
        return None
    return resolve_path(base_dir, p)
