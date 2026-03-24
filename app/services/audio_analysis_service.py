from __future__ import annotations

from pathlib import Path

from app.config import load_config
from app.core.audio_analysis import analyze_audio, load_cached_audio_analysis, save_cached_audio_analysis
from app.services.project_service import get_project_music_file, load_project_state
from app.utils.logger import get_logger


log = get_logger(__name__)


def precompute_project_audio_analysis(
    project_root: Path,
    project_id: str,
    *,
    config_path: str = "config.yaml",
) -> None:
    try:
        state = load_project_state(project_root, project_id)
        if not state.music_path:
            return

        cfg = load_config((project_root / config_path).resolve())
        if state.music_trim_start_sec is not None:
            cfg.audio.trim_start_sec = state.music_trim_start_sec
        if state.music_trim_end_sec is not None:
            cfg.audio.trim_end_sec = state.music_trim_end_sec

        music_path = get_project_music_file(project_root, project_id)
        cache_dir = Path(state.debug_dir) / "audio_analysis_cache"
        cached = load_cached_audio_analysis(music_path, cfg.audio, cache_dir=cache_dir)
        if cached is not None:
            return

        result = analyze_audio(music_path, cfg.audio)
        save_cached_audio_analysis(music_path, cfg.audio, result, cache_dir=cache_dir)
        log.info("audio_analysis: precomputed cache for %s", project_id)
    except Exception as exc:
        log.warning("audio_analysis precompute failed for %s: %s", project_id, exc)
