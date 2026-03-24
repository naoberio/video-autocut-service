from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from app.config import AppConfig, load_config
from app.core.engine import render_from_timeline, run_pipeline
from app.models.api import AutoEditResponse
from app.models.schemas import TimelineSchema
from app.services.project_service import (
    ensure_project_media_local,
    get_project_music_file,
    get_project_timeline_file,
    load_project_state,
    update_project_artifacts,
    update_project_export_status,
)
from app.services.timeline_service import load_project_timeline, save_project_timeline
from app.utils.ffmpeg_utils import FFmpegCommandError, make_preview_video, probe_duration_seconds


def _build_preview_path(output_path: Path) -> Path:
    return output_path.with_name(f"{output_path.stem}_preview.mp4")


def _render_preview_video(output_path: Path) -> Path | None:
    if output_path.suffix.lower() != ".mp4" or not output_path.exists():
        return None
    preview_path = _build_preview_path(output_path)
    try:
        make_preview_video(output_path, preview_path)
        return preview_path
    except FFmpegCommandError:
        return None


def _build_project_config(
    project_root: Path,
    project_id: str,
    *,
    config_path: Path,
    aspect_mode: Optional[str] = None,
) -> AppConfig:
    state = load_project_state(project_root, project_id)
    ensure_project_media_local(project_root, project_id)
    cfg = load_config(config_path)
    cfg.input_videos_dir = state.videos_dir
    music_path: Path | None = None
    if state.music_path:
        music_path = get_project_music_file(project_root, project_id)
        cfg.input_music_path = music_path.as_posix()
    cfg.output_dir = state.output_dir
    cfg.debug_dir = state.debug_dir
    if state.music_trim_start_sec is not None:
        cfg.audio.trim_start_sec = state.music_trim_start_sec
    if state.music_trim_end_sec is not None:
        cfg.audio.trim_end_sec = state.music_trim_end_sec
    cfg.export.music_volume = state.music_volume
    trim_start_sec = float(cfg.audio.trim_start_sec or 0.0)
    target_duration_sec: float | None = None
    if cfg.audio.trim_end_sec is not None:
        target_duration_sec = max(0.0, float(cfg.audio.trim_end_sec) - trim_start_sec)
    elif music_path is not None:
        music_duration_sec = probe_duration_seconds(music_path)
        if music_duration_sec is not None:
            target_duration_sec = max(0.0, float(music_duration_sec) - trim_start_sec)
    if target_duration_sec is not None and target_duration_sec > 0.0:
        cfg.editor.target_duration_sec = target_duration_sec
    if aspect_mode is not None:
        cfg.export.aspect_mode = aspect_mode
    return cfg


def auto_edit_project(
    project_root: Path,
    project_id: str,
    *,
    config_path: Path,
    output_name: str,
    aspect_mode: Optional[str] = None,
) -> AutoEditResponse:
    cfg = _build_project_config(project_root, project_id, config_path=config_path, aspect_mode=aspect_mode)
    update_project_export_status(
        project_root,
        project_id,
        status="running",
        progress=2.0,
        step="preparing",
        message="自動編集の準備をしています",
    )
    try:
        rendered, debug_json, timeline_json, report = run_pipeline(
            cfg=cfg,
            cfg_path=config_path.resolve(),
            project_root=project_root,
            output_name=output_name,
            progress_cb=lambda progress, step, message: update_project_export_status(
                project_root,
                project_id,
                status="running",
                progress=progress,
                step=step,
                message=message,
            ),
        )
    except Exception as exc:
        update_project_export_status(
            project_root,
            project_id,
            status="failed",
            progress=None,
            step="failed",
            message=str(exc),
        )
        raise
    update_project_export_status(
        project_root,
        project_id,
        status="running",
        progress=99.0,
        step="preview_preparing",
        message="編集画面のプレビューを準備しています",
    )
    preview_path = _render_preview_video(rendered)
    state = update_project_artifacts(
        project_root,
        project_id,
        output_path=rendered,
        preview_path=preview_path,
        debug_json_path=debug_json,
        timeline_path=timeline_json,
        report_path=report,
    )
    state = update_project_export_status(
        project_root,
        project_id,
        status="completed",
        progress=100.0,
        step="completed",
        message="自動編集が完了しました",
    )
    timeline = load_project_timeline(project_root, project_id)
    warnings: List[str] = []
    if timeline.actual_duration_sec + 1e-6 < timeline.target_duration_sec:
        warnings.append(
            (
                f"素材不足の可能性があります: target={timeline.target_duration_sec:.3f}s "
                f"actual={timeline.actual_duration_sec:.3f}s"
            )
        )
    return AutoEditResponse(project=state, timeline=timeline, warnings=warnings)


def save_manual_timeline(
    project_root: Path,
    project_id: str,
    *,
    timeline: TimelineSchema,
    file_name: str = "timeline.json",
):
    out_path = save_project_timeline(project_root, project_id, timeline, file_name=file_name)
    return update_project_artifacts(project_root, project_id, timeline_path=out_path)


def render_project_from_saved_timeline(
    project_root: Path,
    project_id: str,
    *,
    config_path: Path,
    output_name: str,
    aspect_mode: Optional[str] = None,
    music_path: Optional[str] = None,
) -> AutoEditResponse:
    state = load_project_state(project_root, project_id)
    if not state.latest_timeline_path:
        raise FileNotFoundError(f"timeline not found for project: {project_id}")
    cfg = _build_project_config(project_root, project_id, config_path=config_path, aspect_mode=aspect_mode)
    timeline_path = get_project_timeline_file(project_root, project_id)
    update_project_export_status(
        project_root,
        project_id,
        status="running",
        progress=2.0,
        step="preparing",
        message="書き出しの準備をしています",
    )
    try:
        rendered, saved_timeline = render_from_timeline(
            cfg=cfg,
            project_root=project_root,
            timeline_path=timeline_path,
            output_name=output_name,
            music_path_override=music_path,
            progress_cb=lambda progress, step, message: update_project_export_status(
                project_root,
                project_id,
                status="running",
                progress=progress,
                step=step,
                message=message,
            ),
        )
    except Exception as exc:
        update_project_export_status(
            project_root,
            project_id,
            status="failed",
            progress=None,
            step="failed",
            message=str(exc),
        )
        raise
    update_project_export_status(
        project_root,
        project_id,
        status="running",
        progress=99.0,
        step="preview_preparing",
        message="編集画面のプレビューを準備しています",
    )
    preview_path = _render_preview_video(rendered)
    state = update_project_artifacts(
        project_root,
        project_id,
        output_path=rendered,
        preview_path=preview_path,
        timeline_path=saved_timeline,
    )
    state = update_project_export_status(
        project_root,
        project_id,
        status="completed",
        progress=100.0,
        step="completed",
        message="書き出しが完了しました",
    )
    timeline = load_project_timeline(project_root, project_id)
    warnings: List[str] = []
    if timeline.actual_duration_sec + 1e-6 < timeline.target_duration_sec:
        warnings.append(
            (
                f"素材不足の可能性があります: target={timeline.target_duration_sec:.3f}s "
                f"actual={timeline.actual_duration_sec:.3f}s"
            )
        )
    return AutoEditResponse(project=state, timeline=timeline, warnings=warnings)
